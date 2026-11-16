"""Private current CV storage, encrypted frozen text and bounded parser IPC."""
import hashlib
import json
import os
import re
import secrets
import socket
import struct
import time
import unicodedata

from cryptography.fernet import InvalidToken

from .cv_contract import CVError, CVSnapshot, ERRORS, MAX_RESPONSE, MAX_TEXT, MAX_UPLOAD, SOCKET
from job_radar.storage.repository import now


def seal(vault, owner, purpose, data):
    return vault.fernet.encrypt(json.dumps([owner, 'cv-v1', purpose]).encode()+b'\n'+data).decode()


def unseal(vault, owner, purpose, ciphertext):
    try:
        header, data = vault.fernet.decrypt(ciphertext.encode()).split(b'\n', 1)
        if json.loads(header) != [owner, 'cv-v1', purpose]: raise ValueError
        return data
    except (InvalidToken, ValueError, TypeError, AttributeError):
        raise CVError('Your CV could not be unlocked. Upload it again or restore the original encryption key.') from None


def text(settings, vault, owner):
    if settings.cv_context is None: return ''
    context = settings.cv_context
    raw = unseal(vault, owner, 'text', context.text_ciphertext)
    try:
        result = raw.decode('utf-8')
        if len(result) > MAX_TEXT or len(raw) != context.text_bytes or hashlib.sha256(raw).hexdigest() != context.text_hash: raise ValueError
        return result
    except (ValueError, UnicodeError): raise CVError('Your CV could not be unlocked. Upload it again.') from None


def filename(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 160 or any(unicodedata.category(c) in {'Cc','Cf','Cs'} for c in value) or any(c in value for c in '/\\:\x00'):
        raise CVError(ERRORS['format'])
    if not re.search(r'\.(?:pdf|docx)$', value, re.I): raise CVError(ERRORS['format'])
    return value


def parse(kind, data):
    deadline = time.monotonic()+22
    def timeout(connection):
        remaining = deadline-time.monotonic()
        if remaining <= 0: raise TimeoutError
        connection.settimeout(remaining)
    def receive(connection, count):
        result = bytearray()
        while len(result) < count:
            timeout(connection)
            part = connection.recv(min(65536, count-len(result)))
            if not part: raise OSError
            result.extend(part)
        return bytes(result)
    if kind not in {'pdf', 'docx'} or not 0 < len(data) <= MAX_UPLOAD: raise CVError(ERRORS['size'])
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            timeout(connection)
            connection.connect(os.getenv('JOB_RADAR_CV_SOCKET', SOCKET))
            timeout(connection)
            connection.sendall((b'P' if kind == 'pdf' else b'D')+struct.pack('!I', len(data))+data)
            size = struct.unpack('!I', receive(connection, 4))[0]
            if not 0 < size <= MAX_RESPONSE: raise OSError
            value = json.loads(receive(connection, size))
            if type(value) is not dict: raise OSError
            if set(value) == {'error'} and value['error'] in ERRORS: raise CVError(ERRORS[value['error']])
            if set(value) != {'text'} or not isinstance(value['text'], str) or not 10 <= len(value['text']) <= MAX_TEXT: raise OSError
            if any(ord(c) < 32 and c not in '\t\n' for c in value['text']): raise OSError
            value['text'].encode('utf-8')
            return value['text']
    except CVError: raise
    except (OSError, ValueError, TypeError, KeyError, UnicodeError): raise CVError(ERRORS['unavailable']) from None


def metadata(store, owner):
    row = store.db.execute('SELECT filename,size,revision,updated_at FROM user_cvs WHERE user_id=?', (owner,)).fetchone()
    return dict(row) if row else None


def attempt(store, owner):
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        live = store.db.execute("SELECT 1 FROM users WHERE id=? AND active=1 AND approval_status='approved'", (owner,)).fetchone()
        if not live: raise CVError('Account access is inactive.')
        stamp = time.time()
        if store.db.execute('SELECT count(*) FROM cv_upload_attempts WHERE user_id=? AND created_at>?', (owner, stamp-3600)).fetchone()[0] >= 10:
            raise CVError('CV upload limit reached. Try again in an hour.')
        store.db.execute('DELETE FROM cv_upload_attempts WHERE user_id=? AND created_at<?', (owner, stamp-86400))
        store.db.execute('INSERT INTO cv_upload_attempts(user_id,created_at) VALUES (?,?)', (owner, stamp))


def replace(store, vault, owner, expected, name, data, extracted):
    from .models import Settings
    name = filename(name)
    if not 0 < len(data) <= MAX_UPLOAD or not 10 <= len(extracted) <= MAX_TEXT: raise CVError(ERRORS['size'])
    raw = extracted.encode('utf-8')
    frozen = CVSnapshot(text_hash=hashlib.sha256(raw).hexdigest(), text_ciphertext=seal(vault, owner, 'text', raw), text_bytes=len(raw))
    encrypted = seal(vault, owner, 'file', data)
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        if not store.db.execute("SELECT 1 FROM users WHERE id=? AND active=1 AND approval_status='approved'", (owner,)).fetchone(): raise CVError('Account access is inactive.')
        current = metadata(store, owner)
        if expected != (current['revision'] if current else 'none'): raise CVError('Your CV changed in another tab. Reload before replacing it.')
        settings = store.settings(owner)
        settings = Settings.model_validate(settings.model_dump() | {'cv_context': frozen, 'profile_version': 3})
        store.db.execute('''INSERT INTO user_cvs VALUES (?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
            filename=excluded.filename,size=excluded.size,revision=excluded.revision,file_ciphertext=excluded.file_ciphertext,updated_at=excluded.updated_at''',
            (owner, name, len(data), secrets.token_hex(16), encrypted, now()))
        store.db.execute('INSERT INTO user_settings VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET settings_json=excluded.settings_json,updated_at=excluded.updated_at', (owner,settings.model_dump_json(),now()))
        from .profile import ready
        if ready(settings):
            store.db.execute('INSERT INTO workspace_state(user_id,setup_complete) VALUES (?,1) ON CONFLICT(user_id) DO UPDATE SET setup_complete=1',(owner,))


def remove(store, owner, expected):
    from .models import Settings
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        if not store.db.execute("SELECT 1 FROM users WHERE id=? AND active=1 AND approval_status='approved'", (owner,)).fetchone(): raise CVError('Account access is inactive.')
        current = metadata(store, owner)
        if expected != (current['revision'] if current else 'none'): raise CVError('Your CV changed in another tab. Reload before removing it.')
        store.db.execute('DELETE FROM user_cvs WHERE user_id=?', (owner,))
        settings = Settings.model_validate(store.settings(owner).model_dump() | {'cv_context': None})
        store.db.execute('UPDATE user_settings SET settings_json=?,updated_at=? WHERE user_id=?',(settings.model_dump_json(),now(),owner))
        if settings.profile_version == 3:
            store.db.execute('INSERT INTO workspace_state(user_id,setup_complete) VALUES (?,0) ON CONFLICT(user_id) DO UPDATE SET setup_complete=0',(owner,))


def key_required(store):
    # Retained encrypted text snapshots still need the original key after a CV
    # is removed. Never silently create a new master key for those histories.
    return (store.db.execute('SELECT 1 FROM user_cvs LIMIT 1').fetchone() is not None
        or any(store.db.execute(f"SELECT 1 FROM {table} WHERE json_type(settings_json,'$.cv_context')='object' LIMIT 1").fetchone() is not None
            for table in ('user_settings', 'app_runs')))
