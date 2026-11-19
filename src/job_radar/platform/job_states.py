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
