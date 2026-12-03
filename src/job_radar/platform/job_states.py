"""Personal application tracking, independent of the vacancy's fit assessment."""

JOB_STATES = {'new': 'New', 'want_to_apply': 'Want to apply', 'applied': 'Applied', 'ignore': 'Ignore'}
AUTOMATICALLY_DEFERRED_STATES = frozenset({'want_to_apply', 'applied', 'ignore'})
DECIDED_JOB_MESSAGE = 'Jobs in Want to Apply, Ignored or Tracking are excluded from evaluation.'


def review_stop_reason(job):
    """Personal decisions and active tracking stop every vacancy review path."""
    if job.get('application_tracked') or (job.get('application') or {}).get('tracked'):
        return 'applied'
    state=job.get('state')
    return state if state in AUTOMATICALLY_DEFERRED_STATES else None


class ReviewStopped(Exception):
    def __init__(self,reason):
        super().__init__(DECIDED_JOB_MESSAGE)
        self.reason=reason

# Historical run snapshots and old bookmarked filters remain readable. These
# values are not accepted when saving current application status.
LEGACY_VIEWS = {'saved': 'want_to_apply', 'dismissed': 'ignore', 'snoozed': 'new'}
QUEUE_LANES = {'fresh': 'Fresh', 'backlog': 'Backlog', 'want_to_apply': 'Want to apply', 'saved': 'Saved'}


class StateChangeError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def change_state(store, owner, job_id, state, expected, *, application_revision=None):
    """One guarded personal-decision change shared by the dashboard and MCP tools.

    The caller holds the write transaction. Returns (previous_state, application_revision).
    """
    from job_radar.platform import applications, discovery
    from job_radar.storage.repository import now
    if state not in JOB_STATES or expected not in JOB_STATES:
        raise StateChangeError('Choose a valid application status.')
    if not discovery.in_scope(store, owner, job_id):
        raise StateChangeError('Vacancy not found', 404)
    previous = store.db.execute('SELECT state FROM user_jobs WHERE user_id=? AND job_id=?', (owner, job_id)).fetchone()
    before = previous[0] if previous else 'new'
    if before != expected:
        raise StateChangeError('This status changed in another tab. Reload the vacancy before changing it again.', 409)
    current = applications.get(store, owner, job_id)
    if application_revision is not None and str(application_revision) != str(current['revision'] if current else 0):
        raise StateChangeError('This application changed in another tab. Reload it before changing its status.', 409)
    store.db.execute('INSERT INTO user_jobs (user_id,job_id,state,updated_at) VALUES (?,?,?,?) ON CONFLICT(user_id,job_id) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at', (owner, job_id, state, now()))
    applications.sync_state(store, owner, job_id, state)
    current = applications.get(store, owner, job_id)
    return before, current['revision'] if current else 0
