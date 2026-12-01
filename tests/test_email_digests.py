"""Offline channel selection, private outbox, recovery and multipart rendering."""
import json
import sqlite3
import time
from email import policy
from email.parser import BytesParser
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import email_digests as digest,mail
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.run_execution import execute_run
from job_radar.platform.results import save_evaluation
from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform,sign_in
from test_telegram import seed


@pytest.fixture
def config():
    return mail.Config('smtp.example.test',587,'user','private-smtp-secret','sender@example.test','https://jobs.example.test')


def enable(store,owner,email=True,telegram=False,summary='Complete digest summary.'):
    settings,_=seed(store,owner,summary)
    settings.email_enabled,settings.telegram_enabled=email,telegram
    settings.telegram_chat='123456'
    store.save_settings(owner,settings)
    with store.db:store.db.execute("UPDATE users SET email_verified_at='verified' WHERE id=?",(owner,))
    return settings


def run_digest(store,key,owner,telegram_client=None):
    identity=store.enqueue(owner,'notify')
    status=execute_run(store,Vault(key),store.claim(),telegram_client=telegram_client)
    return identity,status


@pytest.mark.parametrize('email,telegram',[(False,False),(True,False),(False,True),(True,True)])
def test_independent_channel_combinations_and_account_results(platform,config,email,telegram):
    db,key,alice,bob=platform
    sent=[]
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(lambda request:sent.append(request) or httpx.Response(200,json={'ok':True,'result':{'message_id':42}}))) as client:
        enable(store,alice,email,telegram)
        store.save_secret(alice,'telegram','synthetic-bot-token',Vault(key))
        run,status=run_digest(store,key,alice,client)
        assert status=='complete' and len(sent)==int(telegram)
        assert store.db.execute('SELECT count(*) FROM email_deliveries').fetchone()[0]==int(email)
        assert not store.db.execute('SELECT 1 FROM email_notified_jobs').fetchone()
        if email:
            row=store.db.execute('SELECT * FROM email_deliveries').fetchone()
            assert row['recipient']=='alice@example.test' and row['run_id']==run
            assert len(store.run_results(alice,run))==1 and store.run_results(bob,run)==[]
            assert digest.process_one(store,config,lambda *_:('sent',None))
            assert not digest.process_one(store,config,lambda *_:pytest.fail('Duplicate send'))
            assert store.db.execute('SELECT count(*) FROM email_notified_jobs').fetchone()[0]==1
        assert store.db.execute('SELECT count(*) FROM notified_jobs').fetchone()[0]==int(telegram)
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_email_is_reserved_while_queued_and_uncertain_then_deduplicated_after_acceptance(platform,config):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice)
        first,_=run_digest(store,key,alice)
        run_digest(store,key,alice)
        assert store.db.execute('SELECT count(*) FROM email_deliveries').fetchone()[0]==1
        assert not digest.process_one(store,None)
        assert digest.process_one(store,config,lambda *_:('uncertain','acceptance_unknown'))
        run_digest(store,key,alice)
        assert store.db.execute('SELECT count(*) FROM email_deliveries').fetchone()[0]==1
        row=store.db.execute('SELECT * FROM email_deliveries').fetchone()
        before=row['payload_json']
        with pytest.raises(ValueError,match='possible duplicate'):digest.retry(store,alice,row['id'],'uncertain')
        digest.retry(store,alice,row['id'],'uncertain',True)
        assert digest.process_one(store,config,lambda *_:('sent',None))
        assert store.db.execute('SELECT payload_json FROM email_deliveries').fetchone()[0]==before
        run_digest(store,key,alice)
        assert store.db.execute('SELECT count(*) FROM email_deliveries').fetchone()[0]==1
        assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==4


def test_telegram_failure_does_not_block_email_and_email_failure_does_not_rewrite_run(platform,config):
    db,key,alice,_=platform
    with Store(db) as store,httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(403,json={'ok':False,'error_code':403}))) as client:
        enable(store,alice,True,True)
        store.save_secret(alice,'telegram','synthetic-token',Vault(key))
        identity,status=run_digest(store,key,alice,client)
        assert status=='partial'
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='queued'
        assert digest.process_one(store,config,lambda *_:('failed','smtp_rejected'))
        assert store.db.execute('SELECT status FROM app_runs WHERE id=?',(identity,)).fetchone()[0]=='partial'
        assert len(store.run_results(alice,identity))==1


@pytest.mark.parametrize('change',["UPDATE users SET active=0","UPDATE users SET email_verified_at=NULL","UPDATE users SET email='changed@example.test'"])
def test_delivery_rechecks_live_verified_owner_before_transport(platform,config,change):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice);run_digest(store,key,alice)
        with store.db:store.db.execute(change+' WHERE id=?',(alice,))
        assert digest.process_one(store,config,lambda *_:pytest.fail('Invalid owner'))
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='cancelled'
        assert not store.db.execute('SELECT 1 FROM email_notified_jobs').fetchone()


def test_settings_are_owner_scoped_verified_and_preserve_other_sections_and_legacy_forms(platform):
    db,key,alice,bob=platform
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        data={'csrf':csrf,'email_enabled':'on','telegram_enabled':'on','notification_min':'8','notification_limit':'3','recipient':'attacker@example.test','user_id':bob}
        assert client.post('/connections/notifications',data=data).status_code==400
        with Store(db) as store:
            assert not store.settings(alice).email_enabled
            enable(store,alice)
            semantic=store.settings(alice).evaluation_config()
        assert client.post('/connections/notifications',data=data|{'notification_min':'11'}).status_code==400
        error=client.post('/connections/notifications',data=data|{'notification_min':'11'}).text
        assert 'name="email_enabled" checked' in error and 'value="11"' in error
        assert client.post('/connections/notifications',data=data).status_code==200
        assert client.post('/connections/notifications',data={'email_enabled':'on'}).status_code==403
        assert client.post('/connections/notifications',data=data,headers={'Origin':'https://evil.example'}).status_code==403
        client.post('/connections/telegram',data={'csrf':csrf,'notification_min':'7','notification_limit':'4','telegram_enabled':'on'})
        assert client.post('/connections/telegram',data={'csrf':csrf,'telegram_enabled':'on'}).status_code==200
        client.post('/connections/ai',data={'csrf':csrf,'screening':'rules','summaries':'on'})
        with Store(db) as store:
            actual=store.settings(alice)
            assert actual.email_enabled and actual.telegram_enabled and actual.notification_min==7
            assert not store.settings(bob).email_enabled
            assert actual.evaluation_config()==semantic
            assert not store.db.execute('SELECT 1 FROM email_deliveries').fetchone()


def test_website_only_pauses_all_channels_preserves_connection_and_digest_preferences(platform):
    import time
    db, key, alice, bob = platform
    with Store(db) as store:
        settings = enable(store, alice, telegram=True)
        settings.telegram_commands_enabled = True
        settings.telegram_command_user = '123456'
        settings.notification_min = 8
        settings.notification_limit = 3
        settings.notify_review = True
        store.save_settings(alice, settings)
        bob_before = store.settings(bob).model_dump()
        with store.transaction():
            store.db.execute('INSERT INTO telegram_links (user_id,bot_key,code_hash,created_at,expires_at) VALUES (?,?,?,?,?)',
                             (alice, 'synthetic-bot', 'synthetic-link', time.time(), time.time() + 600))
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        response = client.post('/connections/notifications', data={
            'csrf': csrf, 'website_only': 'on', 'email_enabled': 'on', 'telegram_enabled': 'on',
            'telegram_commands_enabled': 'on', 'notification_min': 'invalid', 'notification_limit': '100',
        })
        assert response.status_code == 200
        with Store(db) as store:
            actual = store.settings(alice)
            assert not actual.email_enabled and not actual.telegram_enabled and not actual.telegram_commands_enabled
            assert actual.telegram_chat == '123456' and actual.telegram_command_user == '123456'
            assert (actual.notification_min, actual.notification_limit, actual.notify_review) == (8, 3, True)
            assert actual.evaluation_config() == settings.evaluation_config()
            assert actual.notifications_configured
            assert not store.db.execute('SELECT 1 FROM telegram_links WHERE user_id=?', (alice,)).fetchone()
            assert store.settings(bob).model_dump() == bob_before
        # Commands alone are a valid choice and must not render as website-only.
        response = client.post('/connections/notifications', data={
            'csrf': csrf, 'telegram_commands_present': '1', 'telegram_commands_enabled': 'on',
        })
        assert response.status_code == 200
        assert 'checked' not in response.text.split('name="website_only"')[1].split('>')[0]
        # An invalid digest draft retains an explicit unchecked commands choice.
        response = client.post('/connections/notifications', data={
            'csrf': csrf, 'telegram_commands_present': '1', 'telegram_enabled': 'on', 'notification_min': '11',
        })
        assert response.status_code == 400
        assert 'checked' not in response.text.split('name="telegram_commands_enabled"')[1].split('>')[0]


def test_optout_cancels_queued_email_and_saving_telegram_commands_preserves_channels(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice,True,True)
        store.save_secret(alice,'telegram','synthetic',Vault(key))
        # Enqueue email only; avoid Telegram networking in this test.
        with store.db:
            run=store.enqueue(alice,'notify')
        with store.db:digest.enqueue(store,alice,run,store.settings(alice),{},'complete')
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.post('/connections/telegram',data={'csrf':csrf,'telegram_commands_enabled':'on'}).status_code==200
        with Store(db) as store:assert store.settings(alice).email_enabled and store.settings(alice).telegram_enabled
        assert client.post('/connections/notifications',data={'csrf':csrf,'telegram_enabled':'on'}).status_code==200
    with Store(db) as store:
        assert not store.settings(alice).email_enabled and store.settings(alice).telegram_enabled
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='cancelled'


def test_retry_requires_current_owner_state_consent_and_does_not_create_work(platform,config):
    db,key,alice,bob=platform
    with Store(db) as store:
        enable(store,alice);identity,_=run_digest(store,key,alice)
        digest.process_one(store,config,lambda *_:('uncertain','acceptance_unknown'))
        row=dict(store.db.execute('SELECT * FROM email_deliveries').fetchone())
    path='/email-deliveries/'+row['id']+'/retry'
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client,'bob@example.test')
        assert client.post(path,data={'csrf':csrf,'expected':'uncertain','accept_duplicate':'on'}).status_code==404
        assert identity not in client.get('/runs').text
        assert client.get('/runs/'+identity).status_code==404
        csrf=sign_in(client)
        assert client.post(path,data={'expected':'uncertain'}).status_code==403
        assert client.post(path,data={'csrf':csrf,'expected':'uncertain'}).status_code==400
        assert client.post(path,data={'csrf':csrf,'expected':'uncertain','accept_duplicate':'on'}).status_code==200
        assert client.post(path,data={'csrf':csrf,'expected':'uncertain','accept_duplicate':'on'}).status_code==400
        assert 'Retry email' not in client.get('/runs/'+identity).text
    with Store(db) as store:
        assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='queued'


def test_definite_failures_retry_three_times_and_restart_never_replays_sending(platform,config):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice);run_digest(store,key,alice)
    for attempt in range(3):
        with Store(db) as store:
            assert digest.process_one(store,config,lambda *_:('retry','connection_failed'))
            row=store.db.execute('SELECT * FROM email_deliveries').fetchone()
            assert row['attempts']==attempt+1 and row['status']==('queued' if attempt<2 else 'failed')
            assert not digest.process_one(store,config,lambda *_:pytest.fail('Backoff/exhausted'))
            with store.db:store.db.execute('UPDATE email_deliveries SET next_attempt_at=0')
    with Store(db) as store:
        with store.db:store.db.execute("UPDATE email_deliveries SET status='sending'")
        digest.recover(store)
        assert not digest.process_one(store,config,lambda *_:pytest.fail('Ambiguous replay'))
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='uncertain'


def test_completion_and_intent_are_atomic_and_failed_intent_keeps_results(platform,monkeypatch):
    db,key,alice,_=platform
    original=digest.enqueue
    def broken(store,*args):
        identity=original(store,*args)
        with sqlite3.connect(db) as observer:
            assert not observer.execute('SELECT 1 FROM email_deliveries').fetchone()
            assert observer.execute('SELECT status FROM app_runs').fetchone()[0]=='running'
        assert identity
        raise ValueError('private-credential-must-not-leak')
    monkeypatch.setattr(digest,'enqueue',broken)
    with Store(db) as store:
        enable(store,alice)
        identity,status=run_digest(store,key,alice)
        assert status=='partial'
        run=store.db.execute('SELECT * FROM app_runs WHERE id=?',(identity,)).fetchone()
        assert 'Email digest could not be queued' in run['error'] and 'private-credential' not in run['error']
        assert not store.db.execute('SELECT 1 FROM email_deliveries').fetchone()
        assert not store.run_results(alice,identity)
        assert store.db.execute('SELECT count(*) FROM evaluations').fetchone()[0]==1


def test_checkpoint_failure_after_acceptance_recovers_uncertain_without_acking(platform,config):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice);run_digest(store,key,alice)
        def accepted(*_):
            with store.db:store.db.execute("CREATE TRIGGER fail_sent BEFORE UPDATE ON email_deliveries WHEN NEW.status='sent' BEGIN SELECT RAISE(ABORT,'synthetic checkpoint failure'); END")
            return 'sent',None
        with pytest.raises(sqlite3.IntegrityError):digest.process_one(store,config,accepted)
        digest.recover(store)
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='uncertain'
        assert not store.db.execute('SELECT 1 FROM email_notified_jobs').fetchone()
        assert not digest.process_one(store,config,lambda *_:pytest.fail('Duplicate'))


def test_optional_issue_notice_survives_outbox_snapshot_and_both_digest_formats(platform):
    from test_telegram import render
    db,key,owner,_=platform
    with Store(db) as store:
        settings=enable(store,owner)
        _,assessment=seed(store,owner)
        assessment.issues=['bonus']
        job=dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        save_evaluation(store,owner,job,evaluation_key(job,settings),assessment,settings)
        run_digest(store,key,owner)
        payload=json.loads(store.db.execute('SELECT payload_json FROM email_deliveries').fetchone()[0])
    assert payload['jobs'][0]['assessment']['issues']==['bonus']
    _,plain,html=digest.content(payload,'https://jobs.example.test')
    notice='Assessment saved. Unavailable details: bonus details.'
    assert notice in plain and notice in html
    assert notice in render(payload['jobs'])[0]['text']


def test_mail_rendering_escapes_source_preserves_full_summary_and_uses_safe_run_links(platform,config):
    db,key,alice,_=platform
    summary='A complete summary with <script>untrusted</script> & evidence. '*35
    with Store(db) as store:
        enable(store,alice,summary=summary)
        identity,_=run_digest(store,key,alice)
        row=dict(store.db.execute('SELECT * FROM email_deliveries').fetchone())
    payload=json.loads(row['payload_json'])
    payload['jobs'][0]['title']='Engineer <img src=x onerror=alert(1)>'
    payload['jobs'][0]['url']='javascript:alert(1)'
    payload['jobs'][0]['location']='Germany · Remote'
    payload['jobs'][0]['work_mode']='remote'
    raw=mail.message(config,row|{'purpose':'digest','payload':payload})
    msg=BytesParser(policy=policy.default).parsebytes(raw)
    plain=msg.get_body(preferencelist=('plain',)).get_content()
    html=msg.get_body(preferencelist=('html',)).get_content()
    assert summary in plain and '&lt;script&gt;' in html and '<script>' not in html
    assert '&lt;img src=x onerror=alert(1)&gt;' in html and '<img src=x' not in html
    assert f'src="{config.origin}{mail.BRAND_ICON_STATIC_PATH}"' in html and 'cid:' not in html
    assert msg['X-Entity-Ref-ID']
    assert 'javascript:' not in html and 'javascript:' not in plain
    assert 'Germany · Remote · remote' not in plain
    for part in [plain,html]:
        assert config.origin+'/overview' in part and config.origin+'/jobs/1' in part and 'Notification preferences' in part
        assert '/runs/' not in part
        assert '/login?token=' not in part and 'private-smtp-secret' not in part
    assert 'Consolas' in html and 'role="presentation"' in html and 'Based on unverified posting claims.' not in html and 'evidence coverage' not in html
    assert msg['To']=='alice@example.test' and msg['Message-ID']==f"<digest-{row['id']}@example.test>"
    again=BytesParser(policy=policy.default).parsebytes(mail.message(config,row|{'purpose':'digest','payload':payload}))
    assert again['Message-ID']==msg['Message-ID']




def test_daily_new_digest_allowance_keeps_extra_work_queued_without_blocking_service_mail(platform,config,monkeypatch):
    db,key,alice,_=platform
    monkeypatch.setattr(digest,'DAILY_LIMIT',1)
    with Store(db) as store:
        enable(store,alice)
        run_digest(store,key,alice)
        assert digest.process_one(store,config,lambda *_:('sent',None))
        with store.db:store.db.execute("UPDATE jobs SET content_hash='fresh-notification-version' WHERE id=1")
        seed(store,alice,'Updated posting.')
        run_digest(store,key,alice)
        assert digest.process_one(store,config,lambda *_:pytest.fail('Daily allowance'))
        row=store.db.execute('SELECT * FROM email_deliveries ORDER BY created_at DESC LIMIT 1').fetchone()
        assert row['status']=='queued' and row['error_code']=='daily_limit' and row['next_attempt_at']>time.time()
        assert not digest.process_one(store,config,lambda *_:pytest.fail('Busy replay'))


def test_worker_mail_cycle_delivers_digest_without_a_new_job_run(platform,config,monkeypatch):
    from job_radar.platform.worker import worker
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice);run_digest(store,key,alice)
    submitted=[]
    monkeypatch.setattr(mail.Config,'environment',classmethod(lambda _:config))
    monkeypatch.setattr(mail,'send',lambda cfg,row:submitted.append(mail.message(cfg,row)) or ('sent',None))
    worker(db,key,once=True)
    assert len(submitted)==1 and BytesParser(policy=policy.default).parsebytes(submitted[0])['To']=='alice@example.test'
    with Store(db) as store:
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='sent'
        assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==1


def test_admin_disable_cancels_queued_digest_even_without_smtp(platform):
    db,key,alice,bob=platform
    with Store(db) as store:
        enable(store,bob);run_digest(store,key,bob)
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert client.post('/admin/users/'+bob,data={'csrf':csrf,'action':'disable','expected':'approved'}).status_code==200
    with Store(db) as store:
        assert store.db.execute('SELECT status FROM email_deliveries').fetchone()[0]=='cancelled'
        assert not digest.process_one(store,None)


def test_older_explicit_retry_cannot_erase_newer_material_version_deduplication(platform,config):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice);run_digest(store,key,alice)
        original=dict(store.db.execute('SELECT * FROM email_deliveries').fetchone())
        digest.process_one(store,config,lambda *_:('failed','smtp_rejected'))
        with store.db:store.db.execute("UPDATE jobs SET content_hash='new-material-version' WHERE id=1")
        seed(store,alice,'An updated posting summary.')
        run_digest(store,key,alice)
        digest.process_one(store,config,lambda *_:('sent',None))
        digest.retry(store,alice,original['id'],'failed')
        digest.process_one(store,config,lambda *_:('sent',None))
        run_digest(store,key,alice)
        assert store.db.execute('SELECT count(*) FROM email_deliveries').fetchone()[0]==2
        assert store.db.execute('SELECT count(*) FROM email_notified_jobs').fetchone()[0]==2


@pytest.mark.parametrize('corrupt_payload',['invalid-json','{}','[]'])
def test_corrupt_digest_fails_without_transport_or_blocking_the_mail_thread(platform,config,corrupt_payload):
    db,key,alice,_=platform
    with Store(db) as store:
        enable(store,alice);run_digest(store,key,alice)
        with store.db:store.db.execute('UPDATE email_deliveries SET payload_json=?',(corrupt_payload,))
        assert digest.process_one(store,config,lambda *_:pytest.fail('Invalid payload'))
        row=store.db.execute('SELECT status,error_code FROM email_deliveries').fetchone()
        assert tuple(row)==('failed','payload_unavailable')
        assert not digest.process_one(store,config)


def test_bot_quiet_reply_does_not_override_email_quiet_preference(platform,monkeypatch):
    from job_radar.platform import bot,run_execution as service
    from test_bot import enable as enable_bot,sync,update,KEY,ORIGIN,CLOCK
    db,key,alice,_=platform
    monkeypatch.setattr(service.discovery,'collect',lambda *args,**kwargs:[])
    with Store(db) as store:
        vault=Vault(key)
        enable(store,alice)
        settings=enable_bot(store,vault,alice)
        settings.screening,settings.summaries,settings.notification_min='rules',False,10
        settings.notify_quiet=False
        store.save_settings(alice,settings)
        sync(store,vault)
        bot.accept_update(store,vault,KEY,update(),ORIGIN,CLOCK)
        with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'ok':True,'result':{'message_id':42}}))) as client:
            assert execute_run(store,vault,store.claim(),telegram_client=client)=='complete'
        assert store.db.execute('SELECT count(*) FROM deliveries').fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM email_deliveries').fetchone()
        assert not store.settings(alice).notify_quiet


def test_turning_off_automatic_telegram_during_a_run_preserves_email_choice(platform):
    db,key,alice,_=platform
    with Store(db) as store:
        settings=enable(store,alice,True,True)
        run=store.enqueue(alice,'notify')
        settings.telegram_enabled=False;store.save_settings(alice,settings)
        with httpx.Client(transport=httpx.MockTransport(lambda _:pytest.fail('Telegram opted out'))) as client:
            assert execute_run(store,Vault(key),store.claim(),telegram_client=client)=='complete'
        assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
        assert store.db.execute('SELECT run_id FROM email_deliveries').fetchone()[0]==run
