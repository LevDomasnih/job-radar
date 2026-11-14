"""Offline resilience, durable retry gates, coverage and private preset CRUD."""
import gzip
import json
import signal
import time
from datetime import UTC,datetime,timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.api.client import APIError,FreehireClient,retry_after
from job_radar.platform import account_deletion,attempts,discovery,search_presets
from job_radar.platform.deadlines import http_deadline
from job_radar.platform.evaluation import screening_key,evaluation_key
from job_radar.platform.models import Settings
from job_radar.platform.queue import plan_queue
from job_radar.platform.security import Vault
from job_radar.platform.service import execute_run,inbox
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform,sign_in,fake_text
from test_workspace_completion import search_form


def prepare(store,key,user):
    settings=Settings(screening='llm',summaries=True)
    store.save_settings(user,settings)
    store.save_secret(user,'openrouter','synthetic-only',Vault(key))
    return settings


def evaluate(store,key,user,handler,*,confirm=False):
    ident=store.enqueue(user,'evaluate',1 if confirm else None,retry_ai=confirm)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        status=execute_run(store,Vault(key),store.claim(),client=client)
    return ident,status


def test_uncertain_failure_survives_restart_bulk_single_and_owner_boundary(platform):
    db,key,alice,bob=platform
    calls=[]
    def timeout(request):
        calls.append(1)
        raise httpx.ReadTimeout('synthetic')
    with Store(db) as store:
        settings=prepare(store,key,alice)
        evaluate(store,key,alice,timeout)
        held=store.spending(alice)
        assert held>0 and len(calls)==1
    with Store(db) as store:
        assert plan_queue(store,alice,settings).items[0].queue['deferred']=='billing_uncertain'
        assert not plan_queue(store,alice,settings,target_job_id=1).selected
        evaluate(store,key,alice,timeout)
        assert len(calls)==1 and store.spending(alice)==held
        assert plan_queue(store,bob,settings).selected
        ident,status=evaluate(store,key,alice,fake_text,confirm=True)
        assert status=='complete' and store.spending(alice)>held
        assert store.db.execute('SELECT count(*) FROM ai_attempts').fetchone()[0]==2
        assert store.db.execute('SELECT count(*) FROM usage_ledger WHERE charged_usd IS NULL').fetchone()[0]==1
        assert not inbox(store,alice)[0]['pending']
        assert store.db.execute('SELECT retry_ai FROM app_runs WHERE id=?',(ident,)).fetchone()[0]==1


def test_known_charge_cooldown_attempt_cap_and_new_semantics(platform):
    db,key,alice,bob=platform
    calls=[]
    def malformed(request):
        calls.append(1)
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'{"findings":"invalid"}'}}],
            'usage':{'cost':.001,'prompt_tokens':1,'completion_tokens':1}})
    with Store(db) as store:
        settings=prepare(store,key,alice)
        for i in range(3):
            evaluate(store,key,alice,malformed)
            blocked=plan_queue(store,alice,settings).items[0].queue['deferred']
            assert blocked==('attempt_limit' if i==2 else 'retry_cooldown')
            if i<2:
                evaluate(store,key,alice,malformed)
                assert len(calls)==i+1
                with store.db:store.db.execute("UPDATE ai_attempts SET created_at=?",((datetime.now(UTC)-timedelta(days=2)).isoformat(),))
        assert len(calls)==3
        # Actual material posting changes also create a distinct stage key.
        with store.db:store.db.execute("UPDATE jobs SET content_hash='different-content' WHERE id=1")
        assert plan_queue(store,alice,settings).selected
        with pytest.raises(ValueError):store.enqueue(bob,'pipeline',retry_ai=True)


def test_run_deadline_interrupts_slow_trickle_and_retains_reservation(platform,monkeypatch):
    import job_radar.platform.deadlines as deadlines
    db,key,alice,bob=platform
    monkeypatch.setattr(deadlines,'RUN_SECONDS',.06)
    closed=[]
    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            while True:
                time.sleep(.01)
                yield b' '
        def close(self):closed.append(True)
    with Store(db) as store:
        prepare(store,key,alice)
        started=time.monotonic()
        _,status=evaluate(store,key,alice,lambda _:httpx.Response(200,stream=Trickle()))
        assert status=='partial' and time.monotonic()-started<1
        assert closed and store.spending(alice)>0
        assert store.db.execute('SELECT status FROM usage_ledger').fetchone()[0]=='uncertain'
        assert not plan_queue(store,alice,store.settings(alice)).selected


@pytest.mark.parametrize('header',['inf','NaN','1e309','-inf'])
def test_nonfinite_retry_after(header):
    assert retry_after(header) is None
    assert retry_after('999999999999999999999999')==30


def test_source_stream_limits_encoding_redirect_and_wall_clock(payload,monkeypatch):
    import job_radar.api.client as api
    class Stream(httpx.SyncByteStream):
        closed=False
        def __init__(self,chunks):self.chunks=chunks
        def __iter__(self):yield from self.chunks
        def close(self):self.closed=True
    for headers,chunks,code in [({},[b'x'*(2*1024*1024+1)],'too_large'),
        ({'Content-Encoding':'gzip'},[gzip.compress(b'x'*(3*1024*1024))],'too_large'),
        ({'Content-Encoding':'gzip'},[b'invalid'],'response_encoding')]:
        stream=Stream(chunks)
        with FreehireClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,headers=headers,stream=stream)),interval=0) as client:
            with pytest.raises(APIError,match=code):client.page({'limit':1,'offset':0})
        assert stream.closed
    with FreehireClient(transport=httpx.MockTransport(lambda _:httpx.Response(302,headers={'location':'https://attacker.test'}))) as client:
        with pytest.raises(APIError,match='HTTP 302'):client.page({'limit':1,'offset':0})
        assert client.requests==1
    previous=signal.getsignal(signal.SIGALRM)
    with pytest.raises(httpx.ReadTimeout):
        with http_deadline(.02):time.sleep(.2)
    assert signal.getsignal(signal.SIGALRM)==previous and signal.getitimer(signal.ITIMER_REAL)==(0,0)


@pytest.mark.parametrize('cap',[1,2,5])
def test_backfill_progress_newest_refresh_wrap_rename_and_isolation(platform,payload,cap):
    db,key,alice,bob=platform
    settings=Settings(searches=[discovery.DiscoverySearch(name='Private',query='engineer')],collection_limit=cap)
    offsets=[]
    def page(request):
        limit,offset=int(request.url.params['limit']),int(request.url.params['offset'])
        offsets.append(offset)
        return httpx.Response(200,json={'data':[payload|{'public_slug':f'vacancy-{i}'} for i in range(offset,min(offset+limit,7))],
            'meta':{'total':7,'limit':limit,'offset':offset}})
    with Store(db) as store,FreehireClient(transport=httpx.MockTransport(page),interval=0) as client:
        for i in range(18):
            settings.searches[0].name=f'Renamed {i}'
            results=discovery.collect(store,client,settings,alice,lambda:False)
            assert sum(r['retrieved'] for r in results)<=cap
            assert results[0]['coverage'][0]['cap_reached']
        assert store.db.execute('SELECT count(*) FROM user_discoveries WHERE user_id=?',(alice,)).fetchone()[0]==7
        assert store.db.execute('SELECT count(*) FROM searches WHERE owner_id=?',(alice,)).fetchone()[0]==1
        assert store.db.execute('SELECT count(*) FROM discovery_cursors WHERE user_id=?',(alice,)).fetchone()[0]==1
        assert 0 in offsets and max(offsets)>0
        before=len(offsets)
        discovery.collect(store,client,settings,bob,lambda:False)
        assert offsets[before]==0
        after=len(offsets)
        settings.searches[0].enabled=False
        assert discovery.collect(store,client,settings,alice,lambda:False)==[]
        assert len(offsets)==after and after>before


def test_backfill_checkpoint_rollback_and_shared_outage_stop(platform,payload,monkeypatch):
    db,key,alice,bob=platform
    settings=Settings(searches=discovery.preset('backend'),collection_limit=2)
    def page(request):
        return httpx.Response(200,json={'data':[payload],'meta':{'total':5,'limit':1,'offset':int(request.url.params['offset'])}})
    with Store(db) as store,FreehireClient(transport=httpx.MockTransport(page),interval=0) as client:
        original=store.save_classification
        def fail(*_):raise RuntimeError('synthetic page transaction failure')
        monkeypatch.setattr(store,'save_classification',fail)
        assert discovery.collect(store,client,settings,alice,lambda:False)[0]['status']=='failed'
        assert not store.db.execute('SELECT 1 FROM discovery_cursors').fetchone()
        assert not store.db.execute('SELECT 1 FROM user_discoveries').fetchone()
        monkeypatch.setattr(store,'save_classification',original)
    with Store(db) as store,FreehireClient(transport=httpx.MockTransport(lambda _:httpx.Response(401)),interval=0) as client:
        result=discovery.collect(store,client,settings,alice,lambda:False)
        assert len(result)==1 and client.requests==1


def test_private_preset_crud_apply_update_stale_and_no_side_effects(platform):
    db,key,alice,bob=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        response=client.post('/searches',data=search_form(csrf,action='save_preset',preset_name='Private <plan>'))
        assert response.status_code==200 and 'Private &lt;plan&gt;' in response.text
        with Store(db) as store:
            item=search_presets.listing(store,alice)[0]
            assert store.settings(alice).searches is None
            assert not search_presets.listing(store,bob)
            version=search_presets.plan_version(store.settings(alice))
        url='/searches/presets/'+item['id']
        form={'csrf':csrf,'revision':str(item['revision']),'plan_version':version}
        assert client.post(url,data=form|{'action':'apply'},headers={'origin':'https://evil.test'}).status_code==403
        assert client.post(url,data=form|{'action':'apply'}).status_code==200
        assert client.post(url,data=form|{'action':'apply'}).status_code==409  # Active plan changed.
        assert client.post(url,data=form|{'action':'duplicate'}).status_code==200
        assert client.post(url,data=form|{'action':'rename','name':'Renamed'}).status_code==200
        assert client.post(url,data=form|{'action':'delete'}).status_code==409
        with Store(db) as store:
            item=next(p for p in search_presets.listing(store,alice) if p['id']==item['id'])
            frozen=store.settings(alice).model_dump_json()
        update=search_form(csrf,action='update_preset',preset_target=item['id']+':'+str(item['revision']),**{'0_query':'new query'})
        assert client.post('/searches',data=update).status_code==200
        assert client.post('/searches',data=update).status_code==400
        with Store(db) as store:
            assert store.settings(alice).model_dump_json()==frozen
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
            item=next(p for p in search_presets.listing(store,alice) if p['id']==item['id'])
        csrf_b=sign_in(client,'bob@example.test')
        assert 'Renamed' not in client.get('/searches').text
        for action in ['apply','duplicate','rename','delete']:
            assert client.post(url,data={'csrf':csrf_b,'revision':item['revision'],'action':action,'name':'Stolen'}).status_code==404
        csrf=sign_in(client)
        assert client.post(url,data={'csrf':csrf,'revision':item['revision'],'action':'delete'}).status_code==200
        with Store(db) as store:assert store.settings(alice).model_dump_json()==frozen


def test_preset_limit_names_and_erasure_with_attempts_and_legacy_collection(platform,payload):
    db,key,alice,bob=platform
    with Store(db) as store:
        with store.db:
            for i in range(50):search_presets.insert(store,bob,f'Plan {i}',discovery.preset('custom'))
        with pytest.raises(ValueError):search_presets.insert(store,bob,'Too many',discovery.preset('custom'))
        for name in ['','\n','a'*81]:
            with pytest.raises(ValueError):search_presets.valid_name(name)
        settings=prepare(store,key,bob)
        evaluate(store,key,bob,lambda _:httpx.Response(503))
        run=store.db.execute('SELECT id FROM app_runs WHERE user_id=?',(bob,)).fetchone()[0]
        with store.db:
            store.db.execute('INSERT INTO discovery_cursors VALUES (?,?,?,?,?)',(bob,'test-key',1,0,datetime.now(UTC).isoformat()))
            store.db.execute("INSERT INTO ingestion_runs(id,batch_id,search_id,config_json,started_at,status,app_run_id) VALUES ('legacy-owner','x','S01','{}','now','complete',?)",(run,))
        account_deletion.request(store,bob)
        assert account_deletion.purge_one(store)
        assert store.db.execute('SELECT count(*) FROM users').fetchone()[0]==1
        assert not store.db.execute('PRAGMA foreign_key_check').fetchone()
        assert store.db.execute('SELECT count(*) FROM jobs').fetchone()[0]==1


def test_source_slow_trickle_deadline_and_expired_wait(monkeypatch):
    import job_radar.api.client as api
    monkeypatch.setattr(api,'SOURCE_REQUEST_SECONDS',.03)
    closed=[]
    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            while True:
                time.sleep(.005)
                yield b' '
        def close(self):closed.append(True)
    with FreehireClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,stream=Trickle())),interval=0,retries=0) as client:
        start=time.monotonic()
        with pytest.raises(APIError,match='transport_error'):client.page({'limit':1,'offset':0})
        assert time.monotonic()-start<1 and closed
    with FreehireClient(transport=httpx.MockTransport(lambda _:httpx.Response(429,headers={'Retry-After':'20'})),interval=0,deadline=time.monotonic()+.02) as client:
        with pytest.raises(APIError,match='deadline'):client.page({'limit':1,'offset':0})
        assert client.requests==1


def test_reservation_attempt_atomic_single_use_and_budget_preserved(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        settings=prepare(store,key,alice)
        run=store.enqueue(alice,'evaluate',1,retry_ai=True)
        job=dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        attempt=(1,'text',evaluation_key(job,settings,[]))
        first=store.reserve(alice,run,'openrouter:synthetic',.001,settings,attempt=attempt)
        assert first
        with pytest.raises(attempts.RetryBlocked):store.reserve(alice,run,'openrouter:synthetic',.001,settings,attempt=attempt)
        assert store.db.execute('SELECT count(*) FROM usage_ledger').fetchone()[0]==1
        assert store.db.execute('SELECT count(*) FROM ai_attempts').fetchone()[0]==1


def test_legacy_uncertain_failure_barrier_without_rewriting_history(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        settings=prepare(store,key,alice)
        evaluate(store,key,alice,lambda _:httpx.Response(503))
        with store.db:store.db.execute('DELETE FROM ai_attempts')  # Pre-upgrade attribution.
        assert not plan_queue(store,alice,settings).selected
        assert plan_queue(store,alice,settings).items[0].queue['deferred']=='billing_uncertain'
        _,status=evaluate(store,key,alice,fake_text,confirm=True)
        assert status=='complete'
        assert store.db.execute('SELECT count(*) FROM usage_ledger').fetchone()[0]==2


def test_legacy_synonym_budget_rotates_and_collection_details_are_private(platform,payload):
    from job_radar.ingestion.pipeline import ingest
    from job_radar.config import load_searches,Profile
    db,key,alice,bob=platform
    queries=[]
    def page(request):
        queries.append(request.url.params['q'])
        return httpx.Response(200,json={'data':[payload],'meta':{'total':1,'limit':1,'offset':0}})
    with Store(db) as store,FreehireClient(transport=httpx.MockTransport(page),interval=0) as client:
        config=load_searches('config/searches.yaml')
        config.searches=config.searches[:1]
        config.searches[0].queries=['one','two','three']
        config.max_records_per_search=1
        run_id=store.enqueue(alice,'collect')
        for _ in range(3):
            assert ingest(store,client,config,Profile(),cursor_owner=alice,app_run_id=run_id)[0]['status']=='complete'
        assert queries==['one','two','three']
    with TestClient(create_app(db,key)) as client:
        sign_in(client)
        page=client.get('/runs/'+run_id)
        assert 'Discovery coverage' in page.text and 'Backend' in page.text
        sign_in(client,'bob@example.test')
        assert client.get('/runs/'+run_id).status_code==404


@pytest.mark.parametrize('delay',['30','600'])
def test_source_long_cooldown_stops_without_sleep_or_early_retry(delay):
    waits=[]
    with FreehireClient(transport=httpx.MockTransport(lambda _:httpx.Response(429,headers={'Retry-After':delay})),interval=0,sleep=waits.append) as client:
        with pytest.raises(APIError,match='retry_later'):client.page({'limit':1,'offset':0})
        assert client.requests==1 and waits==[]
