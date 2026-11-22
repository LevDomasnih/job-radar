"""Durable interval schedules, serviced by the existing exclusive worker."""
import time
import uuid

from pydantic import ValidationError

from job_radar.storage.repository import now

REASONS = {
    'account': 'Account access is inactive.',
    'setup': 'Finish your profile to resume scheduled runs.',
    'search': 'Choose a search in Search setup to resume scheduled runs.',
    'credential': 'Check your OpenRouter key to start automatic runs.',
    'settings': 'Check your AI settings to resume scheduled runs.',
    'budget': 'Set an available AI budget to start automatic runs.',
    'notifications': 'Finish setting up your enabled notifications.',
    'telegram-commands': 'Finish linking your private Telegram controller.',
    'choice': 'Choose manual or automatic execution.',
    'active_run': 'Waiting for your current run to finish.',
}


def get(store, user_id):
    row = store.db.execute('SELECT * FROM pipeline_schedules WHERE user_id=?', (user_id,)).fetchone()
    value = dict(row) if row else {
        'enabled': False, 'interval_days': 1, 'interval_value': 1, 'interval_unit': 'days',
        'mode_selected': False, 'first_run_pending': False, 'next_run_at': None,
        'last_run_id': None, 'blocked_reason': None, 'admin_paused': False,
    }
    value['interval_label'] = interval_label(value)
    return value


def interval_seconds(value, unit):
    maximum = 365 if unit == 'days' else 8760 if unit == 'hours' else 0
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise ValueError('Choose 1–365 days or 1–8760 hours.')
    return value * (86400 if unit == 'days' else 3600)


def interval_label(schedule):
    value, unit = schedule['interval_value'], schedule['interval_unit']
    return f'Every {value} {unit[:-1] if value == 1 else unit}'


def accelerates(previous, enabled, value, unit):
    return enabled and (not previous['enabled'] or
        interval_seconds(value, unit) < interval_seconds(previous['interval_value'], previous['interval_unit']))


def save(store, user_id, enabled, days, clock=None, *, unit='days', start_when_ready=False):
    """Explicit owner choice. Equivalent intervals preserve cadence; legacy callers wait."""
    stamp = time.time() if clock is None else clock
    seconds = interval_seconds(days, unit)
    with store.transaction():
        previous = get(store, user_id)
        changed = bool(enabled) != bool(previous['enabled']) or seconds != interval_seconds(
            previous['interval_value'], previous['interval_unit'])
        first = bool(enabled and (previous['first_run_pending'] or start_when_ready and not previous['enabled']))
        if first and store.db.execute("SELECT 1 FROM app_runs WHERE user_id=? AND mode='pipeline' AND status IN ('queued','running','cancel_requested')", (user_id,)).fetchone():
            # A pipeline already requested by the owner satisfies initial startup.
            first, changed = False, True
        if not enabled or first:
            due = None
        elif not changed and previous['next_run_at'] is not None:
            due = previous['next_run_at']
        else:
            due = stamp + seconds
        if previous['admin_paused']:
            due = None
        # Retain the historical day column for old readers; current scheduling uses exact units.
        legacy_days = days if unit == 'days' else max(1, (days + 23) // 24)
        store.db.execute('''INSERT INTO pipeline_schedules
            (user_id,enabled,interval_days,interval_value,interval_unit,mode_selected,first_run_pending,next_run_at,updated_at)
            VALUES (?,?,?,?,?,1,?,?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled,
            interval_days=excluded.interval_days,interval_value=excluded.interval_value,interval_unit=excluded.interval_unit,
            mode_selected=1,first_run_pending=excluded.first_run_pending,next_run_at=excluded.next_run_at,
            retry_after=0,blocked_reason=NULL,updated_at=excluded.updated_at''',
            (user_id,int(enabled),legacy_days,days,unit,int(first),due,now()))
        if not enabled and previous['last_run_id']:
            store.db.execute("UPDATE app_runs SET status='cancelled',ended_at=? WHERE id=? AND user_id=? AND status='queued'",
                             (now(),previous['last_run_id'],user_id))


def record_manual_pipeline(store, user_id):
    """Caller just inserted a manual pipeline in its write transaction; do not replay startup."""
    schedule = get(store, user_id)
    if not schedule['enabled'] or not schedule['first_run_pending']:
        return
    due = None if schedule['admin_paused'] else time.time() + interval_seconds(
        schedule['interval_value'], schedule['interval_unit'])
    store.db.execute('''UPDATE pipeline_schedules SET first_run_pending=0,next_run_at=?,
        retry_after=0,blocked_reason=NULL,updated_at=? WHERE user_id=?''', (due,now(),user_id))


def tick(store,clock=None):
    """Atomically enqueue at most one due run and advance its schedule. No catch-up."""
    stamp=time.time() if clock is None else clock
    with store.transaction():

        row=store.db.execute('''SELECT s.*,u.active,u.approval_status,w.setup_complete FROM pipeline_schedules s
            JOIN users u ON u.id=s.user_id LEFT JOIN workspace_state w ON w.user_id=s.user_id
            WHERE s.enabled=1 AND s.mode_selected=1 AND s.admin_paused=0 AND s.first_run_pending=0 AND s.next_run_at<=? AND s.retry_after<=?
            ORDER BY s.next_run_at,s.user_id LIMIT 1''',(stamp,stamp)).fetchone()
        if not row:return None
        uid=row['user_id']
        reason=None
        settings=None
        if not row['active'] or row['approval_status']!='approved':reason='account'
        elif row['setup_complete']==0:reason='setup'
        else:
            try:settings=store.settings(uid)
            except ValidationError:reason='settings'
            from .profile import needs_cv
            if settings and needs_cv(settings): reason='setup'
            if settings and not reason and not store.search_initialized(uid): reason='search'
            if settings and not reason and (settings.screening!='rules' or settings.summaries) and not store.db.execute("SELECT 1 FROM user_secrets WHERE user_id=? AND kind='openrouter'",(uid,)).fetchone():
                reason='credential'
        if not reason and row['first_run_pending']:
            from .readiness import configuration
            complete = configuration(store, uid, settings, row)['complete']
            reasons = {'cv': 'setup', 'target-role': 'setup', 'search-plan': 'search',
                       'openrouter': 'credential', 'budget': 'budget', 'notifications': 'notifications',
                       'telegram-commands': 'telegram-commands', 'schedule': 'choice'}
            reason = next((reasons[key] for key, ready in complete.items() if not ready), None)
        if not reason and store.db.execute("SELECT 1 FROM app_runs WHERE user_id=? AND status IN ('queued','running','cancel_requested')",(uid,)).fetchone():reason='active_run'
        if reason:
            store.db.execute('UPDATE pipeline_schedules SET blocked_reason=?,retry_after=?,updated_at=? WHERE user_id=?',(reason,stamp+(10 if row['first_run_pending'] else 60 if reason=='active_run' else 300),now(),uid))
            return None
        identity=str(uuid.uuid4())
        store.db.execute("INSERT INTO app_runs (id,user_id,mode,settings_json,created_at) VALUES (?,?,'pipeline',?,?)",(identity,uid,settings.model_dump_json(),now()))
        store.db.execute('''UPDATE pipeline_schedules SET last_run_id=?,next_run_at=?,retry_after=0,
            blocked_reason=NULL,first_run_pending=0,updated_at=? WHERE user_id=?''',(identity,stamp+interval_seconds(row['interval_value'],row['interval_unit']),now(),uid))
        return identity
