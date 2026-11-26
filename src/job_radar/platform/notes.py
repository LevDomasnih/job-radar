"""Private company and position notes with owner-scoped version history."""
from job_radar.platform.security import digest
from job_radar.storage.repository import now

MAX_VERSIONS = 50


class NoteError(ValueError):
    def __init__(self, text, status=400):
        super().__init__(text)
        self.status = status


def create_manual_notes(store, owner, application_id, company):
    """Caller creates the application and its private notes in one transaction."""
    company_id = store.db.execute('INSERT INTO manual_company_notes(user_id,name,updated_at) VALUES (?,?,?)',
                                 (owner, company, now())).lastrowid
    store.db.execute('INSERT INTO manual_position_notes(user_id,application_id,company_id,updated_at) VALUES (?,?,?,?)',
                     (owner, application_id, company_id, now()))


def manual_notes(store, owner, application_id):
    row = store.db.execute('''SELECT p.text AS position_text,p.company_id,c.text AS company_text,c.name AS company_name,
        COALESCE(a.creation_key,a.created_at) AS position_key
        FROM manual_position_notes p JOIN manual_company_notes c ON c.user_id=p.user_id AND c.id=p.company_id
        JOIN applications a ON a.user_id=p.user_id AND a.id=p.application_id
        WHERE p.user_id=? AND p.application_id=? AND a.job_id IS NULL''', (owner, application_id)).fetchone()
    return dict(row) if row else None


def manual_companies(store, owner):
    return [dict(r) for r in store.db.execute('''SELECT c.id,c.name,count(p.application_id) AS applications,
        min(a.manual_title) AS position
        FROM manual_company_notes c LEFT JOIN manual_position_notes p ON p.user_id=c.user_id AND p.company_id=c.id
        LEFT JOIN applications a ON a.user_id=p.user_id AND a.id=p.application_id
        WHERE c.user_id=? GROUP BY c.id ORDER BY c.name,c.id''', (owner,))]


def link_manual_company(store, owner, application_id, company_id, company_name):
    """Explicitly select an owner-private note identity; never match company names."""
    if company_id == 'new':
        company_id = store.db.execute('INSERT INTO manual_company_notes(user_id,name,updated_at) VALUES (?,?,?)',
                                     (owner, company_name, now())).lastrowid
    elif not isinstance(company_id,str) or not company_id.isascii() or not company_id.isdigit() or len(company_id)>18 or not store.db.execute(
            'SELECT 1 FROM manual_company_notes WHERE user_id=? AND id=?', (owner,int(company_id))).fetchone():
        raise NoteError('Choose one of your company notes.',404)
    store.db.execute('UPDATE manual_position_notes SET company_id=? WHERE user_id=? AND application_id=?',
                     (company_id,owner,application_id))


def save_manual_note(store, owner, application_id, scope, text, expected_hash, expected_target):
    with store.transaction():
        current = manual_notes(store,owner,application_id)
        if not current or scope not in {'position','company'}:
            raise NoteError('Note not found.',404)
        target = application_id if scope == 'position' else current['company_id']
        old = current[scope+'_text']
        note_target = f'manual_{scope}:{target}' + (':'+current['position_key'] if scope=='position' else '')
        if expected_target != note_target or expected_hash != digest(old):
            raise NoteError('This note changed in another tab. Reload before editing it again.',409)
        raw = str(text)
        limit = 6000 if scope == 'position' else 20000
        if len(raw)>limit:raise NoteError(f'Keep notes within {limit:,} characters.')
        if raw != old:
            record_version(store,owner,'manual_'+scope,target,raw,old)
            if scope == 'position':
                store.db.execute('UPDATE manual_position_notes SET text=?,updated_at=? WHERE user_id=? AND application_id=?',
                                 (raw,now(),owner,application_id))
            else:
                store.db.execute('UPDATE manual_company_notes SET text=?,updated_at=? WHERE user_id=? AND id=?',
                                 (raw,now(),owner,target))
        return {'text':raw,'notes_hash':digest(raw),'versions':versions(store,owner,'manual_'+scope,target)}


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


def application_note_text(store, owner, application_id):
    row = store.db.execute(
        'SELECT text FROM application_notes WHERE user_id=? AND application_id=?',
        (owner, application_id),
    ).fetchone()
    return row['text'] if row else ''


def save_application_scope_note(store, owner, record, text, expected_hash, expected_target):
    """Caller holds the write transaction. Save an application-scoped note with identity + hash checks."""
    application_id = record['id']
    app_key = record.get('creation_key') or record['created_at']
    note_target = f'application:{application_id}:{app_key}'
    old = application_note_text(store, owner, application_id)
    if expected_target != note_target or expected_hash != digest(old):
        raise NoteError('This note changed in another tab. Reload before editing it again.', 409)
    raw = str(text)
    if len(raw) > 10000:
        raise NoteError('Keep application notes within 10,000 characters.')
    if raw != old:
        record_version(store, owner, 'application', application_id, raw, old)
        store.db.execute(
            '''INSERT INTO application_notes(user_id,application_id,text,updated_at) VALUES (?,?,?,?)
               ON CONFLICT(user_id,application_id) DO UPDATE SET text=excluded.text,updated_at=excluded.updated_at''',
            (owner, application_id, raw, now()),
        )
    return {'text': raw, 'notes_hash': digest(raw), 'versions': versions(store, owner, 'application', application_id)}


def application_note_cards(store, owner, record):
    """Read existing notes for a Tracking page, without copying or creating them."""
    app_text = application_note_text(store, owner, record['id'])
    app_key = record.get('creation_key') or record['created_at']
    cards = [dict(
        scope='application',
        text=app_text,
        target=f'application:{record["id"]}:{app_key}',
        notes_hash=digest(app_text),
        versions=versions(store, owner, 'application', record['id']),
        company_name=None,
    )]
    if record['job_id'] is None:
        data = manual_notes(store,owner,record['id'])
        if not data:return cards
        values = [('position',data['position_text'],'manual_position',record['id'],None),
                  ('company',data['company_text'],'manual_company',data['company_id'],data['company_name'])]
    else:
        job = store.db.execute('''SELECT COALESCE(u.notes,'') AS notes,c.id AS company_id,c.source_name
            FROM jobs j LEFT JOIN user_jobs u ON u.job_id=j.id AND u.user_id=?
            LEFT JOIN companies c ON c.source_name=j.company WHERE j.id=?''', (owner,record['job_id'])).fetchone()
        values = [('position',job['notes'],'position',record['job_id'],None)]
        if job['company_id'] is not None:
            company = company_note_text(store,owner,job['company_id'])
            values.append(('company',company['text'],'company',job['company_id'],job['source_name']))
    cards.extend(
        dict(scope=scope,text=text,target=f'{version_scope}:{target}'+(':'+data['position_key'] if version_scope=='manual_position' else ''),notes_hash=digest(text),
             versions=versions(store,owner,version_scope,target),company_name=name)
        for scope,text,version_scope,target,name in values
    )
    return cards


def save_application_note(store, owner, record, scope, text, expected_hash, expected_target):
    """Caller holds the write transaction, including note identity validation."""
    if scope == 'application':
        return save_application_scope_note(store, owner, record, text, expected_hash, expected_target)
    if record['job_id'] is None:
        return save_manual_note(store,owner,record['id'],scope,text,expected_hash,expected_target)
    cards = application_note_cards(store,owner,record)
    card = next((c for c in cards if c['scope']==scope),None)
    if not card:raise NoteError('Note not found.',404)
    if card['target']!=expected_target or expected_hash!=card['notes_hash']:
        raise NoteError('This note changed in another tab. Reload before editing it again.',409)
    target = int(card['target'].split(':')[1])
    if scope == 'position':return save_position_note_text(store,owner,target,text,expected_hash)
    return save_company_note_text(store,owner,target,text,expected_hash)
