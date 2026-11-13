"""Offline interval scheduling, channel semantics and mailbox opt-out authority."""
import json
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import email_digests, email_verification, mail, scheduling, unsubscribe, worker
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.service import execute_run
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_email_digests import enable, run_digest, config

CLOCK=1800000000


def ready(store,uid):
    settings=store.settings(uid)
    settings.screening,settings.summaries='rules',False
    store.save_settings(uid,settings)
    with store.db:store.db.execute('INSERT OR REPLACE INTO workspace_state (user_id,setup_complete) VALUES (?,1)',(uid,))
    return settings


def test_schedule_cadence_live_settings_restart_and_no_catch_up(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        settings=ready(store,alice)
        semantic=settings.evaluation_config()
        scheduling.save(store,alice,True,3,CLOCK)
        assert not scheduling.tick(store,CLOCK+3*86400-1)
        assert not scheduling.get(store,bob)['enabled']
        scheduling.save(store,alice,True,3,CLOCK+100)
        assert scheduling.get(store,alice)['next_run_at']==CLOCK+3*86400
        settings.max_jobs,settings.run_budget=2,.07
        store.save_settings(alice,settings)
    with Store(db) as store:
        identity=scheduling.tick(store,CLOCK+30*86400)
        run=store.db.execute('SELECT * FROM app_runs WHERE id=?',(identity,)).fetchone()
        snapshot=Settings.model_validate_json(run['settings_json'])
        assert run['user_id']==alice and run['mode']=='pipeline' and snapshot.max_jobs==2 and snapshot.run_budget==.07
        assert snapshot.evaluation_config()==semantic
        assert scheduling.get(store,alice)['next_run_at']==CLOCK+33*86400
        assert not scheduling.tick(store,CLOCK+30*86400+1)
        assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_atomic_schedule_claim_concurrent_ticks_and_failed_checkpoint(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        ready(store,alice);scheduling.save(store,alice,True,1,CLOCK)
        with store.db:store.db.execute("CREATE TRIGGER fail_schedule BEFORE UPDATE ON pipeline_schedules WHEN NEW.last_run_id IS NOT NULL BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        with pytest.raises(sqlite3.IntegrityError):scheduling.tick(store,CLOCK+86400)
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        with store.db:store.db.execute('DROP TRIGGER fail_schedule')
    def tick():
        with Store(db) as store:return scheduling.tick(store,CLOCK+86400)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:tick(),range(2)))
    assert sum(bool(result) for result in results)==1


def test_existing_worker_consumes_schedule_without_extra_scheduler_process(platform,monkeypatch):
    db,key,alice,_=platform
    with Store(db) as store:
        ready(store,alice);scheduling.save(store,alice,True,1,time.time()-2*86400)
    called=[]
    def execute(store,vault,run,*_):
        called.append(run)
        with store.db:store.db.execute("UPDATE app_runs SET status='complete' WHERE id=?",(run['id'],))
    monkeypatch.setattr(worker,'execute_run',execute)
    worker.worker(db,key,once=True)
    assert len(called)==1 and called[0]['mode']=='pipeline' and called[0]['user_id']==alice
    worker.worker(db,key,once=True)
    assert len(called)==1


@pytest.mark.parametrize('block',['account','setup','credential','active_run'])
def test_schedule_blocks_unsafe_or_overlapping_work_and_recovers(platform,block):
    db,key,alice,_=platform
    with Store(db) as store:
        settings=ready(store,alice);scheduling.save(store,alice,True,1,CLOCK)
        if block=='account':
            with store.db:store.db.execute('UPDATE users SET active=0 WHERE id=?',(alice,))
        elif block=='setup':
            with store.db:store.db.execute('UPDATE workspace_state SET setup_complete=0 WHERE user_id=?',(alice,))
        elif block=='credential':settings.summaries=True;store.save_settings(alice,settings)
        else:store.enqueue(alice,'evaluate')
        assert not scheduling.tick(store,CLOCK+86400)
        assert scheduling.get(store,alice)['blocked_reason']==block
        with store.db:
            store.db.execute('UPDATE users SET active=1 WHERE id=?',(alice,))
            store.db.execute('UPDATE workspace_state SET setup_complete=1 WHERE user_id=?',(alice,))
            store.db.execute("UPDATE app_runs SET status='complete'")
        ready(store,alice)
        assert scheduling.tick(store,CLOCK+86400+301)
        assert not scheduling.get(store,alice)['blocked_reason']


def test_disabling_cancels_only_queued_scheduled_run_and_keeps_active_work(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        ready(store,alice);scheduling.save(store,alice,True,1,CLOCK)
        identity=scheduling.tick(store,CLOCK+86400)
        scheduling.save(store,alice,False,1,CLOCK+86401)
        assert store.db.execute('SELECT status FROM app_runs WHERE id=?',(identity,)).fetchone()[0]=='cancelled'
        scheduling.save(store,alice,True,2,CLOCK+90000)
        identity=scheduling.tick(store,CLOCK+90000+2*86400)
        store.claim()
        scheduling.save(store,alice,False,2,CLOCK+90001+2*86400)
        assert store.db.execute('SELECT status FROM app_runs WHERE id=?',(identity,)).fetchone()[0]=='running'
        assert not scheduling.tick(store,CLOCK+999999)


def test_schedule_form_scope_validation_csrf_and_recent_auth(platform):
    db,key,alice,bob=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.post('/connections/schedule',data={'enabled':'on','interval_days':'2'}).status_code==403
        assert client.post('/connections/schedule',data={'csrf':csrf,'enabled':'on','interval_days':'2'},headers={'origin':'https://elsewhere.test'}).status_code==403
        for invalid in ['0','366','1.2','bad']:
            response=client.post('/connections/schedule',data={'csrf':csrf,'enabled':'on','interval_days':invalid})
            assert response.status_code==400 and 'Pipeline schedule' in response.text
        response=client.post('/connections/schedule',data={'csrf':csrf,'enabled':'on','interval_days':'2','user_id':bob})
        assert response.status_code==200 and 'Next run:' in response.text
        with Store(db) as store:
            assert scheduling.get(store,alice)['enabled'] and not scheduling.get(store,bob)['enabled']
            before=store.settings(alice).model_dump()
            with store.db:store.db.execute('UPDATE session_devices SET authenticated_at=0 WHERE user_id=?',(alice,))
        assert client.post('/connections/schedule',data={'csrf':csrf,'enabled':'on','interval_days':'1'}).status_code==428
        assert client.post('/connections/schedule',data={'csrf':csrf,'interval_days':'2'}).status_code==200
        with Store(db) as store:assert store.settings(alice).model_dump()==before


def test_migration_is_additive_and_enables_no_schedules_or_email(platform):
    db,key,alice,_=platform
    vault=Vault(key)
    with Store(db) as store:
        store.save_secret(alice,'telegram','synthetic-preserved',vault)
        with store.db:
            store.db.execute('DROP TABLE admin_operation_events')
            store.db.execute("DELETE FROM schema_migrations WHERE version='024_admin_operations.sql'")
            store.db.execute('DROP TABLE pipeline_schedules');store.db.execute('DROP TABLE email_opt_outs')
            store.db.execute("DELETE FROM schema_migrations WHERE version='023_pipeline_schedules.sql'")
        tables=[r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='schema_migrations'")]
        before={t:[tuple(r) for r in store.db.execute('SELECT * FROM '+t)] for t in tables}
        key_bytes=Path(key).read_bytes()
    for _ in range(2):
        with Store(db) as store:
            assert all([tuple(r) for r in store.db.execute('SELECT * FROM '+t)]==rows for t,rows in before.items())
            assert not store.db.execute('SELECT 1 FROM pipeline_schedules').fetchone()
            assert not store.db.execute('SELECT 1 FROM email_opt_outs').fetchone()
            assert Path(key).read_bytes()==key_bytes
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()


def test_only_explicit_email_opt_in_clears_unsubscribe_suppression(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice)
        token=urlsplit(unsubscribe.link(Vault(key),alice,'alice@example.test','http://testserver')).query.split('token=')[1]
        unsubscribe.confirm(store,Vault(key),token)
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        client.post('/connections/queue',data={'csrf':csrf,'queue_fresh_days':14,'queue_max_age_days':60,'queue_backlog_percent':20})
        with Store(db) as store:assert store.db.execute('SELECT 1 FROM email_opt_outs WHERE user_id=?',(alice,)).fetchone()
        response=client.post('/connections/notifications',data={'csrf':csrf,'email_enabled':'on','notification_min':7,'notification_limit':5})
        assert response.status_code==200
        with Store(db) as store:
            assert store.settings(alice).email_enabled
            assert not store.db.execute('SELECT 1 FROM email_opt_outs WHERE user_id=?',(alice,)).fetchone()


def test_telegram_always_reports_quiet_and_failed_runs_email_requires_results(platform,monkeypatch):
    from job_radar.platform import service
    db,key,alice,_=platform
    sent=[]
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(lambda request:sent.append(json.loads(request.content)) or httpx.Response(200,json={'ok':True,'result':{'message_id':42}}))) as client:
        settings=enable(store,alice,True,True)
        settings.notification_min=10;settings.notify_quiet=True
        store.save_settings(alice,settings)
        store.save_secret(alice,'telegram','synthetic-bot-token',Vault(key))
        run_digest(store,key,alice,client)
        assert 'No new matches' in sent[-1]['text']
        assert not store.db.execute('SELECT 1 FROM email_deliveries').fetchone()
        monkeypatch.setattr(service,'ingest',lambda *args,**kwargs:(_ for _ in ()).throw(ValueError('secret-error-text')))
        identity=store.enqueue(alice,'pipeline')
        assert execute_run(store,Vault(key),store.claim(),telegram_client=client)=='failed'
        assert 'failed' in sent[-1]['text'] and len(sent)==2
        assert 'secret-error-text' not in str(sent)
        assert not store.db.execute('SELECT 1 FROM email_deliveries').fetchone()


def test_unsubscribe_is_read_only_on_get_anonymous_scoped_and_cancels_mail(platform,config):
    db,key,alice,bob=platform
    with Store(db) as store:
        enable(store,alice,True,True);enable(store,bob,True)
        identity,_=run_digest(store,key,alice)
        settings_before=store.settings(alice).model_dump()
        proof_url=unsubscribe.link(Vault(key),alice,'alice@example.test','http://testserver')
    with TestClient(create_app(db,key)) as client:
        first=client.get(proof_url,follow_redirects=False)
        assert first.headers['referrer-policy']=='no-referrer'
        response=client.get(first.headers['location'])
        assert response.url.path=='/email/unsubscribe' and not response.url.query
        assert response.headers['referrer-policy']=='same-origin'
        assert proof_url.split('token=')[1] not in response.text
        with Store(db) as store:assert store.settings(alice).email_enabled
        assert client.post('/email/unsubscribe',data={}).status_code==403
        csrf=re.search(r'name="csrf" value="([^"]+)"',response.text)[1]
        assert client.post('/email/unsubscribe',data={'csrf':csrf},headers={'origin':'https://elsewhere.test'}).status_code==403
        response=client.post('/email/unsubscribe',data={'csrf':csrf,'user_id':bob})
        assert response.status_code==200 and 'Email stopped.' in response.text
        assert not client.cookies.get('jr_session')
    with Store(db) as store:
        expected=settings_before|{'email_enabled':False}
        assert store.settings(alice).model_dump()==expected and store.settings(bob).email_enabled
        assert store.db.execute('SELECT status FROM email_deliveries WHERE run_id=?',(identity,)).fetchone()[0]=='cancelled'
        assert not email_digests.process_one(store,config,lambda *_:pytest.fail('Unsubscribed send'))
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_unsubscribe_proofs_are_purpose_address_bound_and_do_not_enable_access(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        vault=Vault(key)
        wrong=vault.fernet.encrypt(json.dumps(['email-verification',alice,'alice@example.test']).encode()).decode()
        changed=urlsplit(unsubscribe.link(vault,alice,'previous@example.test','http://testserver')).query.split('token=')[1]
        for token in [wrong,changed,'invalid',None,'x'*3000]:
            with pytest.raises(ValueError):unsubscribe.owner(store,vault,token)


def test_every_worker_email_has_visible_authenticated_unsubscribe_and_plain_link(platform,config,monkeypatch):
    db,key,alice,bob=platform
    sent=[]
    monkeypatch.setattr(mail,'send',lambda cfg,row:sent.append((dict(row),BytesParser(policy=policy.default).parsebytes(mail.message(cfg,row)))) or ('sent',None))
    with Store(db) as store:
        enable(store,alice);run_digest(store,key,alice)
        with store.db:mail.enqueue(store,bob,'bob@example.test')
        email_verification.request(store,Vault(key),'signup@example.test')
        assert worker.mail_cycle(store,Vault(key),config,threading.Event())
        assert len(sent)==3
        for row,msg in sent:
            html=msg.get_body(preferencelist=('html',)).get_content()
            plain=msg.get_body(preferencelist=('plain',)).get_content()
            assert '>Unsubscribe</a>' in html and 'Unsubscribe from Job Radar email:' in plain
            assert row['unsubscribe_url'] in plain
            token=urlsplit(row['unsubscribe_url']).query.split('token=')[1]
            assert unsubscribe.owner(store,Vault(key),token)['id']==row['user_id']


def test_unsubscribe_stops_account_notices_but_explicit_signup_can_resume(platform,config):
    db,key,alice,bob=platform
    with Store(db) as store:
        vault=Vault(key)
        token=urlsplit(unsubscribe.link(vault,bob,'bob@example.test','http://testserver')).query.split('token=')[1]
        unsubscribe.confirm(store,vault,token)
        with store.db:mail.enqueue(store,bob,'bob@example.test')
        assert mail.process_one(store,config,lambda *_:pytest.fail('Account opted out'))
        assert store.db.execute('SELECT status FROM approval_emails WHERE user_id=?',(bob,)).fetchone()[0]=='cancelled'
        email_verification.request(store,vault,'new@example.test')
        uid=store.db.execute("SELECT id FROM users WHERE email='new@example.test'").fetchone()[0]
        token=urlsplit(unsubscribe.link(vault,uid,'new@example.test','http://testserver')).query.split('token=')[1]
        unsubscribe.confirm(store,vault,token)
        with store.db:store.db.execute('UPDATE email_verifications SET requested_at=0 WHERE user_id=?',(uid,))
        assert email_verification.request(store,vault,'new@example.test')
        assert store.db.execute('SELECT 1 FROM email_opt_outs WHERE user_id=?',(uid,)).fetchone()
        assert email_verification.process_one(store,vault,config,lambda *_:('sent',None))
