"""Bad source rows never erase good rows or change source pagination offsets."""
import json

import httpx
import pytest

from job_radar.api.client import APIError, FreehireClient
from job_radar.config import Profile, Search, SearchConfig
from job_radar.ingestion.pipeline import ingest
from job_radar.storage.repository import Repository


def source_rows(payload):
    return [payload|{'public_slug':'row-'+str(i), 'title':None if i in {1,2} else 'Engineer'} for i in range(5)]


@pytest.mark.parametrize('invalid', [{1,2}, {0,1}])
def test_bad_rows_do_not_shift_offsets_or_break_raw_alignment(payload,invalid):
    records, offsets = source_rows(payload), []
    for index, record in enumerate(records):
        record['title'] = None if index in invalid else 'Engineer'
    def respond(request):
        offset, limit = int(request.url.params['offset']), int(request.url.params['limit'])
        offsets.append(offset)
        return httpx.Response(200,json={'data':records[offset:offset+limit], 'meta':{'offset':offset,'limit':limit,'total':5}})
    with FreehireClient(transport=httpx.MockTransport(respond),interval=0,use_environment_token=False) as source:
        pages = list(source.pages({},page_size=2,max_records=5))
    assert offsets == [0,2,4]
    assert [p.source_count for p,_,_ in pages] == [2,2,1]
    assert sum(len(p.rejected_records) for p,_,_ in pages) == 2
    for page, raw, _ in pages:
        assert [p.public_slug for p in page.data] == [r['public_slug'] for r in raw['data']]


@pytest.mark.parametrize('invalid', [{1,2}, {0,1}])
def test_rejected_row_audits_and_valid_rows_commit_without_poisoning_later_runs(payload,tmp_path,invalid):
    records = source_rows(payload)
    for index, record in enumerate(records):
        record['title'] = None if index in invalid else 'Engineer'
    records[1]['private-error-text'] = 'MUST-NOT-BE-STORED'
    def respond(request):
        offset,limit = int(request.url.params['offset']),int(request.url.params['limit'])
        return httpx.Response(200,json={'data':records[offset:offset+limit],'meta':{'offset':offset,'limit':limit,'total':5}})
    config = SearchConfig(searches=[Search(id='S01',name='Backend',geography='germany',seniority='senior',category=['backend'],queries=['backend'])],page_size=2,max_records_per_search=5)
    with Repository(tmp_path/'source.sqlite3') as repo, FreehireClient(transport=httpx.MockTransport(respond),interval=0,use_environment_token=False) as source:
        first = ingest(repo,source,config,Profile(),classify_jobs=False)
        second = ingest(repo,source,config,Profile(),classify_jobs=False)
        assert first[0]['status'] == second[0]['status'] == 'partial'
        assert first[0]['new'] == 3 and second[0]['duplicate'] == 3
        assert first[0]['coverage'][0]['rejected'] == 2
        audits = [r[0] for r in repo.db.execute('SELECT meta_json FROM ingestion_pages')]
        assert any('rejected_indexes' in r for r in audits)
        assert 'MUST-NOT-BE-STORED' not in json.dumps(audits)+json.dumps(first)
        assert repo.db.execute('SELECT sum(record_count) FROM ingestion_pages').fetchone()[0] == 10


@pytest.mark.parametrize('meta', [{'limit':3,'offset':0,'total':3,'ignored_params':['countries']},
                                 {'limit':3,'offset':1,'total':3}])
def test_row_isolation_never_bypasses_source_filter_or_pagination_guards(payload,meta):
    with FreehireClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'data':source_rows(payload)[:3],'meta':meta})),interval=0,use_environment_token=False) as source:
        with pytest.raises(APIError):source.page({'limit':3,'offset':0})
