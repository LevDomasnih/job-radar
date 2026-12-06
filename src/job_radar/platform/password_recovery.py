"""Explicit mailbox recovery, independent of admission and automatic mail opt-out."""
import json
import secrets
import time
import uuid

from cryptography.fernet import InvalidToken

from job_radar.platform.email_verification import TOKEN
from job_radar.platform.security import digest
from job_radar.storage.repository import now

EXPIRED = 'This password reset link is invalid, expired or already used. Request a new link.'
LIFETIME = 1800


def cancel(store, user_id):
    store.db.execute("""UPDATE password_resets SET invalidated_at=COALESCE(invalidated_at,?),
        token_ciphertext=NULL,status=CASE WHEN status IN ('queued','sending') THEN 'cancelled' ELSE status END,
        updated_at=? WHERE user_id=? AND invalidated_at IS NULL""",(now(),now(),user_id))


def eligible(row):
    return bool(row and row['active'] and row['approval_status']=='approved'
                and row['password_enabled'] and row['email_verified_at'])


def request(store, vault, email):
    stamp=time.time()
    with store.transaction():

        owner=store.db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
        if not eligible(owner):return False
        uid=owner['id']
        recent=store.db.execute('SELECT * FROM password_resets WHERE user_id=? ORDER BY requested_at DESC LIMIT 1',(uid,)).fetchone()
        if recent and (stamp-recent['requested_at']<60 or recent['status'] in {'queued','sending'} and recent['expires_at']>stamp and not recent['invalidated_at']):return False
        if store.db.execute('SELECT count(*) FROM password_resets WHERE user_id=? AND requested_at>?',(uid,stamp-86400)).fetchone()[0]>=5:return False
        ident,token=str(uuid.uuid4()),secrets.token_urlsafe(32)
        encrypted=vault.fernet.encrypt(json.dumps(['password-reset',ident,uid,token]).encode()).decode()
        store.db.execute('''INSERT INTO password_resets
            (id,user_id,token_hash,token_ciphertext,requested_at,expires_at,password_version,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?)''',(ident,uid,digest(token),encrypted,stamp,stamp+LIFETIME,digest(owner['password_hash']),now(),now()))
        return True


def proof(store, token):
    if not isinstance(token,str) or not TOKEN.fullmatch(token):raise ValueError(EXPIRED)
    row=store.db.execute('''SELECT p.*,u.email,u.password_hash,u.active,u.approval_status,u.password_enabled,u.email_verified_at
        FROM password_resets p JOIN users u ON u.id=p.user_id WHERE p.token_hash=?''',(digest(token),)).fetchone()
    if (not eligible(row) or row['expires_at']<=time.time() or row['used_at'] or row['invalidated_at']
            or row['password_version']!=digest(row['password_hash'])):raise ValueError(EXPIRED)
    return row


def complete(store,token,encoded):
    with store.transaction():

        row=proof(store,token)
        uid=row['user_id']
        store.db.execute('UPDATE users SET password_hash=? WHERE id=?',(encoded,uid))
        store.db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
        store.db.execute('DELETE FROM session_devices WHERE user_id=?',(uid,))
        store.db.execute('DELETE FROM oauth_transactions WHERE user_id=?',(uid,))
        store.db.execute('DELETE FROM mcp_oauth_grants WHERE user_id=?',(uid,))
        store.db.execute('UPDATE password_resets SET used_at=? WHERE id=?',(now(),row['id']))
        cancel(store,uid)


def recover(store):
    with store.transaction():
        store.db.execute("UPDATE password_resets SET status='uncertain',token_ciphertext=NULL,error_code='worker_restarted',updated_at=? WHERE status='sending'",(now(),))


def process_one(store,vault,config,send_mail=None):
    if send_mail is None:
        from job_radar.platform.mail import send
        send_mail=send
    stamp = time.time()
    has_expired = store.db.execute(
        "SELECT 1 FROM password_resets WHERE expires_at<=? AND invalidated_at IS NULL LIMIT 1", (stamp,)
    ).fetchone()
    has_due = bool(config) and store.db.execute(
        "SELECT 1 FROM password_resets WHERE status='queued' AND next_attempt_at<=? LIMIT 1", (stamp,)
    ).fetchone()
    if not has_expired and not has_due:
        return False
    with store.transaction():

        store.db.execute("""UPDATE password_resets SET token_ciphertext=NULL,invalidated_at=COALESCE(invalidated_at,?),
            status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,updated_at=?
            WHERE expires_at<=? AND invalidated_at IS NULL""",(now(),now(),time.time()))
        if not config:return False
        row=store.db.execute("SELECT * FROM password_resets WHERE status='queued' AND next_attempt_at<=? ORDER BY requested_at LIMIT 1",(time.time(),)).fetchone()
        if not row:return False
        try:
            purpose,ident,uid,token=json.loads(vault.fernet.decrypt(row['token_ciphertext'].encode()))
            if purpose!='password-reset' or ident!=row['id'] or uid!=row['user_id'] or digest(token)!=row['token_hash']:raise ValueError
            valid=proof(store,token)
        except (InvalidToken,ValueError,TypeError,AttributeError):
            store.db.execute("UPDATE password_resets SET status='cancelled',token_ciphertext=NULL,invalidated_at=?,updated_at=? WHERE id=?",(now(),now(),row['id']))
            return True
        store.db.execute("UPDATE password_resets SET status='sending',attempts=attempts+1,updated_at=? WHERE id=?",(now(),row['id']))
    outcome,code=send_mail(config,dict(row)|{'recipient':valid['email'],'purpose':'password-reset','token':token})
    if outcome=='retry':outcome='queued' if row['attempts']+1<3 else 'failed'
    with store.transaction():
        store.db.execute("""UPDATE password_resets SET status=?,error_code=?,next_attempt_at=?,updated_at=?,
            token_ciphertext=CASE WHEN ?='queued' THEN token_ciphertext ELSE NULL END WHERE id=? AND status='sending'""",
            (outcome,code,time.time()+60*(2**min(row['attempts'],2)),now(),outcome,row['id']))
    return True
