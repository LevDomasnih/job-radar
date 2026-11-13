"""Operational aggregates and administrator controls without tenant content access."""
import json
import sqlite3
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.api.client import CollectionCancelled,FreehireClient
from job_radar.platform import operations,scheduling
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.service import execute_run
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.ingestion.pipeline import ingest
from job_radar.config import Profile
from test_dashboard import platform,sign_in
from test_pipeline import config as collection_config


def run(store,user,mode='pipeline',status='complete',age=0,evaluated=0):
    identity=str(uuid.uuid4())
    stamp=(datetime.now(UTC)-timedelta(days=age)).isoformat()
    store.db.execute('INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at,progress_json,error) VALUES (?,?,?,?,?,?,?,?)',
        (identity,user,mode,status,Settings().model_dump_json(),stamp,json.dumps({'evaluated':evaluated,'private':'never-show-this-source'}),'private-provider-error'))
    return identity


def test_statistics_period_totals_no_join_multiplication_or_workspace_leak(platform):
    db,key,alice,bob=platform
    with Store(db) as store,store.db:
        for mode,status,cost,held,tokens,count in [('pipeline','complete',.1,.2,100,3),('pipeline','partial',None,.3,50,2),('notify','complete',.05,.1,20,0)]:
            rid=run(store,alice,mode,status,evaluated=count)
            store.db.execute('INSERT INTO usage_ledger (user_id,run_id,provider,reserved_usd,charged_usd,input_tokens,output_tokens,created_at) VALUES (?,?,?,?,?,?,?,?)',(alice,rid,'private-model-name',held,cost,tokens,10,datetime.now(UTC).isoformat()))
        run(store,bob,status='failed',age=40,evaluated=9)
    with Store(db) as store:
        report=operations.report(store)
        a=next(u for u in report['users'] if u['id']==alice)
        b=next(u for u in report['users'] if u['id']==bob)
        assert a['runs']==3 and a['pipelines']==2 and a['completed']==1 and a['partial']==1 and a['evaluated']==5
        assert a['reported_cost']==pytest.approx(.15) and a['unconfirmed']==.3
        assert a['input_tokens']==170 and a['output_tokens']==30
        assert b['pipelines']==0 and report['totals']['pipelines']==2
        assert operations.report(store,period='all')['totals']['pipelines']==3
        assert operations.report(store,query='bob')['totals']['pipelines']==0
        assert operations.report(store,query="' OR 1=1 --")['count']==0
        assert 'never-show' not in str(report) and 'private-provider' not in str(report) and 'private-model' not in str(report)
    with TestClient(create_app(db,key)) as client:
        sign_in(client)
        page=client.get('/admin?view=operations&period=all')
        assert page.status_code==200 and 'Pipeline runs' in page.text and 'Reported AI cost' in page.text
        assert all(private not in page.text for private in ['never-show-this-source','private-provider-error','private-model-name','settings_json'])
        assert client.get('/admin?view=operations&period=invalid&page=99999999').status_code==200


def test_admin_pause_survives_user_saves_allows_manual_work_and_resumes_after_interval(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        scheduling.save(store,bob,True,2,time.time())
        with store.db:operations.pause(store,alice,bob,True,0)
        scheduling.save(store,bob,True,1,time.time()-5*86400)
        assert scheduling.get(store,bob)['admin_paused'] and scheduling.get(store,bob)['next_run_at'] is None
        assert not scheduling.tick(store,time.time()+100*86400)
        manual=store.enqueue(bob,'evaluate')
        with store.db:store.db.execute("UPDATE app_runs SET status='complete' WHERE id=?",(manual,))
        with store.db:operations.pause(store,alice,bob,False,1)
        schedule=scheduling.get(store,bob)
        assert not schedule['admin_paused'] and schedule['next_run_at']>time.time()+86390
        scheduling.save(store,bob,False,1)
        with store.db:operations.pause(store,alice,bob,True,0)
        with store.db:operations.pause(store,alice,bob,False,1)
        assert not scheduling.get(store,bob)['enabled'] and scheduling.get(store,bob)['next_run_at'] is None
        assert store.db.execute('SELECT count(*) FROM admin_operation_events').fetchone()[0]==4


def test_controls_authorization_csrf_origin_expected_state_and_owner(platform):
    db,key,alice,bob=platform
    with Store(db) as store:rid=store.enqueue(bob,'evaluate')
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client,'bob@example.test')
        path=f'/admin/operations/users/{bob}/runs/{rid}/cancel'
        assert client.get('/admin?view=operations').status_code==403
        assert client.post(path,data={'csrf':csrf,'expected':'queued'}).status_code==403
        csrf=sign_in(client)
        assert client.post(path,data={'expected':'queued'}).status_code==403
        assert client.post(path,data={'csrf':csrf,'expected':'queued'},headers={'origin':'https://elsewhere.test'}).status_code==403
        assert client.post(f'/admin/operations/users/{alice}/runs/{rid}/cancel',data={'csrf':csrf,'expected':'queued'}).status_code==404
        assert client.post(path,data={'csrf':csrf,'expected':'running'}).status_code==409
        assert client.post(path,data={'csrf':csrf,'expected':'queued'}).status_code==200
        assert client.post(path,data={'csrf':csrf,'expected':'queued'}).status_code==409
        schedule=f'/admin/operations/users/{bob}/schedule'
        assert client.post(schedule,data={'csrf':csrf,'expected':'0','action':'pause'}).status_code==200
        assert client.post(schedule,data={'csrf':csrf,'expected':'0','action':'pause'}).status_code==409
        with Store(db) as store:
            with store.db:store.db.execute('UPDATE session_devices SET authenticated_at=0 WHERE user_id=?',(alice,))
        assert client.post(schedule,data={'csrf':csrf,'expected':'1','action':'resume'}).status_code==428
    with Store(db) as store:
        assert store.db.execute('SELECT status,ended_at FROM app_runs WHERE id=?',(rid,)).fetchone()['ended_at']
        events=[dict(r) for r in store.db.execute('SELECT * FROM admin_operation_events')]
        assert len(events)==2 and all(e['actor_id']==alice and e['user_id']==bob for e in events)
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


@pytest.mark.parametrize('running',[False,True])
def test_disabling_revokes_sessions_pauses_schedule_and_stops_queued_or_running_work(platform,running):
    db,key,alice,bob=platform
    app=create_app(db,key)
    with Store(db) as store:
        with store.db:store.db.execute("UPDATE users SET email_verified_at='verified' WHERE id=?",(bob,))
        scheduling.save(store,bob,True,1)
        rid=store.enqueue(bob,'pipeline')
        claimed=store.claim() if running else None
    with TestClient(app) as user,TestClient(app) as admin:
        sign_in(user,'bob@example.test');csrf=sign_in(admin)
        response=admin.post('/admin/users/'+bob,data={'csrf':csrf,'expected':'approved','action':'disable','return_operations':'on'})
        assert response.status_code==200 and 'Operations.' in response.text
        assert user.get('/runs',follow_redirects=False).status_code==303
        assert admin.post('/admin/operations/users/'+bob+'/schedule',data={'csrf':csrf,'expected':'1','action':'resume'}).status_code==409
    with Store(db) as store:
        assert scheduling.get(store,bob)['admin_paused']
        assert store.db.execute('SELECT status FROM app_runs WHERE id=?',(rid,)).fetchone()[0]==('cancel_requested' if running else 'cancelled')
        with pytest.raises(ValueError):store.enqueue(bob,'pipeline')
        assert not store.reserve(bob,rid,'text',.01,store.settings(bob))
        if running:
            with httpx.Client(transport=httpx.MockTransport(lambda _:pytest.fail('Revoked work must not request anything'))) as client:
                assert execute_run(store,Vault(key),claimed,client=client,telegram_client=client)=='cancelled'
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_cancellation_interrupts_retry_wait_without_another_request():
    stopped=False
    waits=[]
    calls=[]
    def wait(delay):
        nonlocal stopped
        waits.append(delay);stopped=True
    def handler(request):
        calls.append(request)
        return httpx.Response(429,headers={'Retry-After':'600'})
    with FreehireClient(interval=0,sleep=wait,cancelled=lambda:stopped,transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CollectionCancelled):client.page({'limit':1,'offset':0})
    assert len(calls)==1 and waits==[.25]


def test_collection_cancellation_preserves_committed_page_and_stops_segments(repo,payload):
    options=collection_config();options.page_size=1;options.max_records_per_search=2
    done=lambda:repo.db.execute('SELECT count(*) FROM ingestion_pages').fetchone()[0]>0
    with FreehireClient(interval=0,cancelled=done,transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'data':[payload],'meta':{'total':100,'limit':1,'offset':0}}))) as client:
        summaries=ingest(repo,client,options,Profile(),cancelled=done)
        assert client.requests==1
    assert len(summaries)==1 and summaries[0]['status']=='cancelled' and summaries[0]['retrieved']==1
    assert len(repo.jobs())==1 and repo.db.execute('SELECT count(*) FROM ingestion_pages').fetchone()[0]==1


def test_admin_cancellation_during_pipeline_collection_prevents_later_pages_and_evaluation(platform,payload,monkeypatch):
    from job_radar.platform import service
    db,key,alice,bob=platform
    options=collection_config();options.page_size=1
    for search in options.searches:search.queries=search.queries[:1]
    monkeypatch.setattr(service,'load_searches',lambda _:options)
    stopped=False
    calls=[]
    def source(**kwargs):
        original=kwargs['cancelled']
        def cancelled():
            nonlocal stopped
            with Store(db) as observer:
                if not stopped and observer.db.execute('SELECT 1 FROM ingestion_pages').fetchone():
                    with observer.db:operations.cancel(observer,alice,bob,rid,'running')
                    stopped=True
            return original()
        def handler(request):
            calls.append(request)
            return httpx.Response(200,json={'data':[payload],'meta':{'total':100,'limit':1,'offset':0}})
        return FreehireClient(interval=0,cancelled=cancelled,transport=httpx.MockTransport(handler))
    monkeypatch.setattr(service,'FreehireClient',source)
    with Store(db) as store:
        settings=store.settings(bob);settings.screening,settings.summaries,settings.collection_limit='rules',False,2
        store.save_settings(bob,settings)
        rid=store.enqueue(bob,'pipeline')
        assert execute_run(store,Vault(key),store.claim())=='cancelled'
        assert stopped and len(calls)==1
        assert store.db.execute('SELECT count(*) FROM ingestion_pages').fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM evaluations').fetchone()
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert store.db.execute('SELECT status FROM app_runs WHERE id=?',(rid,)).fetchone()[0]=='cancelled'


def test_additive_migration_preserves_old_schedule_columns_data_and_key(platform):
    db,key,alice,bob=platform
    Vault(key)
    with Store(db) as store:
        scheduling.save(store,bob,True,3)
        with store.db:
            store.db.execute('DROP TABLE admin_operation_events')
            store.db.execute('ALTER TABLE pipeline_schedules DROP COLUMN admin_paused')
            store.db.execute("DELETE FROM schema_migrations WHERE version='024_admin_operations.sql'")
        tables=[r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='schema_migrations'")]
        columns={t:[r[1] for r in store.db.execute('PRAGMA table_info('+t+')')] for t in tables}
        before={t:[tuple(r) for r in store.db.execute('SELECT '+','.join(columns[t])+' FROM '+t)] for t in tables}
        original_key=Path(key).read_bytes()
    for _ in range(2):
        with Store(db) as store:
            assert all([tuple(r) for r in store.db.execute('SELECT '+','.join(columns[t])+' FROM '+t)]==rows for t,rows in before.items())
            assert not scheduling.get(store,bob)['admin_paused']
            assert not store.db.execute('SELECT 1 FROM admin_operation_events').fetchone()
            assert Path(key).read_bytes()==original_key
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()
