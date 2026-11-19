"""Manual, owner-scoped application milestones and cohort-based insights.

Mutations run inside the caller's IMMEDIATE transaction. Nothing here queues
work, calls providers, sends notifications or treats a source vacancy as truth.
"""
import json
from datetime import date, datetime
from statistics import median
from zoneinfo import ZoneInfo

from job_radar.storage.repository import now

STAGES = {'applied': 'Applied', 'screening': 'Screening', 'interviewing': 'Interviewing', 'offer': 'Offer'}
OUTCOMES = {'rejected': 'Rejected', 'ghosted': 'Ghosted', 'withdrawn': 'Withdrawn',
            'offer_accepted': 'Offer accepted', 'offer_declined': 'Offer declined'}
EVENTS = {'tracked': 'Marked applied', 'restored': 'Tracking restored', 'untracked': 'Removed from tracker',
          'progress': 'Stage updated', 'close': 'Application closed', 'reopen': 'Application reopened',
          'details': 'Details updated', 'note': 'Note'}
ORDER = tuple(STAGES)


class TrackerError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def today():
    return datetime.now(ZoneInfo('Europe/Berlin')).date().isoformat()


def followups_due(records, day):
    """Only recorded dates on open applications create follow-ups."""
    return sorted((r for r in records if not r['outcome'] and r['follow_up_on'] and r['follow_up_on'] <= day),
                  key=lambda r: (r['follow_up_on'], r['job_id']))


def calendar_date(value, *, future=False):
    value = str(value or '').strip()
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise TrackerError('Use a valid calendar date.') from None
    if value != parsed.isoformat():
        raise TrackerError('Use a date in YYYY-MM-DD format.')
    if not future and value > today():
        raise TrackerError('Application events cannot be in the future.')
    return value


def _text(value, limit):
    value = str(value or '').strip()
    if len(value) > limit:
        raise TrackerError(f'Use at most {limit} characters.')
    return value


def _event(store, user_id, job_id, action, stage, outcome=None, occurred_on=None, note=''):
    store.db.execute('INSERT INTO application_events(user_id,job_id,action,stage,outcome,occurred_on,note,recorded_at) VALUES (?,?,?,?,?,?,?,?)',
                     (user_id, job_id, action, stage, outcome, occurred_on, note, now()))


def _score_snapshot(store, user_id, job_id):
    # Capture only a current complete assessment and the weights/corrections at
    # application time. Future reweighting never changes this snapshot.
    from job_radar.platform.evaluation import evaluation_key
    from job_radar.platform.models import assessment_complete, score
    job = dict(store.db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone())
    settings = store.settings(user_id)
    evaluation = store.db.execute('SELECT * FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?',
                                 (user_id, job_id, evaluation_key(job, settings))).fetchone()
    if not evaluation:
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
    if state == 'applied' and not record:
        stamp, applied = now(), today()
        match, evaluation = _score_snapshot(store, user_id, job_id)
        store.db.execute('INSERT INTO applications(user_id,job_id,applied_on,match_at_apply,evaluation_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
                         (user_id, job_id, applied, match, evaluation, stamp, stamp))
        store.db.execute("INSERT INTO application_milestones VALUES (?,?,'applied',?)", (user_id, job_id, applied))
        _event(store, user_id, job_id, 'tracked', 'applied', occurred_on=applied)
    elif record and bool(record['tracked']) != (state == 'applied'):
        tracked = int(state == 'applied')
        store.db.execute('UPDATE applications SET tracked=?,revision=revision+1,updated_at=? WHERE user_id=? AND job_id=?', (tracked, now(), user_id, job_id))
        _event(store, user_id, job_id, 'restored' if tracked else 'untracked', record['stage'], record['outcome'], today())


def get(store, user_id, job_id, *, history=False, history_limit=100):
    raw = store.db.execute('SELECT * FROM applications WHERE user_id=? AND job_id=?', (user_id, job_id)).fetchone()
    if not raw:
        return None
    record = dict(raw)
    record['milestones'] = {r['stage']: r['occurred_on'] for r in store.db.execute('SELECT stage,occurred_on FROM application_milestones WHERE user_id=? AND job_id=?', (user_id, job_id))}
    if history:
        sql = 'SELECT * FROM application_events WHERE user_id=? AND job_id=? ORDER BY id DESC'
        params = (user_id, job_id)
        if history_limit is not None:
            sql += ' LIMIT ?'
            params += (history_limit,)
        record['events'] = [dict(r) for r in store.db.execute(sql, params)]
        record['event_count'] = store.db.execute('SELECT count(*) FROM application_events WHERE user_id=? AND job_id=?', (user_id, job_id)).fetchone()[0]
    return record


def summaries(store, user_id):
    return {r['job_id']: dict(r) for r in store.db.execute('SELECT * FROM applications WHERE user_id=?', (user_id,))}


def records(store, user_id):
    milestones = {}
    for row in store.db.execute('SELECT * FROM application_milestones WHERE user_id=?', (user_id,)):
        milestones.setdefault(row['job_id'], {})[row['stage']] = row['occurred_on']
    result = []
    for raw in store.db.execute('SELECT a.*,j.title,j.company,j.location FROM applications a JOIN jobs j ON j.id=a.job_id WHERE a.user_id=? AND a.tracked=1 ORDER BY a.updated_at DESC,a.job_id DESC', (user_id,)):
        record = dict(raw)
        record['milestones'] = milestones.get(record['job_id'], {})
        record['overdue'] = bool(not record['outcome'] and record['follow_up_on'] and record['follow_up_on'] < today())
        result.append(record)
    return result


def _chronology(milestones, closed_on=None):
    dates = [milestones.get(stage) for stage in ORDER if milestones.get(stage)]
    if dates != sorted(dates) or closed_on and dates and closed_on < dates[-1]:
        raise TrackerError('Dates must follow the application stages; closing cannot precede a recorded milestone.')


def _set_stage(store, user_id, job_id, stage, occurred_on, milestones):
    # Moving backwards is a correction, not a new application attempt. Keep
    # timeline history but remove later milestones from the corrected funnel.
    for later in ORDER[ORDER.index(stage)+1:]:
        milestones.pop(later, None)
        store.db.execute('DELETE FROM application_milestones WHERE user_id=? AND job_id=? AND stage=?', (user_id, job_id, later))
    milestones[stage] = occurred_on
    store.db.execute('INSERT INTO application_milestones VALUES (?,?,?,?) ON CONFLICT(user_id,job_id,stage) DO UPDATE SET occurred_on=excluded.occurred_on', (user_id, job_id, stage, occurred_on))


def update(store, user_id, job_id, revision, action, data):
    record = get(store, user_id, job_id)
    if not record or not record['tracked']:
        raise TrackerError('Application not found.', 404)
    if str(revision) != str(record['revision']):
        raise TrackerError('This application changed in another tab. Reload it before saving again.', 409)
    milestones = record['milestones'].copy()
    stage, outcome, closed_on = record['stage'], record['outcome'], record['closed_on']
    occurred_on, note = today(), ''
    if action == 'progress':
        if outcome:
            raise TrackerError('Reopen the application before updating its stage.', 409)
        stage = str(data.get('stage', ''))
        if stage not in STAGES:
            raise TrackerError('Choose a valid application stage.')
        occurred_on = calendar_date(data.get('stage_on'))
        _set_stage(store, user_id, job_id, stage, occurred_on, milestones)
        if stage == 'applied':
            record['applied_on'] = occurred_on
        note = _text(data.get('note'), 2000)
    elif action == 'close':
        stage, outcome = str(data.get('stage', '')), str(data.get('outcome', ''))
        if stage not in STAGES or outcome not in OUTCOMES:
            raise TrackerError('Choose a valid stage and closing outcome.')
        if outcome in {'offer_accepted', 'offer_declined'} and stage != 'offer':
            raise TrackerError('Choose Offer as the stage for an accepted or declined offer.')
        closed_on = occurred_on = calendar_date(data.get('closed_on'))
        note = record['closure_reason'] = _text(data.get('reason'), 500)
        if stage != record['stage']:
            # The close date is not the date of an unrecorded interview.
            _set_stage(store, user_id, job_id, stage, milestones.get(stage), milestones)
    elif action == 'reopen':
        if not outcome:
            raise TrackerError('This application is already active.', 409)
        outcome, closed_on, record['closure_reason'] = None, None, ''
    elif action == 'details':
        record['applied_on'] = calendar_date(data.get('applied_on'))
        milestones['applied'] = record['applied_on']
        for key in ORDER[1:]:
            if key in milestones:
                milestones[key] = calendar_date(data.get('date_' + key))
        record['next_action'] = _text(data.get('next_action'), 500)
        record['follow_up_on'] = calendar_date(data.get('follow_up_on'), future=True)
        if outcome:
            closed_on = calendar_date(data.get('closed_on'))
        for key, value in milestones.items():
            store.db.execute('UPDATE application_milestones SET occurred_on=? WHERE user_id=? AND job_id=? AND stage=?', (value, user_id, job_id, key))
    elif action == 'note':
        note = _text(data.get('note'), 2000)
        if not note:
            raise TrackerError('Enter a note.')
        occurred_on = calendar_date(data.get('occurred_on'))
    else:
        raise TrackerError('Choose a valid application action.')
    _chronology(milestones, closed_on)
    store.db.execute('UPDATE applications SET stage=?,applied_on=?,outcome=?,closed_on=?,closure_reason=?,next_action=?,follow_up_on=?,revision=revision+1,updated_at=? WHERE user_id=? AND job_id=?',
                     (stage, record['applied_on'], outcome, closed_on, record['closure_reason'], record['next_action'], record['follow_up_on'], now(), user_id, job_id))
    _event(store, user_id, job_id, action, stage, outcome, occurred_on, note)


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
            'max_closed': max((r['total'] for r in closed), default=0),
            'outcomes': {key: sum(r['outcome'] == key for r in items) for key in OUTCOMES},
            'median_interview_days': median(delays) if delays else None, 'interview_date_count': len(delays)}
