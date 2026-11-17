import json
import httpx
import pytest
from pydantic import ValidationError
from job_radar.api.client import FreehireClient
from job_radar.platform import discovery, search_preferences as prefs, search_suggestions as suggestions
from job_radar.platform.evaluation import context, evaluation_key, screening_key
from job_radar.platform.models import Settings
from job_radar.platform.store import Store
from test_dashboard import platform
def test_collection_measures_additional_unique_positions_across_queries_and_repeated_pages(platform,payload):
    db,key,alice,_=platform
    settings=Settings(searches=[discovery.DiscoverySearch(name='Backend',query='backend'),discovery.DiscoverySearch(name='Platform',query='platform')],collection_limit=2)
    def source(request):
        extra=request.url.params['q']=='platform' and request.url.params['offset']=='1'
        return httpx.Response(200,json={'data':[payload | {'public_slug':'extra' if extra else 'shared'}],
            'meta':{'total':3,'limit':int(request.url.params['limit']),'offset':int(request.url.params['offset'])}})
    with Store(db) as store,FreehireClient(transport=httpx.MockTransport(source),interval=0,use_environment_token=False) as client:
        store.save_settings(alice,settings)
        result=discovery.collect(store,client,settings,alice,lambda:False)
        first,second=[r['coverage'][0] for r in result]
        assert first['retrieved']==2 and first['distinct_retrieved']==1
        assert first['additional_in_run']==1 and first['overlap_in_run']==0
        assert second['retrieved']==2 and second['distinct_retrieved']==2
        assert second['additional_in_run']==1 and second['overlap_in_run']==1
        persisted=[json.loads(r[0])[0] for r in store.db.execute('SELECT coverage_json FROM ingestion_runs ORDER BY started_at')]
        assert persisted==[first,second]
        assert not store.db.execute('PRAGMA foreign_key_check').fetchone()


def test_empty_new_discovery_fields_preserve_source_identity():
    search=discovery.DiscoverySearch(name='Existing',query='backend',work_mode=['remote'])
    old=search.model_dump(exclude={'name','enabled','countries','cities','regions','employment_types','posting_languages'})
    assert discovery.identity(search)==old
    assert 'countries' not in discovery.identity(search)
    with pytest.raises(ValidationError): prefs.SearchPreferences(languages=['xx'])



def configured():
    return Settings(target_roles='Backend and platform ownership',background='Built Python services.',
        search_notes='ONLY_SEARCH: useful adjacent titles',filtering_notes='ONLY_FILTER: verify on-call',
        search_preferences=prefs.SearchPreferences(employment_types=['full_time'],languages=['de','en']))


def options_form(csrf, **updates):
    return {'csrf':csrf,'search_options_present':'1','language_selector_present':'1',
        'employment_types':['full_time','part_time'],'languages':['de','en'],
        'breadth':'exploratory','search_notes':'Include platform titles.'}|updates


def test_generation_and_review_keep_notes_separate(row):
    settings=configured()
    prompt=json.dumps(suggestions.payload(settings))
    assert 'ONLY_SEARCH' in prompt and 'ONLY_FILTER' not in prompt
    state=json.dumps(context(row,settings))
    assert 'ONLY_FILTER' in state and 'ONLY_SEARCH' not in state
    original=(evaluation_key(row,settings),screening_key(row,settings))
    settings.search_notes='Other generation guidance'
    assert (evaluation_key(row,settings),screening_key(row,settings))==original
    settings.filtering_notes='Changed review context'
    assert (evaluation_key(row,settings),screening_key(row,settings))!=original
