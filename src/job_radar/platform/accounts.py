"""Open registration with configurable administrator approval; private first-admin bootstrap only."""
import os
import re
import time
import uuid

from job_radar.platform.models import Settings, normalize_timezone
from job_radar.platform.security import DUMMY_HASH, digest
from job_radar.storage.repository import now


def default_require_admin_approval() -> bool:
    """Fail closed to requiring approval unless explicitly disabled via env."""
    raw = os.environ.get('JOB_RADAR_REQUIRE_ADMIN_APPROVAL', 'true').strip().lower()
    return raw not in {'false', '0', 'no', 'off'}


def require_admin_approval(store) -> bool:
    row = store.db.execute("SELECT value FROM app_settings WHERE key='require_admin_approval'").fetchone()
    if row is not None:
        return row['value'] != '0'
    return default_require_admin_approval()


def registration_policy(store) -> dict:
    env_default = default_require_admin_approval()
    row = store.db.execute("SELECT value FROM app_settings WHERE key='require_admin_approval'").fetchone()
    if row is not None:
        return {'required': row['value'] != '0', 'source': 'dashboard', 'env_default': env_default}
    return {'required': env_default, 'source': 'env', 'env_default': env_default}


def set_require_admin_approval(store, required: bool) -> None:
    store.db.execute(
        "INSERT INTO app_settings (key, value, updated_at) VALUES ('require_admin_approval', ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        ('1' if required else '0', now()),
    )


def email_address(value):
    email=str(value).strip().lower()
    if not 3<=len(email)<=254 or not re.fullmatch(r"[^\s@\x00-\x1f\x7f]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}",email):
        raise ValueError('Enter a valid email address')
    return email


def throttle(store,keys,window=900):
    """Count starts, including successful submissions, before hashing or outbound calls."""
    stamp=time.time()
    with store.transaction():

        for key,limit in keys:
            row=store.db.execute('SELECT failures,reset_at FROM login_attempts WHERE key=?',(digest(key),)).fetchone()
            if row and row['reset_at']>stamp and row['failures']>=limit:
                raise ValueError('Too many attempts. Try again in 15 minutes.')
        for key,limit in keys:
            store.db.execute('INSERT INTO login_attempts VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET failures=CASE WHEN reset_at<=? THEN 1 ELSE failures+1 END,reset_at=CASE WHEN reset_at<=? THEN excluded.reset_at ELSE reset_at END',(digest(key),stamp+window,stamp,stamp))


def has_admin(store):
    return bool(store.db.execute('SELECT 1 FROM users WHERE is_admin=1 LIMIT 1').fetchone())


def invitation(store,token_hash=None):
    # Retain the operator's one-time bootstrap link. Archived ordinary invitations
    # and email matches never grant access, including through Google sign-in.
    if not token_hash or has_admin(store):return None
    row=store.db.execute('SELECT * FROM bootstrap_invitations WHERE token_hash=? AND expires_at>? AND used_at IS NULL',
                         (token_hash,time.time())).fetchone()
    return dict(row)|{'admin':True} if row else None


def consume(store,invite):
    store.db.execute("UPDATE bootstrap_invitations SET used_at=? WHERE token_hash=? AND used_at IS NULL",(now(),invite['token_hash']))


def _apply_initial_timezone(store, uid, timezone):
    if not timezone:
        return
    tz = normalize_timezone(timezone, default="")
    if not tz:
        return
    settings = store.settings(uid)
    if settings.timezone != tz:
        settings.timezone = tz
        store.save_settings(uid, settings)


def create(store,email,encoded=DUMMY_HASH,password_enabled=False,approved=False,admin=False,verified=False,timezone=None):
    uid=str(uuid.uuid4())
    tz = normalize_timezone(timezone)
    store.db.execute('INSERT INTO users (id,email,password_hash,is_admin,active,created_at,approval_status,password_enabled,email_verified_at) VALUES (?,?,?,?,?,?,?,?,?)',
                     (uid,email,encoded,int(admin),int(approved),now(),'approved' if approved else 'pending',int(password_enabled),now() if verified else None))
    store.db.execute('INSERT INTO user_settings (user_id,settings_json,updated_at) VALUES (?,?,?)',(uid,Settings(timezone=tz).model_dump_json(),now()))
    store.db.execute('INSERT INTO workspace_state (user_id,setup_complete) VALUES (?,0)',(uid,))
    return uid


def local_signup(store,email,encoded,invite_hash=None,timezone=None):
    # Public registration must use email_verification and choose its password
    # after mailbox proof. This path is only the private operator bootstrap.
    if not invite_hash:
        raise ValueError('Verify your email before setting a registration password')
    with store.transaction():

        invite=invitation(store,token_hash=invite_hash) if invite_hash else None
        if invite_hash and (not invite or invite['email'].lower()!=email):
            raise ValueError('Invitation is invalid or expired')
        row=store.db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
        if row:
            # Possession of the emailed invitation can reclaim a pending email claim.
            # Replace its password; an earlier unverified registrant keeps no login.
            if not invite or row['approval_status']!='pending' and not (invite['admin'] and row['approval_status']=='approved'):
                raise ValueError('An account already exists for this email')
            uid=row['id']
            store.db.execute("UPDATE users SET password_hash=?,password_enabled=1,active=1,approval_status='approved',is_admin=?,email_verified_at=? WHERE id=?",(encoded,int(invite['admin']),now(),uid))
            store.db.execute('DELETE FROM google_identities WHERE user_id=?',(uid,))
            store.db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
            store.db.execute('DELETE FROM session_devices WHERE user_id=?',(uid,))
            store.db.execute('DELETE FROM mcp_oauth_grants WHERE user_id=?',(uid,))
            if row['approval_status']=='pending':
                _apply_initial_timezone(store, uid, timezone)
        else:
            uid=create(store,email,encoded,True,bool(invite),bool(invite and invite['admin']),bool(invite),timezone=timezone)
        if invite:consume(store,invite)
        from job_radar.platform.email_verification import cancel
        cancel(store,uid)
        return uid,bool(invite)


def google_signin(store,identity,invite_hash=None,timezone=None):
    email,subject=identity['email'],identity['sub']
    with store.transaction():

        linked=store.db.execute('SELECT u.* FROM google_identities g JOIN users u ON u.id=g.user_id WHERE g.subject=?',(subject,)).fetchone()
        invite=invitation(store,token_hash=invite_hash) if invite_hash else None
        if invite and invite['email'].lower()!=email:
            raise ValueError('Use the Google account matching the invited email')
        if invite_hash and not invite:
            raise ValueError('Invitation is invalid or expired')
        if linked:
            uid=linked['id']
            if linked['approval_status']=='disabled' or linked['approval_status']=='approved' and not linked['active']:
                raise ValueError('This account is disabled. Contact an administrator.')
            if invite and (linked['approval_status']=='pending' or invite['admin']) and linked['email'].lower()==email:
                store.db.execute("UPDATE users SET active=1,approval_status='approved',is_admin=?,email_verified_at=? WHERE id=?",(int(invite['admin']),now(),uid))
                consume(store,invite)
            active=bool(store.db.execute('SELECT active FROM users WHERE id=?',(uid,)).fetchone()[0])
        else:
            if not identity['authoritative'] and not invite:
                raise ValueError('Verify your email before registering this Google account')
            auto_approve = bool(invite) or (identity['authoritative'] and not require_admin_approval(store))
            existing=store.db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
            if existing:
                if existing['approval_status']=='disabled' or existing['approval_status']=='approved' and not existing['active']:
                    raise ValueError('This account is disabled. Contact an administrator.')
                # Both sides prove the same mailbox. Add an authentication
                # method to the existing owner, without changing admission,
                # password, roles, sessions or any private workspace data.
                if not invite and identity['authoritative'] and existing['email_verified_at'] and existing['password_enabled']:
                    if store.db.execute('SELECT 1 FROM google_identities WHERE user_id=?',(existing['id'],)).fetchone():
                        raise ValueError('This account has a different Google connection. Sign in with your password and manage Google in Account.')
                    uid=existing['id']
                elif existing['approval_status']=='pending' and not existing['email_verified_at'] and (identity['authoritative'] or invite):
                    # An unverified pending claim is still reclaimed, never
                    # adopted with a potentially preclaimed password intact.
                    uid=existing['id']
                    store.db.execute('DELETE FROM google_identities WHERE user_id=?',(uid,))
                    store.db.execute("UPDATE users SET password_hash=?,password_enabled=0,email_verified_at=?,active=?,approval_status=?,is_admin=? WHERE id=?",(DUMMY_HASH,now(),int(auto_approve),'approved' if auto_approve else 'pending',int(bool(invite and invite['admin'])),uid))
                    _apply_initial_timezone(store, uid, timezone)
                else:
                    raise ValueError('An account already uses this email. Sign in with its password and connect Google in Account, or contact an administrator.')
            else:
                uid=create(store,email,approved=auto_approve,admin=bool(invite and invite['admin']),verified=bool(invite) or identity['authoritative'],timezone=timezone)
            store.db.execute('INSERT INTO google_identities VALUES (?,?,?,?)',(subject,uid,email,now()))
            if invite:consume(store,invite)
            owner=store.db.execute('SELECT active,approval_status,email_verified_at FROM users WHERE id=?',(uid,)).fetchone()
            active=bool(owner['active'] and owner['approval_status']=='approved')
            if not active and owner['approval_status']=='pending' and owner['email_verified_at']:
                from job_radar.platform import admin_notifications
                admin_notifications.enqueue_pending_approval(store, uid)
        if identity['authoritative'] or invite:
            from job_radar.platform.email_verification import cancel
            cancel(store,uid)
        return uid,active
