"""Private company and position notes with owner-scoped version history."""
from job_radar.platform.security import digest
from job_radar.storage.repository import now

MAX_VERSIONS = 50


class NoteError(ValueError):
    def __init__(self, text, status=400):
        super().__init__(text)
        self.status = status


def company_notes(store, owner, company_id=None):
    return [dict(r) for r in store.db.execute('''SELECT n.*,c.source_name FROM company_notes n
        JOIN companies c ON c.id=n.company_id WHERE n.user_id=? AND (? IS NULL OR n.company_id=?)
        ORDER BY n.updated_at DESC,n.id DESC''', (owner, company_id, company_id))]


def versions(store, owner, scope, target_id, limit=25):
    return [dict(r) for r in store.db.execute('''SELECT id,text,created_at FROM note_versions
        WHERE user_id=? AND scope=? AND target_id=? ORDER BY id DESC LIMIT ?''', (owner, scope, target_id, limit))]


def record_version(store, owner, scope, target_id, new_text, previous_text=''):
    """Caller owns the write transaction. Record a snapshot only when text actually changed."""
    cleaned_new = str(new_text or '').strip()
    cleaned_prev = str(previous_text or '').strip()
    if cleaned_new == cleaned_prev:
        return
    stamp = now()
    if cleaned_prev:
        existing = store.db.execute(
            'SELECT 1 FROM note_versions WHERE user_id=? AND scope=? AND target_id=? LIMIT 1',
            (owner, scope, target_id),
        ).fetchone()
        if not existing:
            store.db.execute(
                'INSERT INTO note_versions(user_id,scope,target_id,text,created_at) VALUES (?,?,?,?,?)',
                (owner, scope, target_id, cleaned_prev, stamp),
            )
    if cleaned_new:
        store.db.execute(
            'INSERT INTO note_versions(user_id,scope,target_id,text,created_at) VALUES (?,?,?,?,?)',
            (owner, scope, target_id, cleaned_new, stamp),
        )
    store.db.execute(
        '''DELETE FROM note_versions WHERE user_id=? AND scope=? AND target_id=? AND id NOT IN (
            SELECT id FROM note_versions WHERE user_id=? AND scope=? AND target_id=? ORDER BY id DESC LIMIT ?
        )''',
        (owner, scope, target_id, owner, scope, target_id, MAX_VERSIONS),
    )


def company_note_text(store, owner, company_id):
    rows = [dict(r) for r in store.db.execute(
        'SELECT id,text,revision,updated_at FROM company_notes WHERE user_id=? AND company_id=? ORDER BY updated_at DESC,id DESC',
        (owner, company_id),
    )]
    if not rows:
        return {'text': '', 'note_id': None, 'revision': 0, 'updated_at': None}
    joined = rows[0]['text'] if len(rows) == 1 else '\n\n'.join(r['text'] for r in rows if r['text'].strip())
    return {'text': joined, 'note_id': rows[0]['id'], 'revision': rows[0]['revision'], 'updated_at': rows[0]['updated_at']}


def save_company_note_text(store, owner, company_id, text, expected_hash=None):
    raw = str(text)
    if len(raw) > 20000:
        raise NoteError('Keep company notes within 20,000 characters.')
    cleaned = raw.strip()
    with store.transaction():
        current = company_note_text(store, owner, company_id)
        if expected_hash is not None and expected_hash != digest(current['text']):
            raise NoteError('This note changed in another tab. Reload before editing it again.', 409)
        if cleaned == current['text'].strip():
            return {'text': current['text'], 'notes_hash': digest(current['text']), 'versions': versions(store, owner, 'company', company_id)}
        record_version(store, owner, 'company', company_id, cleaned, current['text'])
        if cleaned:
            if current['note_id'] is not None:
                store.db.execute(
                    'UPDATE company_notes SET text=?,revision=revision+1,updated_at=? WHERE id=? AND user_id=?',
                    (cleaned, now(), current['note_id'], owner),
                )
                store.db.execute(
                    'DELETE FROM company_notes WHERE user_id=? AND company_id=? AND id!=?',
                    (owner, company_id, current['note_id']),
                )
            else:
                store.db.execute(
                    'INSERT INTO company_notes(user_id,company_id,text,created_at,updated_at) VALUES (?,?,?,?,?)',
                    (owner, company_id, cleaned, now(), now()),
                )
        else:
            store.db.execute('DELETE FROM company_notes WHERE user_id=? AND company_id=?', (owner, company_id))
        return {'text': cleaned, 'notes_hash': digest(cleaned), 'versions': versions(store, owner, 'company', company_id)}


def save_position_note_text(store, owner, job_id, text, expected_hash=None):
    raw = str(text)
    if len(raw) > 6000:
        raise NoteError('Keep position notes within 6,000 characters.')
    with store.transaction():
        previous = store.db.execute('SELECT notes FROM user_jobs WHERE user_id=? AND job_id=?', (owner, job_id)).fetchone()
        old_text = previous['notes'] if previous else ''
        if expected_hash is not None and expected_hash != digest(old_text):
            raise NoteError('These position notes changed in another tab. Reload before editing them again.', 409)
        if raw == old_text:
            return {'text': old_text, 'notes_hash': digest(old_text), 'versions': versions(store, owner, 'position', job_id)}
        record_version(store, owner, 'position', job_id, raw, old_text)
        store.db.execute(
            '''INSERT INTO user_jobs (user_id,job_id,state,notes,updated_at) VALUES (?,?,'new',?,?)
               ON CONFLICT(user_id,job_id) DO UPDATE SET notes=excluded.notes,updated_at=excluded.updated_at''',
            (owner, job_id, raw, now()),
        )
        return {'text': raw, 'notes_hash': digest(raw), 'versions': versions(store, owner, 'position', job_id)}


def save(store, owner, company_id, text, note_id=None, revision=None, *, delete=False):
    text = str(text).strip()
    if delete and note_id is None:
        raise NoteError('Choose a note to delete.')
    if not delete and not 1 <= len(text) <= 20000:
        raise NoteError('Write a note of 1–20,000 characters.')
    with store.transaction():
        if note_id is None:
            record_version(store, owner, 'company', company_id, text, '')
            return store.db.execute(
                'INSERT INTO company_notes(user_id,company_id,text,created_at,updated_at) VALUES (?,?,?,?,?)',
                (owner, company_id, text, now(), now()),
            ).lastrowid
        row = store.db.execute(
            'SELECT revision,text FROM company_notes WHERE id=? AND user_id=? AND company_id=?',
            (note_id, owner, company_id),
        ).fetchone()
        if not row:
            raise NoteError('Note not found.', 404)
        if str(row['revision']) != str(revision):
            raise NoteError('This note changed in another tab. Reload before editing it again.', 409)
        if delete:
            record_version(store, owner, 'company', company_id, '', row['text'])
            store.db.execute('DELETE FROM company_notes WHERE id=? AND user_id=?', (note_id, owner))
        else:
            record_version(store, owner, 'company', company_id, text, row['text'])
            store.db.execute(
                'UPDATE company_notes SET text=?,revision=revision+1,updated_at=? WHERE id=? AND user_id=?',
                (text, now(), note_id, owner),
            )
        return note_id
