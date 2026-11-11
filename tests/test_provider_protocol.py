"""Provider contracts, private diagnostics, missing data and bounded failures."""
import gzip
import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform.provider_protocol import Diagnostic, MAX_RESPONSE_BYTES, object_json
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_companies import prepare as prepare_companies
from test_dashboard import fake_text
from job_radar.platform.service import execute_run


def prepare(platform):
    return prepare_companies(platform, screening='llm')


def assessment_response(request):
    data=fake_text(request).json()
    data['usage']['cost']=.009
    return httpx.Response(200,json=data)


def run_assessment(store,vault,user,company,transport):
    run_id=store.enqueue(user,'evaluate')
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        status=execute_run(store,vault,store.claim(),client=client)
    return status,run_id


@pytest.mark.parametrize('content', ['{}', ' \ufeff{}', '```json\n{}\n```', '```\n{}\n```'])
def test_complete_json_objects_and_standalone_fences(content):
    # A BOM is allowed at the beginning, not hidden inside a JSON document.
    if content.startswith(' '):
        with pytest.raises(ValueError): object_json(content)
    else:
        assert object_json(content) == {}


@pytest.mark.parametrize('content', ['', 'null', '[]', '{} trailing prose', 'prefix {}',
    '{"score":1,"score":9}', '{"x":{"a":1,"a":2}}', '{"x":NaN}', '{"x":Infinity}', '{"x":1e999}',
    '```json\n{}\n```\nOther text', '{"x":' + '[' * 2000 + '0' + ']' * 2000 + '}'])
def test_no_fragment_salvage_duplicate_key_repair_or_nonfinite_json(content):
    with pytest.raises(ValueError): object_json(content)


@pytest.mark.parametrize('variant', ['fenced', 'gzip'])
def test_valid_assessment_survives_harmless_response_wrappers(platform, variant):
    db, vault, alice, bob, company = prepare(platform)
    calls = []
    def base(request):
        calls.append(request)
        return assessment_response(request)
    def transport(request):
        response = base(request)
        data = response.json()
        if variant == 'fenced':
            message = data['choices'][0]['message']
            message['content'] = '```json\n' + message['content'] + '\n```'
            return httpx.Response(200, json=data)
        return httpx.Response(200, content=gzip.compress(json.dumps(data).encode()), headers={'Content-Encoding':'gzip'})
    with Store(db) as store:
        status, run_id = run_assessment(store, vault, alice, company, transport)
        assert status == 'complete' and len(calls) == 1
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert store.spending(alice) == .009
        assert all(r['diagnostic']['code'] == 'accepted' for r in store.provider_diagnostics(alice, run_id))


@pytest.mark.parametrize('fault,expected', [('empty','empty_content'),('json','answer_json'),
    ('duplicate','answer_json'),('schema','schema'),('length','finish'),('tools','finish'),
    ('refusal','refusal')])
def test_answer_failures_are_diagnosed_without_disclosing_content_or_retry(platform, fault, expected):
    db, vault, alice, bob, company = prepare(platform)
    calls=[]
    def mutate(data, envelope):
        envelope['id']='gen-12345-abcDEF012'
        message=envelope['choices'][0]['message']
        if fault=='empty': message['content']=''
        if fault=='json': message['content']='fake-openrouter-only is not JSON'
        if fault=='duplicate': message['content']='{"summary":"first","summary":"second"}'
        if fault=='schema': message['content']='{"unexpected_secret_key":"fake-openrouter-only"}'
        if fault=='length': envelope['choices'][0]['finish_reason']='length'
        if fault=='tools': envelope['choices'][0]['finish_reason']='tool_calls'
        if fault=='refusal': message['refusal']='fake-openrouter-only'
        if fault=='citations': message['annotations']=[]
        if fault=='quote': data['observations'][0]['text']='A generated unsupported engineering framework claim.'
    def transport(request):
        calls.append(request)
        response=assessment_response(request)
        envelope=response.json()
        data=json.loads(envelope['choices'][0]['message']['content'])
        envelope['id']='gen-12345-abcDEF012'
        mutate(data,envelope)
        return httpx.Response(200,json=envelope)
    with Store(db) as store:
        status,run_id=run_assessment(store,vault,alice,company,transport)
        assert status=='partial' and len(calls)==1
        diagnostics=store.provider_diagnostics(alice,run_id)
        assert diagnostics[-1]['diagnostic']['code']==expected
        assert diagnostics[0]['diagnostic']['response_id']=='gen-12345-abcDEF012'
        assert store.spending(alice)==.009
        assert 'fake-openrouter-only' not in json.dumps(diagnostics)
        assert 'unexpected_secret_key' not in json.dumps(diagnostics)
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 0


@pytest.mark.parametrize('failure', ['timeout','network','broken_body','html','duplicate_json','envelope','provider','rate_limit','auth','redirect','oversize'])
def test_transport_and_envelope_failures_keep_bills_and_stop_after_one_request(platform,failure):
    db,vault,alice,bob,company=prepare(platform)
    calls=[]
    class Stream(httpx.SyncByteStream):
        closed=False
        reads=0
        def __iter__(self):
            if failure=='broken_body':
                yield b'{"usage":'
                raise httpx.ReadError('fake-openrouter-only')
            for _ in range(100):
                self.reads+=1
                yield b'x'*65536
        def close(self): self.closed=True
    stream=Stream()
    def transport(request):
        calls.append(request)
        if failure=='timeout': raise httpx.ReadTimeout('fake-openrouter-only',request=request)
        if failure=='network': raise httpx.ConnectError('fake-openrouter-only',request=request)
        if failure in {'oversize','broken_body'}: return httpx.Response(200,stream=stream)
        if failure=='html': return httpx.Response(200,content=b'<html>fake-openrouter-only</html>')
        if failure=='duplicate_json': return httpx.Response(200,content=b'{"choices":[],"choices":[]}')
        if failure=='redirect': return httpx.Response(307,headers={'Location':'https://unrelated.example.com/steal'})
        envelope={'usage':{'cost':.011,'prompt_tokens':10,'completion_tokens':5}}
        if failure=='provider': envelope['error']={'message':'fake-openrouter-only'}
        code={'rate_limit':429,'auth':401}.get(failure,200)
        return httpx.Response(code,json=envelope,headers={'Retry-After':'17'})
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport),follow_redirects=True) as client:
        run_id=store.enqueue(alice,'evaluate')
        from job_radar.platform.service import execute_run
        assert execute_run(store,vault,store.claim(),client=client)=='partial'
        assert len(calls)==1
        row=store.db.execute('SELECT * FROM usage_ledger WHERE run_id=?',(run_id,)).fetchone()
        diagnostic=json.loads(row['diagnostics_json'])
        expected={'timeout':'timeout','network':'network','broken_body':'network','html':'response_json',
                  'duplicate_json':'response_json','envelope':'envelope','provider':'provider_error',
                  'rate_limit':'http_error','auth':'http_error','redirect':'http_error','oversize':'too_large'}[failure]
        assert diagnostic['code']==expected
        if failure in {'envelope','provider','rate_limit','auth'}:
            assert row['charged_usd']==.011
        else:
            assert row['charged_usd'] is None and row['status']=='uncertain'
            assert store.spending(alice)==row['reserved_usd']
        assert 'fake-openrouter-only' not in row['diagnostics_json']
        if failure=='rate_limit': assert diagnostic['retry_after_seconds']==17
        if failure in {'broken_body','oversize'}: assert stream.closed
        if failure=='oversize': assert stream.reads<=MAX_RESPONSE_BYTES//65536+1


def test_diagnostics_are_private_and_helpful_on_the_owned_run_page(platform):
    db,vault,alice,bob,company=prepare(platform)
    def transport(request):
        response=assessment_response(request)
        data=response.json()
        data['id']='gen-12345-abcdef012'
        data['choices'][0]['message']['content']='fake-openrouter-only'
        return httpx.Response(200,json=data)
    with Store(db) as store:
        _,run_id=run_assessment(store,vault,alice,company,transport)
        ledger=store.db.execute('SELECT id,diagnostics_json FROM usage_ledger WHERE run_id=?',(run_id,)).fetchone()
        assert store.provider_diagnostics(bob,run_id)==[]
        store.provider_diagnostic(bob,run_id,ledger['id'],{'scope':'official','code':'accepted'})
        assert store.db.execute('SELECT diagnostics_json FROM usage_ledger WHERE id=?',(ledger['id'],)).fetchone()[0]==ledger['diagnostics_json']
    with TestClient(create_app(db,platform[1])) as client:
        csrf=sign_in(client)
        page=client.get('/runs/'+run_id)
        assert page.status_code==200
        assert all(x in page.text for x in ('Connection details','Answer was not a JSON object','gen-12345-abcdef012','0.009000'))
        assert 'fake-openrouter-only' not in page.text
        client.post('/logout',data={'csrf':csrf})
        sign_in(client,'bob@example.test')
        assert client.get('/runs/'+run_id).status_code==404


def test_diagnostic_schema_rejects_untrusted_strings_and_fields():
    for fields in [dict(code='fake-openrouter-only'),dict(scope='fake-openrouter-only'),
                   dict(response_id='https://example.com/secret'),dict(raw_body='secret'),
                   dict(issues=[{'source':'indeed','code':'secret'}])]:
        with pytest.raises(ValueError): Diagnostic.model_validate({'scope':'official','code':'received'}|fields)


def test_migration_preserves_financial_history_and_has_no_fabricated_diagnostics(tmp_path):
    path=tmp_path/'old.sqlite3'
    migrations=Path('src/job_radar/storage/migrations')
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE schema_migrations(version TEXT PRIMARY KEY,applied_at TEXT NOT NULL)')
        for migration in sorted(migrations.glob('*.sql')):
            if migration.name.startswith('010_'): continue
            db.executescript(migration.read_text())
            db.execute('INSERT INTO schema_migrations VALUES (?,?)',(migration.name,'2026-11-01'))
        db.execute("INSERT INTO users(id,email,password_hash,created_at) VALUES ('alice','test@example.com','synthetic','2026-11-01')")
        db.execute("INSERT INTO app_runs(id,user_id,mode,settings_json,created_at) VALUES ('old','alice','evaluate','{}','2026-11-01')")
        db.execute("INSERT INTO usage_ledger(user_id,run_id,provider,reserved_usd,charged_usd,status,created_at) VALUES ('alice','old','openrouter:synthetic',.04,.011,'complete','2026-11-01')")
        before=db.execute('SELECT * FROM usage_ledger').fetchone()
    for _ in range(2):
        with Store(path) as store:
            after=tuple(store.db.execute('SELECT * FROM usage_ledger').fetchone())
            assert after[:-1]==before and after[-1]=='{}'
            assert store.provider_diagnostics('alice','old')==[]
            assert store.db.execute('PRAGMA foreign_key_check').fetchall()==[]
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_safe_metadata_distinguishes_search_execution_from_citations_without_excerpts():
    from job_radar.platform.provider_protocol import metadata
    data={'id':'gen-12345-ABCdef012','choices':[{'finish_reason':'fake-secret','message':{'content':'secret',
          'annotations':[{'type':'url_citation','url_citation':{'url':'https://example.com/secret'}},
                         {'type':'url_citation','url_citation':{'content':'secret'}}]}}],
          'usage':{'server_tool_use_details':{'web_search_requests':1}}}
    result=metadata(data)
    assert result['citation_count']==2 and result['citation_content_count']==1 and result['search_count']==1
    assert result['finish']=='unknown' and 'secret' not in json.dumps(result)


def test_schema_diagnostics_include_known_fields_without_echoing_unknown_keys(platform):
    db,vault,alice,bob,company=prepare(platform)
    def transport(request):
        response=assessment_response(request)
        data=response.json()
        result=json.loads(data['choices'][0]['message']['content'])
        result['findings']='fake-openrouter-only'
        result['fake-openrouter-only']='private text'
        data['choices'][0]['message']['content']=json.dumps(result)
        return httpx.Response(200,json=data)
    with Store(db) as store:
        _,run_id=run_assessment(store,vault,alice,company,transport)
        diagnostic=store.provider_diagnostics(alice,run_id)[-1]['diagnostic']
        assert diagnostic['code']=='schema' and diagnostic['schema_fields']==['findings']
        assert 'fake-openrouter-only' not in json.dumps(diagnostic)


def test_invalid_utf8_body_is_not_replaced_and_accepted_as_evidence(platform):
    db,vault,alice,bob,company=prepare(platform)
    with Store(db) as store:
        status,run_id=run_assessment(store,vault,alice,company,lambda req:httpx.Response(200,content=b'{"content":"\xff"}'))
        assert status=='partial'
        assert store.provider_diagnostics(alice,run_id)[0]['diagnostic']['code']=='response_json'
        assert store.db.execute('SELECT charged_usd FROM usage_ledger WHERE run_id=?',(run_id,)).fetchone()[0] is None


@pytest.mark.parametrize('encoding', ['gzip', 'deflate'])
def test_genuinely_streamed_compression_is_decoded_with_an_output_bound(platform, encoding):
    import zlib
    db,vault,alice,bob,company=prepare(platform)
    streams=[]
    class Stream(httpx.SyncByteStream):
        closed=False
        def __init__(self,data): self.data=data
        def __iter__(self):
            for offset in range(0,len(self.data),29): yield self.data[offset:offset+29]
        def close(self): self.closed=True
    def transport(request):
        assert request.headers['Accept-Encoding']=='identity'
        original=assessment_response(request).content
        stream=Stream(gzip.compress(original) if encoding=='gzip' else zlib.compress(original))
        streams.append(stream)
        return httpx.Response(200,stream=stream,headers={'Content-Encoding':encoding})
    with Store(db) as store:
        assert run_assessment(store,vault,alice,company,transport)[0]=='complete'
        assert store.spending(alice)==.009 and all(s.closed for s in streams)


def test_compressed_expansion_is_rejected_before_materializing_large_output():
    import gc
    import tracemalloc
    from job_radar.platform.provider_protocol import bounded_response, ResponseTooLarge
    packed=gzip.compress(b' '*(32*1024*1024))
    class Stream(httpx.SyncByteStream):
        closed=False
        def __iter__(self): yield packed
        def close(self): self.closed=True
    stream=Stream()
    with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=stream,headers={'Content-Encoding':'gzip'}))) as client:
        gc.collect()
        tracemalloc.start()
        try:
            with pytest.raises(ResponseTooLarge): bounded_response(client,'https://openrouter.ai/api/v1/chat/completions','synthetic',{})
            _,peak=tracemalloc.get_traced_memory()
        finally: tracemalloc.stop()
    assert stream.closed and peak<16*1024*1024


@pytest.mark.parametrize('fault', ['unsupported', 'truncated', 'corrupt', 'extra_member'])
def test_invalid_stream_encodings_fail_safely_without_inventing_free_usage(platform,fault):
    db,vault,alice,bob,company=prepare(platform)
    class Stream(httpx.SyncByteStream):
        closed=False
        def __init__(self,data): self.data=data
        def __iter__(self): yield self.data
        def close(self): self.closed=True
    original=b'{"usage":{"cost":0.011},"choices":[]}'
    packed=gzip.compress(original)
    if fault=='truncated': packed=packed[:-8]
    if fault=='corrupt': packed=packed[:-8]+b'xxxxxxxx'
    if fault=='extra_member': packed+=gzip.compress(b'Additional qualifying response')
    stream=Stream(packed)
    with Store(db) as store:
        status,run_id=run_assessment(store,vault,alice,company,lambda req:httpx.Response(200,stream=stream,headers={'Content-Encoding':'br' if fault=='unsupported' else 'gzip'}))
        assert status=='partial' and stream.closed
        assert store.provider_diagnostics(alice,run_id)[0]['diagnostic']['code']=='response_encoding'
        row=store.db.execute('SELECT * FROM usage_ledger WHERE run_id=?',(run_id,)).fetchone()
        assert row['charged_usd'] is None and store.spending(alice)==row['reserved_usd']


@pytest.mark.parametrize('header', [b'\xb2',b'-1',b'1.5',b'nonsense',b'9'*500])
def test_optional_bad_retry_metadata_does_not_hide_known_charges(platform,header):
    db,vault,alice,bob,company=prepare(platform)
    calls=[]
    def transport(request):
        calls.append(request)
        return httpx.Response(429,headers=[(b'Retry-After',header)],json={'usage':{'cost':.011},'error':{'message':'synthetic'}})
    with Store(db) as store:
        status,run_id=run_assessment(store,vault,alice,company,transport)
        assert status=='partial' and len(calls)==1 and store.spending(alice)==.011
        diag=store.provider_diagnostics(alice,run_id)[0]['diagnostic']
        assert diag['code']=='http_error' and diag['retry_after_seconds'] is None


def test_retry_date_and_delay_are_bounded_metadata_only():
    from datetime import UTC,datetime,timedelta
    from email.utils import format_datetime
    from job_radar.platform.provider_protocol import retry_delay
    assert retry_delay('9999999999')==86400
    assert 55<=retry_delay(format_datetime(datetime.now(UTC)+timedelta(seconds=60)))<=60
    assert retry_delay('²') is None


def test_unknown_http_status_preserves_known_usage_instead_of_failing_optional_diagnostics(platform):
    db,vault,alice,bob,company=prepare(platform)
    with Store(db) as store:
        status,run_id=run_assessment(store,vault,alice,company,lambda req:httpx.Response(600,json={'usage':{'cost':.011}}))
        assert status=='partial' and store.spending(alice)==.011
        assert store.provider_diagnostics(alice,run_id)[0]['diagnostic']['http_status']==600
