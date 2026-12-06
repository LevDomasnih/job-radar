"""Manual, owner-scoped application milestones and cohort-based insights.

Mutations run inside the caller's IMMEDIATE transaction. Nothing here queues
work, calls providers, sends notifications or treats a source vacancy as truth.
"""
import json
import re
import uuid
from urllib.parse import urlsplit, urlunsplit
from datetime import date, datetime
from statistics import median
from zoneinfo import ZoneInfo

from job_radar.platform.locations import display_location, preferred_countries
from job_radar.platform import notes
from job_radar.platform.models import DEFAULT_TIMEZONE, fingerprint, normalize_timezone
from job_radar.storage.repository import now

STAGES = {'applied': 'Applied', 'screening': 'Screening', 'interviewing': 'Interviewing', 'offer': 'Offer'}
OUTCOMES = {'rejected': 'Rejected', 'ghosted': 'Ghosted', 'withdrawn': 'Withdrawn',
            'offer_accepted': 'Offer accepted', 'offer_declined': 'Offer declined'}
EVENTS = {'tracked': 'Marked applied', 'restored': 'Tracking restored', 'untracked': 'Removed from tracker',
          'progress': 'Stage updated', 'close': 'Application closed', 'reopen': 'Application reopened',
          'details': 'Details updated', 'note': 'Note', 'manual': 'Application added manually', 'position': 'Position details updated'}
EVENTS.update(dates='Dates updated', followup='Next action updated', company_notes='Company notes linked')
ORDER = tuple(STAGES)


def next_stage(stage):
    index = ORDER.index(stage) + 1
    return ORDER[index] if index < len(ORDER) else None


def record_key(record):
    """Bind new workspace forms to this record, including after numeric ID reuse."""
    return fingerprint([record['user_id'],record['id'],record['created_at'],record['creation_key'],record['job_id']])


class TrackerError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class SourcePositionExists(TrackerError):
    def __init__(self, job_id):
        super().__init__('This link belongs to a position already in your workspace. Open it to mark it applied.', 409)
        self.job_id = job_id


def position_fields(data):
    title, company = (_text(data.get(key), 300) for key in ('title', 'company'))
    if not title or not company:
        raise TrackerError('Enter the position and company.')
    if any(ord(c) < 32 or ord(c) == 127 for c in title + company):
        raise TrackerError('Use a single line for the position and company.')
    url = _text(data.get('url'), 2048)
    from .telegram import http_url
    if url and (not http_url(url) or '\\' in url):
        raise TrackerError('Use a complete http:// or https:// job link without sign-in credentials, or leave it blank.')
    return title, company, url


def url_key(url):
    """Conservative comparison: retain path/query, ignore fragment/host casing."""
    if not url:
        return ''
    parts = urlsplit(url)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, ''))


def _check_source_url(store, user_id, key, *, allow_existing_tracked=False):
    """Compare only against source positions this owner can already see."""
    if not key:
        return None
    from .discovery import owned_jobs_cte
    from .results import posting_url
    path_part = urlsplit(key).path
    sql = owned_jobs_cte() + 'SELECT j.id,j.original_url,j.source,j.public_slug FROM owned_jobs oj JOIN jobs j ON j.id=oj.job_id'
    params = (user_id,) * 6
    if path_part and path_part != '/':
        sql += " WHERE (j.original_url IS NOT NULL AND trim(j.original_url) != '' AND instr(j.original_url, ?) > 0) OR (j.source='freehire' AND instr(?, j.public_slug) > 0)"
        params += (path_part, path_part)
    for source in store.db.execute(sql, params):
        resolved = posting_url(dict(source))
        if resolved and url_key(resolved) == key:
            existing = get(store, user_id, source['id'])
            if allow_existing_tracked and existing and existing['tracked']:
                return get_by_id(store, user_id, existing['id'])
            raise SourcePositionExists(source['id'])
    return None


def _owner_timezone(store, user_id):
    return store.settings(user_id).timezone


def create_manual(store, user_id, data, *, creation_key=None):
    """One transaction for validation, repeat admission, milestones and history.

    Returns (application, created). A repeat never edits/restores existing work.
    """
    title, company, url = position_fields(data)
    tz = _owner_timezone(store, user_id)
    applied_on = calendar_date('' if data.get('date_unknown') == 'on' else data.get('applied_on'), tz=tz)
    stage = str(data.get('stage', 'applied'))
    if stage not in STAGES:
        raise TrackerError('Choose a valid application stage.')
    note = _text(data.get('note'), 2000)
    creation_key = uuid.uuid4().hex if creation_key is None else creation_key
    if not isinstance(creation_key, str) or not re.fullmatch(r'[a-f0-9]{32}', creation_key):
        raise TrackerError('Reload the form before adding this application.')
    key = url_key(url)
    with store.transaction():
        if not store.db.execute('SELECT 1 FROM users WHERE id=? AND active=1', (user_id,)).fetchone():
            raise TrackerError('Account access is inactive.', 403)
        prior = store.db.execute('SELECT id FROM applications WHERE user_id=? AND creation_key=?', (user_id, creation_key)).fetchone()
        if not prior and key:
            prior = store.db.execute('SELECT id FROM applications WHERE user_id=? AND job_id IS NULL AND url_key=?', (user_id, key)).fetchone()
        if prior:
            return get_by_id(store, user_id, prior['id']), False
        existing_source = _check_source_url(store, user_id, key, allow_existing_tracked=True)
        if existing_source is not None:
            return existing_source, False
        stamp = now()
        application_id = store.db.execute('''INSERT INTO applications
            (user_id,manual_title,manual_company,manual_url,url_key,creation_key,stage,applied_on,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)''', (user_id, title, company, url, key, creation_key, stage, applied_on, stamp, stamp)).lastrowid
        notes.create_manual_notes(store,user_id,application_id,company)
        store.db.execute("INSERT INTO application_milestones VALUES (?,?,'applied',?)", (user_id, application_id, applied_on))
        if stage != 'applied':
            store.db.execute('INSERT INTO application_milestones VALUES (?,?,?,NULL)', (user_id, application_id, stage))
        _event(store, user_id, application_id, 'manual', stage, note=note)
        return get_by_id(store, user_id, application_id), True


def today(tz=DEFAULT_TIMEZONE):
    return datetime.now(ZoneInfo(normalize_timezone(tz))).date().isoformat()


def followups_due(records, day):
    """Only recorded dates on open applications create follow-ups."""
    return sorted((r for r in records if not r['outcome'] and r['follow_up_on'] and r['follow_up_on'] <= day),
                  key=lambda r: (r['follow_up_on'], r['id']))


def calendar_date(value, *, future=False, tz=DEFAULT_TIMEZONE):
    value = str(value or '').strip()
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise TrackerError('Use a valid calendar date.') from None
    if value != parsed.isoformat():
        raise TrackerError('Use a date in YYYY-MM-DD format.')
    if not future and value > today(tz):
        raise TrackerError('Application events cannot be in the future.')
    return value


def _text(value, limit):
    value = str(value or '').strip()
    if len(value) > limit:
        raise TrackerError(f'Use at most {limit} characters.')
    return value


def _event(store, user_id, application_id, action, stage, outcome=None, occurred_on=None, note=''):
    store.db.execute('INSERT INTO application_events(user_id,application_id,action,stage,outcome,occurred_on,note,recorded_at) VALUES (?,?,?,?,?,?,?,?)',
                     (user_id, application_id, action, stage, outcome, occurred_on, note, now()))


def _score_snapshot(store, user_id, job_id):
    # Capture only a current complete assessment and the weights/corrections at
    # application time. Future reweighting never changes this snapshot.
    from job_radar.platform.evaluation import evaluation_key
    from job_radar.platform.models import assessment_complete, score
    from job_radar.platform.workspace import resolve_evaluation
    job = dict(store.db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone())
    settings = store.settings(user_id)
    rows = [dict(row) for row in store.db.execute(
        'SELECT * FROM evaluations WHERE user_id=? AND job_id=? ORDER BY created_at DESC,id DESC', (user_id, job_id))]
    resolved = resolve_evaluation(rows, job['content_hash'], evaluation_key(job, settings), fingerprint(settings.evaluation_config()))
    evaluation = resolved['row']
    if not evaluation or resolved['old_settings'] or resolved['posting_updated']:
        return None, None
    assessment = json.loads(evaluation['result_json'])
    marks = store.db.execute('SELECT overrides_json FROM user_jobs WHERE user_id=? AND job_id=?', (user_id, job_id)).fetchone()
    overrides = json.loads(marks[0] if marks else '{}')
    if not assessment_complete(assessment, settings, overrides):
        return None, None
    return score(assessment, settings, overrides)['match'], evaluation['id']


def sync_state(store, user_id, job_id, state):
    """Keep old status controls/Undo compatible; untracking preserves history."""
    record = store.db.execute('SELECT * FROM applications WHERE user_id=? AND job_id=?', (user_id, job_id)).fetchone()
    tz = _owner_timezone(store, user_id)
    if state == 'applied' and not record:
        stamp, applied = now(), today(tz)
        match, evaluation = _score_snapshot(store, user_id, job_id)
        application_id = store.db.execute('INSERT INTO applications(user_id,job_id,applied_on,match_at_apply,evaluation_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
                         (user_id, job_id, applied, match, evaluation, stamp, stamp)).lastrowid
        store.db.execute("INSERT INTO application_milestones VALUES (?,?,'applied',?)", (user_id, application_id, applied))
        _event(store, user_id, application_id, 'tracked', 'applied', occurred_on=applied)
    elif record and bool(record['tracked']) != (state == 'applied'):
        tracked = int(state == 'applied')
        store.db.execute('UPDATE applications SET tracked=?,revision=revision+1,updated_at=? WHERE user_id=? AND job_id=?', (tracked, now(), user_id, job_id))
        _event(store, user_id, record['id'], 'restored' if tracked else 'untracked', record['stage'], record['outcome'], today(tz))


def delete_record(store, user_id, application_id, revision, target_state=None, expected_key=None):
    """Caller owns the write transaction. Permanently removes an application added by mistake."""
    if type(application_id) is not int or not 0 < application_id < 2**63:
        raise TrackerError('Application not found.', 404)
    record = store.db.execute(
        'SELECT * FROM applications WHERE user_id=? AND id=?',
        (user_id, application_id),
    ).fetchone()
    if not record or not record['tracked']:
        raise TrackerError('Application not found.', 404)
    if str(record['revision']) != str(revision):
        raise TrackerError('This application changed in another tab. Reload before deleting it.', 409)
    if expected_key is not None and expected_key != record_key(record):
        raise TrackerError('This application changed. Reload before deleting it.',409)
    job_id = record['job_id']
    if job_id is not None:
        if target_state not in {'new', 'ignore'}:
            raise TrackerError('Choose whether to return this position to Inbox or move it to Ignored.')
    elif target_state not in {None, ''}:
        raise TrackerError('Manual applications are deleted directly.')
    store.db.execute('DELETE FROM application_events WHERE user_id=? AND application_id=?', (user_id, application_id))
    store.db.execute('DELETE FROM application_milestones WHERE user_id=? AND application_id=?', (user_id, application_id))
    store.db.execute("DELETE FROM note_versions WHERE user_id=? AND scope IN ('manual_position','application') AND target_id=?", (user_id, application_id))
    store.db.execute('DELETE FROM applications WHERE user_id=? AND id=?', (user_id, application_id))
    if job_id is not None:
        store.db.execute(
            '''INSERT INTO user_jobs (user_id,job_id,state,updated_at) VALUES (?,?,?,?)
               ON CONFLICT(user_id,job_id) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at''',
            (user_id, job_id, target_state, now()),
        )
    return {'job_id': job_id, 'target_state': target_state}


def _resolve_position_url(record):
    if '_original_url' not in record:
        return
    original_url = record.pop('_original_url', None)
    source = record.pop('_source', None)
    public_slug = record.pop('_public_slug', None)
    if record.get('job_id') is not None:
        from .results import posting_url
        record['url'] = posting_url({'original_url': original_url, 'source': source, 'public_slug': public_slug})


def _read_record(store, user_id, raw, *, history=False, history_limit=100):
    if not raw:
        return None
    record = dict(raw)
    _resolve_position_url(record)
    if 'location' in record:
        record['location'] = display_location({
            'location': record.get('location'),
            'countries': record.pop('_countries', None),
            'regions': record.pop('_regions', None),
            'work_mode': record.pop('_work_mode', None),
        }, preferred=preferred_countries(store.settings(user_id)))
    application_id = record['id']
    record['milestones'] = {r['stage']: r['occurred_on'] for r in store.db.execute('SELECT stage,occurred_on FROM application_milestones WHERE user_id=? AND application_id=?', (user_id, application_id))}
    if history:
        sql = 'SELECT * FROM application_events WHERE user_id=? AND application_id=? ORDER BY id DESC'
        params = (user_id, application_id)
        if history_limit is not None:
            sql += ' LIMIT ?'
            params += (history_limit,)
        # Keep the historical source-job field in owner downloads even though
        # child rows now use an independent application identity.
        record['events'] = [dict(r) | {'job_id': record['job_id']} for r in store.db.execute(sql, params)]
        record['event_count'] = store.db.execute('SELECT count(*) FROM application_events WHERE user_id=? AND application_id=?', (user_id, application_id)).fetchone()[0]
    return record


def get(store, user_id, job_id, *, history=False, history_limit=100):
    """Existing source-job interfaces keep their owner/job identity."""
    raw = store.db.execute('SELECT * FROM applications WHERE user_id=? AND job_id=?', (user_id, job_id)).fetchone()
    return _read_record(store, user_id, raw, history=history, history_limit=history_limit)


POSITION_COLUMNS = "a.*,COALESCE(j.title,a.manual_title) AS title,COALESCE(j.company,a.manual_company) AS company,j.location,j.countries AS _countries,j.regions AS _regions,j.work_mode AS _work_mode,j.source AS _source,j.public_slug AS _public_slug,j.original_url AS _original_url,COALESCE(j.original_url,a.manual_url) AS url"


def get_by_id(store, user_id, application_id, *, history=False, history_limit=100):
    if type(application_id) is not int or not 0 < application_id < 2**63:
        return None
    raw = store.db.execute('SELECT '+POSITION_COLUMNS+' FROM applications a LEFT JOIN jobs j ON j.id=a.job_id WHERE a.user_id=? AND a.id=?', (user_id, application_id)).fetchone()
    return _read_record(store, user_id, raw, history=history, history_limit=history_limit)


def summaries(store, user_id):
    return {r['job_id']: dict(r) for r in store.db.execute('SELECT * FROM applications WHERE user_id=? AND job_id IS NOT NULL', (user_id,))}


def records(store, user_id, *, include_untracked=False, tz=None):
    day = today(_owner_timezone(store, user_id) if tz is None else tz)
    milestones = {}
    for row in store.db.execute('SELECT * FROM application_milestones WHERE user_id=?', (user_id,)):
        milestones.setdefault(row['application_id'], {})[row['stage']] = row['occurred_on']
    result = []
    pref_countries = preferred_countries(store.settings(user_id))
    for raw in store.db.execute('SELECT '+POSITION_COLUMNS+' FROM applications a LEFT JOIN jobs j ON j.id=a.job_id WHERE a.user_id=?'+('' if include_untracked else ' AND a.tracked=1')+' ORDER BY a.updated_at DESC,a.id DESC', (user_id,)):
        record = dict(raw)
        _resolve_position_url(record)
        record['location'] = display_location({
            'location': record.get('location'),
            'countries': record.pop('_countries', None),
            'regions': record.pop('_regions', None),
            'work_mode': record.pop('_work_mode', None),
        }, preferred=pref_countries)
        record['milestones'] = milestones.get(record['id'], {})
        record['overdue'] = bool(not record['outcome'] and record['follow_up_on'] and record['follow_up_on'] < day)
        result.append(record)
    return result


def _chronology(milestones, closed_on=None):
    dates = [milestones.get(stage) for stage in ORDER if milestones.get(stage)]
    if dates != sorted(dates) or closed_on and dates and closed_on < dates[-1]:
        raise TrackerError('Dates must follow the application stages; closing cannot precede a recorded milestone.')


def update(store, user_id, job_id, revision, action, data):
    record = get(store, user_id, job_id)
    if not record:
        raise TrackerError('Application not found.', 404)
    return update_by_id(store, user_id, record['id'], revision, action, data)


def _set_stage(store, user_id, application_id, stage, occurred_on, milestones):
    # Moving backwards is a correction, not a new application attempt. Keep
    # timeline history but remove later milestones from the corrected funnel.
    for later in ORDER[ORDER.index(stage)+1:]:
        milestones.pop(later, None)
        store.db.execute('DELETE FROM application_milestones WHERE user_id=? AND application_id=? AND stage=?', (user_id, application_id, later))
    milestones[stage] = occurred_on
    store.db.execute('INSERT INTO application_milestones VALUES (?,?,?,?) ON CONFLICT(user_id,application_id,stage) DO UPDATE SET occurred_on=excluded.occurred_on', (user_id, application_id, stage, occurred_on))


def update_by_id(store, user_id, application_id, revision, action, data):
    record = get_by_id(store, user_id, application_id)
    if not record or not record['tracked']:
        raise TrackerError('Application not found.', 404)
    if str(revision) != str(record['revision']):
        raise TrackerError('This application changed in another tab. Reload it before saving again.', 409)
    if 'application_key' in data and data['application_key'] != record_key(record):
        raise TrackerError('This application changed. Reload it before saving again.',409)
    tz = _owner_timezone(store, user_id)
    milestones = record['milestones'].copy()
    stage, outcome, closed_on = record['stage'], record['outcome'], record['closed_on']
    occurred_on, note = today(tz), ''
    if action in {'advance', 'progress'}:
        if outcome:
            raise TrackerError('Reopen the application before updating its stage.', 409)
        if action == 'advance':
            stage = next_stage(stage)
            if stage is None:
                raise TrackerError('Offer is the final stage. Close the application when its outcome is known.', 409)
            if data.get('stage') != stage:
                raise TrackerError('The next stage changed. Reload the application before proceeding.', 409)
            occurred_on = today(tz)
            action = 'progress'
        else:
            stage = str(data.get('stage', ''))
            if stage not in STAGES:
                raise TrackerError('Choose a valid application stage.')
            occurred_on = calendar_date(data.get('stage_on'), tz=tz)
        _set_stage(store, user_id, application_id, stage, occurred_on, milestones)
        if stage == 'applied':
            record['applied_on'] = occurred_on
        note = _text(data.get('note'), 2000)
    elif action == 'close':
        stage, outcome = str(data.get('stage', '')), str(data.get('outcome', ''))
        if stage not in STAGES:
            raise TrackerError('Choose a valid application stage.')
        if outcome not in OUTCOMES:
            raise TrackerError('Choose a reason for closing the application.')
        if outcome in {'offer_accepted', 'offer_declined'} and stage != 'offer':
            raise TrackerError('Choose Offer as the stage for an accepted or declined offer.')
        # Simple closure uses the current local day, or preserves a recorded
        # closure on edit. Explicit dates remain available to existing clients.
        closed_on = occurred_on = (calendar_date(data['closed_on'], tz=tz) if 'closed_on' in data
                                   else record['closed_on'] if record['outcome'] else today(tz))
        note = record['closure_reason'] = _text(data.get('reason'), 500)
        if stage != record['stage']:
            # The close date is not the date of an unrecorded interview.
            _set_stage(store, user_id, application_id, stage, milestones.get(stage), milestones)
    elif action == 'reopen':
        if not outcome:
            raise TrackerError('This application is already active.', 409)
        outcome, closed_on, record['closure_reason'] = None, None, ''
    elif action in {'details','dates'}:
        record['applied_on'] = calendar_date(data.get('applied_on'), tz=tz)
        milestones['applied'] = record['applied_on']
        for key in ORDER[1:]:
            if key in milestones:
                milestones[key] = calendar_date(data.get('date_' + key), tz=tz)
        if action == 'details':
            record['next_action'] = _text(data.get('next_action'), 500)
            record['follow_up_on'] = calendar_date(data.get('follow_up_on'), future=True, tz=tz)
        if outcome:
            closed_on = calendar_date(data.get('closed_on'), tz=tz)
        for key, value in milestones.items():
            store.db.execute('UPDATE application_milestones SET occurred_on=? WHERE user_id=? AND application_id=? AND stage=?', (value, user_id, application_id, key))
    elif action == 'followup':
        if outcome:raise TrackerError('Reopen the application before changing its next action.',409)
        record['next_action'] = _text(data.get('next_action'),500)
        record['follow_up_on'] = calendar_date(data.get('follow_up_on'),future=True,tz=tz)
    elif action == 'company_notes':
        if record['job_id'] is not None:raise TrackerError('Source positions already share their company notes.')
        try:
            notes.link_manual_company(store,user_id,application_id,data.get('company_id'),record['company'])
        except notes.NoteError as exc:
            raise TrackerError(str(exc),exc.status) from None
    elif action == 'note':
        note = _text(data.get('note'), 2000)
        if not note:
            raise TrackerError('Enter a note.')
        occurred_on = calendar_date(data.get('occurred_on'), tz=tz)
    elif action == 'position':
        if record['job_id'] is not None:
            raise TrackerError('Source position details cannot be edited here.')
        title, company, url = position_fields(data)
        key = url_key(url)
        if key and store.db.execute('SELECT 1 FROM applications WHERE user_id=? AND id!=? AND job_id IS NULL AND url_key=?', (user_id, application_id, key)).fetchone():
            raise TrackerError('You already have a manual application with this link.', 409)
        _check_source_url(store, user_id, key)
        store.db.execute('UPDATE applications SET manual_title=?,manual_company=?,manual_url=?,url_key=? WHERE user_id=? AND id=?',
                         (title, company, url, key, user_id, application_id))
    elif action in {'edit_event', 'delete_event'}:
        raw_id = str(data.get('event_id', '')).strip()
        if not raw_id.isascii() or not raw_id.isdigit() or len(raw_id) > 18 or not 0 < int(raw_id) < 2**63:
            raise TrackerError('History entry not found.', 404)
        event_id = int(raw_id)
        existing = store.db.execute(
            'SELECT id FROM application_events WHERE user_id=? AND application_id=? AND id=?',
            (user_id, application_id, event_id),
        ).fetchone()
        if not existing:
            raise TrackerError('History entry not found.', 404)
        if action == 'edit_event':
            event_date = calendar_date(data.get('occurred_on'), tz=tz)
            event_note = _text(data.get('note'), 2000)
            store.db.execute(
                'UPDATE application_events SET occurred_on=?,note=? WHERE user_id=? AND application_id=? AND id=?',
                (event_date, event_note, user_id, application_id, event_id),
            )
        else:
            store.db.execute(
                'DELETE FROM application_events WHERE user_id=? AND application_id=? AND id=?',
                (user_id, application_id, event_id),
            )
        store.db.execute(
            'UPDATE applications SET revision=revision+1,updated_at=? WHERE user_id=? AND id=?',
            (now(), user_id, application_id),
        )
        return
    else:
        raise TrackerError('Choose a valid application action.')
    _chronology(milestones, closed_on)
    store.db.execute('UPDATE applications SET stage=?,applied_on=?,outcome=?,closed_on=?,closure_reason=?,next_action=?,follow_up_on=?,revision=revision+1,updated_at=? WHERE user_id=? AND id=?',
                     (stage, record['applied_on'], outcome, closed_on, record['closure_reason'], record['next_action'], record['follow_up_on'], now(), user_id, application_id))
    _event(store, user_id, application_id, action, stage, outcome, occurred_on, note)


def cohort(items, after=None, before=None):
    if after and before and after > before:
        raise TrackerError('The application date range is reversed.')
    return [r for r in items if not (after or before) or r['applied_on'] and (not after or r['applied_on'] >= after) and (not before or r['applied_on'] <= before)]


def insights(items):
    total = len(items)
    funnel, closed = [], []
    for index, (stage, label) in enumerate(STAGES.items()):
        reached = sum(ORDER.index(r['stage']) >= index for r in items)
        previous = funnel[-1]['count'] if funnel else total
        funnel.append({'stage': stage, 'label': label, 'count': reached,
                       'percent': round(100*reached/total, 1) if total else None,
                       'conversion': round(100*reached/previous, 1) if previous else None})
        counts = {outcome: sum(r['stage'] == stage and r['outcome'] == outcome for r in items) for outcome in OUTCOMES}
        closed.append({'stage': stage, 'label': label, 'counts': counts, 'total': sum(counts.values())})
    delays = [(date.fromisoformat(r['milestones']['interviewing'])-date.fromisoformat(r['applied_on'])).days
              for r in items if r['applied_on'] and r['milestones'].get('interviewing')]
    return {'total': total, 'active': sum(not r['outcome'] for r in items), 'funnel': funnel, 'closed': closed,
            'closed_total': sum(r['total'] for r in closed),
            'max_closed': max((r['total'] for r in closed), default=0),
            'responded': funnel[1]['count'], 'response_rate': funnel[1]['percent'],
            'outcomes': {key: sum(r['outcome'] == key for r in items) for key in OUTCOMES},
            'median_interview_days': median(delays) if delays else None, 'interview_date_count': len(delays)}
