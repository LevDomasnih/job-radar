"""Private company note lists; position notes stay in the existing user_jobs row."""
from job_radar.storage.repository import now


class NoteError(ValueError):
    def __init__(self, text, status=400):
        super().__init__(text)
        self.status=status


def company_notes(store, owner, company_id=None):
    return [dict(r) for r in store.db.execute('''SELECT n.*,c.source_name FROM company_notes n
        JOIN companies c ON c.id=n.company_id WHERE n.user_id=? AND (? IS NULL OR n.company_id=?)
        ORDER BY n.updated_at DESC,n.id DESC''',(owner,company_id,company_id))]


def save(store, owner, company_id, text, note_id=None, revision=None, *, delete=False):
    text=str(text).strip()
    if delete and note_id is None:
        raise NoteError('Choose a note to delete.')
    if not delete and not 1<=len(text)<=20000:
        raise NoteError('Write a note of 1–20,000 characters.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        if note_id is None:
            return store.db.execute('''INSERT INTO company_notes(user_id,company_id,text,created_at,updated_at)
                VALUES (?,?,?,?,?)''',(owner,company_id,text,now(),now())).lastrowid
        row=store.db.execute('SELECT revision FROM company_notes WHERE id=? AND user_id=? AND company_id=?',
                             (note_id,owner,company_id)).fetchone()
        if not row:
            raise NoteError('Note not found.',404)
        if str(row['revision'])!=str(revision):
            raise NoteError('This note changed in another tab. Reload before editing it again.',409)
        if delete:
            store.db.execute('DELETE FROM company_notes WHERE id=? AND user_id=?',(note_id,owner))
        else:
            store.db.execute('UPDATE company_notes SET text=?,revision=revision+1,updated_at=? WHERE id=? AND user_id=?',
                             (text,now(),note_id,owner))
        return note_id
