"""Persistent, revocable browser sessions. Plaintext bearer tokens stay in cookies."""
import secrets
import time
import uuid

from job_radar.platform.security import digest

DAY = 86400
TRUSTED_IDLE = 30 * DAY
TRUSTED_MAXIMUM = 90 * DAY
SHARED_IDLE = 12 * 3600
SHARED_MAXIMUM = DAY
ROTATE_AFTER = DAY
ROTATION_GRACE = 60
RECENT_AUTH = 15 * 60
ACTIVITY_TOUCH_INTERVAL = 300


def browser_label(agent):
    browser=next((name for marker,name in [('Edg/','Edge'),('Firefox/','Firefox'),('Chrome/','Chrome'),('Safari/','Safari')] if marker in agent),'Browser')
    system=next((name for marker,name in [('iPhone','iPhone'),('iPad','iPad'),('Android','Android'),('Windows','Windows'),('Macintosh','macOS'),('Linux','Linux')] if marker in agent),None)
    return browser+(' on '+system if system else '')


def claim_first_signin(store, user_id):
    """Record a user's first-ever sign-in atomically; returns True only once."""
    with store.transaction():
        row = store.db.execute(
            "SELECT first_signin_seen FROM workspace_state WHERE user_id=?",
            (user_id,),
        ).fetchone()
        if row and row["first_signin_seen"]:
            return False
        store.db.execute(
            "INSERT INTO workspace_state (user_id, first_signin_seen) VALUES (?, 1) "
            "ON CONFLICT(user_id) DO UPDATE SET first_signin_seen=1",
            (user_id,),
        )
        return True


def issue(store, user_id, trusted=False, label="Browser", clock=None):
    stamp = time.time() if clock is None else clock
    token, csrf, device = secrets.token_urlsafe(48), secrets.token_urlsafe(32), str(uuid.uuid4())
    idle, maximum = (TRUSTED_IDLE, TRUSTED_MAXIMUM) if trusted else (SHARED_IDLE, SHARED_MAXIMUM)
    label=browser_label(str(label)[:1000])
    with store.transaction():
        store.db.execute("INSERT INTO session_devices VALUES (?,?,?,?,?,?,?,?,?)",
                         (device, user_id, stamp, stamp, stamp, stamp+maximum, idle, int(trusted), label))
        store.db.execute("INSERT INTO sessions (token_hash,user_id,csrf,expires_at,device_id,rotated_at) VALUES (?,?,?,?,?,?)",
                         (digest(token), user_id, csrf, stamp+idle, device, stamp))
    return token


def lookup(store, token, clock=None):
    stamp = time.time() if clock is None else clock
    if not isinstance(token, str) or not 1 <= len(token) <= 128:
        return None
    row = store.db.execute("""SELECT u.id,u.email,u.is_admin,u.password_enabled,
        EXISTS(SELECT 1 FROM google_identities g WHERE g.user_id=u.id) AS google_linked,s.csrf,s.device_id AS session_id,
        d.authenticated_at,d.trusted,d.last_seen_at,d.absolute_expires_at,d.label
        FROM sessions s JOIN users u ON u.id=s.user_id
        LEFT JOIN session_devices d ON d.id=s.device_id AND d.user_id=s.user_id
        WHERE s.token_hash=? AND s.expires_at>? AND u.active=1
        AND (s.device_id IS NULL OR (d.absolute_expires_at>? AND d.last_seen_at+d.idle_seconds>?))""",
        (digest(token), stamp, stamp, stamp)).fetchone()
    return dict(row) if row else None


def renew(store, token, force=False, clock=None):
    """Serialize rotation with revocation; a late response cannot resurrect a session.

    Only a current token rotates. Concurrent requests with the previous token may
    finish during a short grace interval, but never overwrite the new cookie.
    Throttles routine activity writes to once per ACTIVITY_TOUCH_INTERVAL seconds.
    """
    stamp = time.time() if clock is None else clock
    token_hash = digest(token)
    if not force:
        current = lookup(store, token, stamp)
        if not current:
            return None
        row = store.db.execute(
            """SELECT s.successor_hash,s.rotated_at,d.idle_seconds,d.trusted,d.last_seen_at,d.absolute_expires_at
               FROM sessions s JOIN session_devices d ON d.id=s.device_id WHERE s.token_hash=?""",
            (token_hash,),
        ).fetchone()
        if not row or row['successor_hash']:
            return None
        if (stamp - row['rotated_at']) < ROTATE_AFTER and (stamp - row['last_seen_at']) < ACTIVITY_TOUCH_INTERVAL:
            expiry = min(row['absolute_expires_at'], row['last_seen_at'] + row['idle_seconds'])
            return {'token': token, 'max_age': max(1, int(expiry - stamp)) if row['trusted'] else None}
    with store.transaction():

        if not lookup(store, token, stamp):
            return None
        row = store.db.execute("""SELECT s.*,d.idle_seconds,d.trusted,d.absolute_expires_at
            FROM sessions s JOIN session_devices d ON d.id=s.device_id WHERE s.token_hash=?""", (token_hash,)).fetchone()
        if not row or row['successor_hash']:
            return None
        expiry = min(row['absolute_expires_at'], stamp+row['idle_seconds'])
        store.db.execute("UPDATE session_devices SET last_seen_at=? WHERE id=?", (stamp,row['device_id']))
        store.db.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?", (expiry,token_hash))
        replacement = token
        if force or stamp-row['rotated_at'] >= ROTATE_AFTER:
            replacement = secrets.token_urlsafe(48)
            store.db.execute("INSERT INTO sessions (token_hash,user_id,csrf,expires_at,device_id,rotated_at) VALUES (?,?,?,?,?,?)",
                             (digest(replacement),row['user_id'],row['csrf'],expiry,row['device_id'],stamp))
            store.db.execute("UPDATE sessions SET successor_hash=?,expires_at=MIN(expires_at,?) WHERE token_hash=?",
                             (digest(replacement),stamp+ROTATION_GRACE,token_hash))
        return {'token':replacement,'max_age':max(1,int(expiry-stamp)) if row['trusted'] else None}


def revoke(store, user_id, device_id=None, except_device=None):
    with store.transaction():
        if device_id is not None:
            store.db.execute("DELETE FROM session_devices WHERE id=? AND user_id=?", (device_id,user_id))
        elif except_device is not None:
            store.db.execute("DELETE FROM session_devices WHERE user_id=? AND id<>?", (user_id,except_device))
            store.db.execute("DELETE FROM sessions WHERE user_id=? AND device_id IS NULL", (user_id,))
        else:
            store.db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            store.db.execute("DELETE FROM session_devices WHERE user_id=?", (user_id,))


def devices(store, user_id, clock=None):
    stamp = time.time() if clock is None else clock
    return [dict(row) for row in store.db.execute("""SELECT d.* FROM session_devices d
        WHERE d.user_id=? AND d.absolute_expires_at>? AND d.last_seen_at+d.idle_seconds>?
        AND EXISTS(SELECT 1 FROM sessions s WHERE s.device_id=d.id AND s.expires_at>?)
        ORDER BY d.last_seen_at DESC""", (user_id,stamp,stamp,stamp))]
