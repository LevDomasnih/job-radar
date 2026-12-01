import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser

import pytest
from fastapi.testclient import TestClient

from job_radar.platform import accounts, email_verification as verification, mail, sessions, worker
from job_radar.platform.security import Vault, digest, password_hash, password_matches
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import PASSWORD, platform, sign_in


def registration_token(store,key,email='new@example.test'):
    vault=Vault(key)
    verification.request(store,vault,email)
    row=store.db.execute('SELECT v.* FROM email_verifications v JOIN users u ON u.id=v.user_id WHERE u.email=? ORDER BY requested_at DESC LIMIT 1',(email,)).fetchone()
    token=json.loads(vault.fernet.decrypt(row['token_ciphertext'].encode()))[3]
    return row['user_id'],token


def verified_pending(db,key,email='new@example.test',password=PASSWORD):
    with Store(db) as store:
        uid,token=registration_token(store,key,email)
        verification.complete(store,token,password_hash(password))
    return uid


def request_registration(client,email='new@example.test'):
    client.get('/register')
    return client.post('/register',data={'csrf':client.cookies['jr_login_csrf'],'email':email})


def link_token(db,key,email='new@example.test'):
    with Store(db) as store:
        row=store.db.execute('SELECT v.token_ciphertext FROM email_verifications v JOIN users u ON u.id=v.user_id WHERE u.email=? ORDER BY requested_at DESC LIMIT 1',(email,)).fetchone()
        return json.loads(Vault(key).fernet.decrypt(row[0].encode()))[3]


@pytest.fixture
def config():
    return mail.Config('smtp.example.test',587,'test-user','synthetic-smtp-password','sender@example.test','https://jobs.example.test')


def test_email_first_form_cannot_set_password_or_admin_and_existing_response_is_uniform(platform):
    db,key,*_=platform
    with TestClient(create_app(db,key)) as client:
        page=client.get('/register')
        assert 'name="password"' not in page.text and 'Send verification link' in page.text
        csrf=client.cookies['jr_login_csrf']
        data={'csrf':csrf,'password':'attacker-chosen-password','is_admin':'1','active':'1'}
        new=client.post('/register',data=data|{'email':'new@example.test'})
        existing=client.post('/register',data=data|{'email':'alice@example.test'})
        assert new.status_code==existing.status_code==200
        assert new.text.replace('new@example.test','mail@example.test')==existing.text.replace('alice@example.test','mail@example.test')
        assert 'Check your email' in new.text and not client.cookies.get('jr_session')
    with Store(db) as store:
        user=store.db.execute("SELECT * FROM users WHERE email='new@example.test'").fetchone()
        assert not user['password_enabled'] and not user['email_verified_at'] and not user['active'] and not user['is_admin']
        assert not password_matches(user['password_hash'],'attacker-chosen-password')
        assert store.db.execute('SELECT count(*) FROM email_verifications').fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM approval_emails').fetchone()


def test_scanner_get_is_read_only_url_is_cleared_and_secure_cookie_not_html_contains_proof(platform):
    db,key,*_=platform
    app=create_app(db,key,secure_cookies=True)
    with TestClient(app,base_url='https://testserver') as client:
        request_registration(client)
        token=link_token(db,key)
        response=client.get('/verify-email',params={'token':token},follow_redirects=False)
        assert response.status_code==303 and response.headers['location']=='/register/complete'
        cookie=response.headers['set-cookie']
        assert 'HttpOnly' in cookie and 'Secure' in cookie and 'SameSite=lax' in cookie and 'Path=/register/complete' in cookie
        assert response.headers['referrer-policy']=='no-referrer' and response.headers['cache-control']=='no-store'
        page=client.get('/register/complete')
        assert page.status_code==200 and 'Choose your password' in page.text and token not in page.text
        assert 'Request a new verification link' not in page.text
        assert page.headers['referrer-policy']=='same-origin'
        client.get('/verify-email',params={'token':token})
        with Store(db) as store:
            row=verification.proof(store,token)
            assert not row['used_at'] and not row['email_verified_at'] and not row['active']
        with TestClient(app,base_url='https://testserver') as owner:
            page=owner.get('/verify-email',params={'token':token})
            assert page.status_code==200
            result=owner.post('/register/complete',data={'csrf':owner.cookies['jr_login_csrf'],'password':PASSWORD,'password_confirmation':PASSWORD})
            assert 'Waiting for approval' in result.text and not owner.cookies.get('jr_session')
        expired=client.get('/register/complete')
        assert expired.status_code==400 and 'Request a new verification link' in expired.text
    with Store(db) as store:
        user=store.db.execute("SELECT * FROM users WHERE email='new@example.test'").fetchone()
        assert user['email_verified_at'] and user['password_enabled'] and not user['active'] and user['approval_status']=='pending'
        assert password_matches(user['password_hash'],PASSWORD)
        assert not store.db.execute('SELECT 1 FROM email_verifications WHERE token_ciphertext IS NOT NULL').fetchone()


def test_proof_post_needs_csrf_origin_valid_matching_password_and_no_secret_drafts(platform):
    db,key,*_=platform
    with TestClient(create_app(db,key)) as client:
        request_registration(client)
        token=link_token(db,key)
        client.get('/verify-email',params={'token':token})
        data={'password':PASSWORD,'password_confirmation':PASSWORD}
        assert client.post('/register/complete',data=data).status_code==403
        data['csrf']=client.cookies['jr_login_csrf']
        assert client.post('/register/complete',data=data,headers={'origin':'https://untrusted.example'}).status_code==403
        result=client.post('/register/complete',data=data|{'password_confirmation':'another-private-password'})
        assert result.status_code==400 and 'Passwords do not match' in result.text
        assert PASSWORD not in result.text and 'another-private-password' not in result.text
        result=client.post('/register/complete',data=data|{'password':'short','password_confirmation':'short'})
        assert result.status_code==400 and '12–256' in result.text
        with Store(db) as store:assert verification.proof(store,token)
        result=client.post('/register/complete',data=data)
        assert result.status_code==200
        assert client.post('/register/complete',data=data).status_code==400


@pytest.mark.parametrize('query',[{}, {'token':'bad'}, {'token':'A'*43,'next':'https://untrusted.example'}])
def test_bad_or_expired_links_never_echo_tokens_or_create_accounts(platform,query):
    with TestClient(create_app(*platform[:2])) as client:
        response=client.get('/verify-email',params=query)
        assert response.status_code==400 and 'Link unavailable' in response.text
        assert response.headers['referrer-policy']=='no-referrer'
        assert 'A'*43 not in response.text
    with Store(platform[0]) as store:assert store.db.execute('SELECT count(*) FROM users').fetchone()[0]==2


def test_expiry_duplicate_query_and_account_disable_invalidate_proof(platform):
    db,key,*_=platform
    with Store(db) as store:
        uid,token=registration_token(store,key)
        with store.db:store.db.execute('UPDATE email_verifications SET expires_at=0')
        with pytest.raises(ValueError,match='invalid, expired'):verification.proof(store,token)
        with store.db:store.db.execute('UPDATE email_verifications SET expires_at=?',(time.time()+86400,))
    with TestClient(create_app(db,key)) as client:
        assert client.get('/verify-email',params=[('token',token),('token',token)]).status_code==400
        csrf=sign_in(client)
        assert client.post('/admin/users/'+uid,data={'csrf':csrf,'expected':'pending','action':'disable'}).status_code==200
    with Store(db) as store:
        with pytest.raises(ValueError):verification.proof(store,token)
        assert not verification.request(store,Vault(key),'new@example.test')


def test_completion_replaces_preclaimed_credentials_and_never_confirms_attackers_google(platform):
    db,key,*_=platform
    with Store(db) as store:
        with store.db:
            uid=accounts.create(store,'new@example.test',password_hash('attacker-chosen-password'),password_enabled=True)
            store.db.execute('INSERT INTO google_identities VALUES (?,?,?,?)',('attacker-subject',uid,'new@example.test','historical'))
        sessions.issue(store,uid)
        _,token=registration_token(store,key)
        verification.complete(store,token,password_hash(PASSWORD))
        row=store.db.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        assert password_matches(row['password_hash'],PASSWORD) and not password_matches(row['password_hash'],'attacker-chosen-password')
        assert not store.db.execute('SELECT 1 FROM google_identities WHERE user_id=?',(uid,)).fetchone()
        assert not store.db.execute('SELECT 1 FROM sessions WHERE user_id=?',(uid,)).fetchone()
        assert not store.db.execute('SELECT 1 FROM session_devices WHERE user_id=?',(uid,)).fetchone()
        assert not row['active']


def test_admin_cannot_approve_or_enable_unverified_account_and_can_reopen_rejected_signup(platform):
    db,key,*_=platform
    with Store(db) as store:uid,token=registration_token(store,key)
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert 'new@example.test' not in client.get('/admin').text
        page=client.get('/admin?view=unverified')
        assert 'new@example.test' in page.text and 'Awaiting email verification' in page.text and token not in page.text
        assert 'value="approve"' not in page.text
        path='/admin/users/'+uid
        assert client.post(path,data={'csrf':csrf,'action':'approve','expected':'pending'}).status_code==409
        assert client.post(path,data={'csrf':csrf,'action':'disable','expected':'pending'}).status_code==200
        assert client.post(path,data={'csrf':csrf,'action':'enable','expected':'disabled'}).status_code==409
        assert client.post(path,data={'csrf':csrf,'action':'reopen','expected':'disabled'}).status_code==200
    with Store(db) as store:
        assert store.db.execute('SELECT active,approval_status FROM users WHERE id=?',(uid,)).fetchone()[:]==(0,'pending')
        assert not store.db.execute('SELECT 1 FROM approval_emails').fetchone()


def test_approval_after_proof_sends_only_normal_login_link_and_preserves_trusted_sessions(platform,config):
    db,key,*_=platform
    uid=verified_pending(db,key)
    with TestClient(create_app(db,key)) as client:
        csrf=sign_in(client)
        assert 'new@example.test' in client.get('/admin').text
        assert client.post('/admin/users/'+uid,data={'csrf':csrf,'action':'approve','expected':'pending'}).status_code==200
        sign_in(client,'new@example.test')
        assert client.get('/export').status_code==200
    with Store(db) as store:
        row=store.db.execute('SELECT * FROM approval_emails WHERE user_id=?',(uid,)).fetchone()
        text=BytesParser(policy=policy.default).parsebytes(mail.message(config,row)).get_body(preferencelist=('plain',)).get_content()
        assert config.origin+'/login' in text and '/verify-email' not in text


def test_resend_cooldown_daily_cap_and_old_link_survives_resend_then_all_links_are_consumed(platform):
    db,key,*_=platform
    with Store(db) as store:
        uid,first=registration_token(store,key)
        vault=Vault(key)
        assert not verification.request(store,vault,'new@example.test')
        for _ in range(4):
            with store.db:
                store.db.execute("UPDATE email_verifications SET requested_at=requested_at-61,status='sent',token_ciphertext=NULL WHERE user_id=?",(uid,))
            assert verification.request(store,vault,'new@example.test')
        latest=store.db.execute('SELECT token_ciphertext FROM email_verifications ORDER BY requested_at DESC LIMIT 1').fetchone()[0]
        last=json.loads(vault.fernet.decrypt(latest.encode()))[3]
        with store.db:store.db.execute("UPDATE email_verifications SET requested_at=requested_at-61,status='sent',token_ciphertext=NULL")
        assert not verification.request(store,vault,'new@example.test')
        assert verification.proof(store,first)
        verification.complete(store,last,password_hash(PASSWORD))
        with pytest.raises(ValueError):verification.proof(store,first)
        assert store.db.execute('SELECT count(*) FROM email_verifications').fetchone()[0]==5


def test_outbox_payload_is_bound_encrypted_and_cleared_after_send_and_token_is_only_in_mail(platform,config):
    db,key,*_=platform
    with Store(db) as store:
        uid,token=registration_token(store,key)
        row=store.db.execute('SELECT * FROM email_verifications').fetchone()
        assert token not in json.dumps(dict(row)) and row['token_hash']==digest(token)
        sent=[]
        def transport(config,row):
            sent.append(mail.message(config,row));return 'sent',None
        assert verification.process_one(store,Vault(key),config,transport)
        assert not verification.process_one(store,Vault(key),config,lambda *_:pytest.fail('Duplicate send'))
        message=BytesParser(policy=policy.default).parsebytes(sent[0])
        assert message['Subject']=='Verify your email for Job Radar'
        assert token not in message['Message-ID']
        assert config.origin+'/verify-email?token='+token in message.get_body(preferencelist=('plain',)).get_content()
        actual=store.db.execute('SELECT * FROM email_verifications').fetchone()
        assert actual['status']=='sent' and actual['token_ciphertext'] is None
        assert verification.proof(store,token)


@pytest.mark.parametrize('outcome',['uncertain','failed'])
def test_failed_or_uncertain_mail_is_not_automatically_replayed(platform,config,outcome):
    db,key,*_=platform
    with Store(db) as store:
        uid,token=registration_token(store,key)
        assert verification.process_one(store,Vault(key),config,lambda *_:(outcome,'safe_error'))
        assert not verification.process_one(store,Vault(key),config,lambda *_:pytest.fail('Unsafe replay'))
        assert store.db.execute('SELECT token_ciphertext FROM email_verifications').fetchone()[0] is None
        if outcome=='uncertain':assert verification.proof(store,token)


def test_transient_mail_retries_are_bounded_and_restart_erases_ambiguous_payload(platform,config):
    db,key,*_=platform
    with Store(db) as store:
        registration_token(store,key)
        for attempt in range(3):
            assert verification.process_one(store,Vault(key),config,lambda *_:('retry','connection_failed'))
            with store.db:store.db.execute('UPDATE email_verifications SET next_attempt_at=0')
        row=store.db.execute('SELECT * FROM email_verifications').fetchone()
        assert row['status']=='failed' and row['attempts']==3 and row['token_ciphertext'] is None
        with store.db:store.db.execute("UPDATE email_verifications SET status='sending'")
        verification.recover(store)
        assert store.db.execute('SELECT status FROM email_verifications').fetchone()[0]=='uncertain'


def test_wrong_owner_ciphertext_is_not_sent_and_expired_payloads_are_cleared_without_smtp(platform,config):
    db,key,*_=platform
    with Store(db) as store:
        uid,token=registration_token(store,key)
        item=store.db.execute('SELECT * FROM email_verifications').fetchone()
        vault=Vault(key)
        swapped=vault.fernet.encrypt(json.dumps(['email-verification',item['id'],'other-user',token]).encode()).decode()
        with store.db:store.db.execute('UPDATE email_verifications SET token_ciphertext=?',(swapped,))
        assert verification.process_one(store,vault,config,lambda *_:pytest.fail('Wrong owner'))
        assert store.db.execute('SELECT error_code FROM email_verifications').fetchone()[0]=='payload_unavailable'
        with store.db:store.db.execute("UPDATE email_verifications SET expires_at=0,invalidated_at=NULL,status='queued',token_ciphertext=?",(swapped,))
        assert not verification.process_one(store,vault,None)
        assert store.db.execute('SELECT status,token_ciphertext FROM email_verifications').fetchone()[:]==('cancelled',None)


def test_two_concurrent_password_setups_have_only_one_winner(platform):
    db,key,*_=platform
    with Store(db) as store:uid,token=registration_token(store,key)
    hashes=[password_hash('first-owner-password'),password_hash('second-owner-password')]
    barrier=threading.Barrier(2)
    def finish(encoded):
        with Store(db) as store:
            barrier.wait()
            try:verification.complete(store,token,encoded);return encoded
            except ValueError:return None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(finish,hashes))
    assert sum(item is not None for item in results)==1
    with Store(db) as store:assert store.db.execute('SELECT password_hash FROM users WHERE id=?',(uid,)).fetchone()[0]==next(item for item in results if item)


def test_missing_master_key_never_replaces_queued_proof_encryption(platform):
    db,key,*_=platform
    with Store(db) as store:registration_token(store,key)
    key.unlink()
    with pytest.raises(ValueError,match='Master key is missing'):create_app(db,key)
    with pytest.raises(ValueError,match='Master key is missing'):worker.worker(db,key,once=True)
    assert not key.exists()


def test_mail_sender_can_deliver_while_a_job_run_is_active(platform,config,monkeypatch):
    db,key,alice,*_=platform
    with Store(db) as store:
        registration_token(store,key)
        run=store.enqueue(alice,'evaluate')
        with store.db:
            store.db.execute("UPDATE app_runs SET status='running' WHERE id=?",(run,))
            store.db.execute("INSERT INTO mail_state VALUES (1,'ready',?)",(time.time(),))
    accepted=threading.Event();stopping=threading.Event()
    def send(*_):accepted.set();return 'sent',None
    monkeypatch.setattr(mail,'send',send)
    thread=threading.Thread(target=worker.mail_loop,args=(db,key,config,stopping,threading.Lock()))
    thread.start()
    try:assert accepted.wait(5)
    finally:stopping.set();thread.join(5)
    assert not thread.is_alive()
    with Store(db) as store:
        assert store.db.execute('SELECT status FROM email_verifications').fetchone()[0]=='sent'
        assert store.db.execute('SELECT status FROM app_runs WHERE id=?',(run,)).fetchone()[0]=='running'


def test_authoritative_google_cancels_unverified_claims_and_new_third_party_claims_cannot_bind(platform):
    db,key,*_=platform
    with Store(db) as store:
        uid,token=registration_token(store,key,'owner@gmail.com')
        actual,active=accounts.google_signin(store,{'email':'owner@gmail.com','sub':'authoritative-owner','authoritative':True})
        assert actual==uid and not active
        with pytest.raises(ValueError):verification.proof(store,token)
        with pytest.raises(ValueError,match='Verify your email'):
            accounts.google_signin(store,{'email':'thirdparty@example.test','sub':'unbound','authoritative':False})
        assert not store.db.execute("SELECT 1 FROM google_identities WHERE subject='unbound'").fetchone()


def test_concurrent_public_requests_enqueue_exactly_one_mail(platform):
    db,key,*_=platform
    Vault(key)  # Application startup creates the persistent key before requests.
    barrier=threading.Barrier(8)
    def submit(_):
        with Store(db) as store:
            vault=Vault(key)
            barrier.wait(timeout=10)
            return verification.request(store,vault,'shared@example.test')
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(submit,range(8)))==1
    with Store(db) as store:
        assert store.db.execute("SELECT count(*) FROM users WHERE email='shared@example.test'").fetchone()[0]==1
        assert store.db.execute('SELECT count(*) FROM email_verifications').fetchone()[0]==1


def test_completion_during_smtp_cannot_revive_or_retry_cancelled_proof(platform,config):
    db,key,*_=platform
    encoded=password_hash(PASSWORD)
    with Store(db) as store:uid,token=registration_token(store,key)
    def accepted_or_retry(*_):
        with Store(db) as owner:verification.complete(owner,token,encoded)
        return 'retry','connection_failed'
    with Store(db) as store:
        assert verification.process_one(store,Vault(key),config,accepted_or_retry)
        row=store.db.execute('SELECT * FROM email_verifications').fetchone()
        assert row['status']=='cancelled' and row['used_at'] and row['invalidated_at'] and not row['token_ciphertext']
        assert not verification.process_one(store,Vault(key),config,lambda *_:pytest.fail('Consumed proof replay'))
        assert not store.db.execute('SELECT active FROM users WHERE id=?',(uid,)).fetchone()[0]


def test_worker_detects_dead_mail_thread_and_joins_before_releasing_lock(platform,monkeypatch):
    joined=[]
    class DeadSender:
        def __init__(self,**_):pass
        def start(self):pass
        def is_alive(self):return False
        def join(self):joined.append(True)
    monkeypatch.setattr(worker.threading,'Thread',DeadSender)
    with pytest.raises(RuntimeError,match='Email sender stopped'):
        worker.worker(*platform[:2])
    assert joined==[True]
