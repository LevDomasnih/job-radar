"""Email-first admission: durable delivery, hashed proofs and owner-chosen passwords."""
import json
import re
import secrets
import time
import uuid

from cryptography.fernet import InvalidToken

from job_radar.platform import accounts
from job_radar.platform.security import digest
from job_radar.storage.repository import now

LIFETIME = 86400
RESEND_COOLDOWN = 60
MAX_DAILY_EMAILS = 5
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
EXPIRED = 'This verification link is invalid, expired or already used. Request a new link.'


def cancel(store, user_id):
    """Inside the caller's transaction. Never revive a claimed/in-flight send."""
    stamp = now()
    store.db.execute("""UPDATE email_verifications SET invalidated_at=COALESCE(invalidated_at,?),
        token_ciphertext=NULL,status=CASE WHEN status IN ('queued','sending') THEN 'cancelled' ELSE status END,
        updated_at=? WHERE user_id=? AND invalidated_at IS NULL""", (stamp,stamp,user_id))


def request(store, vault, email, *, timezone=None):
    """Uniform public response is handled by the route, including existing accounts.

    Resends create a fresh, bounded intent rather than replaying uncertain mail.
    Earlier unused links remain usable until expiry/completion to prevent a
    public resend request from invalidating the mailbox owner's current link.
    """
    stamp = time.time()
    with store.transaction():

        owner = store.db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
        if owner and (owner['active'] or owner['approval_status']!='pending' or owner['email_verified_at']):
            return False
        if not owner:
            uid = accounts.create(store,email,timezone=timezone)
        else:
            uid = owner['id']
        recent = store.db.execute('SELECT requested_at,status,expires_at,invalidated_at FROM email_verifications WHERE user_id=? ORDER BY requested_at DESC LIMIT 1',(uid,)).fetchone()
        if recent and (stamp-recent['requested_at']<RESEND_COOLDOWN or
                recent['status'] in {'queued','sending'} and recent['expires_at']>stamp and not recent['invalidated_at']):
            return False
        if store.db.execute('SELECT count(*) FROM email_verifications WHERE user_id=? AND requested_at>?',(uid,stamp-LIFETIME)).fetchone()[0]>=MAX_DAILY_EMAILS:
            return False
        ident, token = str(uuid.uuid4()), secrets.token_urlsafe(32)
        encrypted = vault.fernet.encrypt(json.dumps(['email-verification',ident,uid,token]).encode()).decode()
        store.db.execute('''INSERT INTO email_verifications
            (id,user_id,token_hash,token_ciphertext,requested_at,expires_at,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?)''',(ident,uid,digest(token),encrypted,stamp,stamp+LIFETIME,now(),now()))
        return True


def proof(store, token):
    if not isinstance(token,str) or not TOKEN.fullmatch(token):
        raise ValueError(EXPIRED)
    row = store.db.execute('''SELECT v.*,u.email,u.active,u.approval_status,u.email_verified_at
        FROM email_verifications v JOIN users u ON u.id=v.user_id WHERE v.token_hash=?''',(digest(token),)).fetchone()
    if (not row or row['expires_at']<=time.time() or row['used_at'] or row['invalidated_at']
            or row['active'] or row['approval_status']!='pending' or row['email_verified_at']):
        raise ValueError(EXPIRED)
    return row


def complete(store, token, encoded_password, *, timezone=None):
    """Recheck after password hashing; exactly one concurrent completion wins."""
    with store.transaction():

        row = proof(store,token)
        uid = row['user_id']
        auto_approve = not accounts.require_admin_approval(store)
        store.db.execute("""UPDATE users SET password_hash=?,password_enabled=1,
            email_verified_at=?,active=?,approval_status=? WHERE id=?""",(encoded_password,now(),int(auto_approve),'approved' if auto_approve else 'pending',uid))
        accounts._apply_initial_timezone(store, uid, timezone)
        # Email ownership must never confirm an earlier claimant's credentials
        # or a non-authoritative Google binding.
        store.db.execute('DELETE FROM google_identities WHERE user_id=?',(uid,))
        store.db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
        store.db.execute('DELETE FROM session_devices WHERE user_id=?',(uid,))
        store.db.execute('UPDATE email_verifications SET used_at=? WHERE id=?',(now(),row['id']))
        cancel(store,uid)
        if not auto_approve:
            from job_radar.platform import admin_notifications
            admin_notifications.enqueue_pending_approval(store, uid)
        return uid


def recover(store):
    with store.transaction():
        store.db.execute("""UPDATE email_verifications SET status='uncertain',token_ciphertext=NULL,
            error_code='worker_restarted',updated_at=? WHERE status='sending'""",(now(),))


def process_one(store, vault, config, send_mail=None):
    if send_mail is None:
        from job_radar.platform.mail import send
        send_mail = send
    stamp = time.time()
    has_expired = store.db.execute(
        "SELECT 1 FROM email_verifications WHERE expires_at<=? AND invalidated_at IS NULL LIMIT 1", (stamp,)
    ).fetchone()
    has_due = bool(config) and store.db.execute(
        "SELECT 1 FROM email_verifications WHERE status='queued' AND next_attempt_at<=? LIMIT 1", (stamp,)
    ).fetchone()
    if not has_expired and not has_due:
        return False
    with store.transaction():

        # Remove expired encrypted bearer payloads even when no mail is due.
        store.db.execute("""UPDATE email_verifications SET token_ciphertext=NULL,
            status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,
            invalidated_at=COALESCE(invalidated_at,?),updated_at=?
            WHERE expires_at<=? AND invalidated_at IS NULL""",(now(),now(),time.time()))
        if not config:
            return False
        row = store.db.execute("""SELECT v.*,u.email AS recipient,u.active,u.approval_status,u.email_verified_at
            FROM email_verifications v JOIN users u ON u.id=v.user_id
            WHERE v.status='queued' AND v.next_attempt_at<=? ORDER BY v.requested_at LIMIT 1""",(time.time(),)).fetchone()
        if not row:
            return False
        if row['active'] or row['approval_status']!='pending' or row['email_verified_at'] or row['used_at'] or row['invalidated_at']:
            cancel(store,row['user_id'])
            return True
        try:
            purpose, ident, uid, token = json.loads(vault.fernet.decrypt(row['token_ciphertext'].encode()))
            if (purpose!='email-verification' or ident!=row['id'] or uid!=row['user_id']
                    or not TOKEN.fullmatch(token) or digest(token)!=row['token_hash']):
                raise ValueError
        except (InvalidToken,ValueError,TypeError,AttributeError):
            store.db.execute("UPDATE email_verifications SET status='failed',token_ciphertext=NULL,error_code='payload_unavailable',updated_at=? WHERE id=?",(now(),row['id']))
            return True
        store.db.execute("UPDATE email_verifications SET status='sending',attempts=attempts+1,updated_at=? WHERE id=?",(now(),row['id']))
        approval_required = accounts.require_admin_approval(store)
    outcome,code = send_mail(config,dict(row)|{'purpose':'verification','token':token,'approval_required':approval_required})
    if outcome=='retry':
        outcome='queued' if row['attempts']+1<3 else 'failed'
    with store.transaction():
        store.db.execute("""UPDATE email_verifications SET status=?,error_code=?,next_attempt_at=?,updated_at=?,
            token_ciphertext=CASE WHEN ?='queued' THEN token_ciphertext ELSE NULL END
            WHERE id=? AND status='sending'""",
            (outcome,code,time.time()+60*(2**min(row['attempts'],2)),now(),outcome,row['id']))
    return True
