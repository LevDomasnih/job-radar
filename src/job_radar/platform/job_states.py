"""Personal application tracking, independent of the vacancy's fit assessment."""

JOB_STATES = {'new': 'New', 'want_to_apply': 'Want to apply', 'applied': 'Applied', 'ignore': 'Ignore'}
AUTOMATICALLY_DEFERRED_STATES = frozenset({'want_to_apply', 'applied', 'ignore'})
DECIDED_JOB_MESSAGE = 'Jobs in Want to Apply do not need further evaluation.'

# Historical run snapshots and old bookmarked filters remain readable. These
# values are not accepted when saving current application status.
LEGACY_VIEWS = {'saved': 'want_to_apply', 'dismissed': 'ignore', 'snoozed': 'new'}
QUEUE_LANES = {'fresh': 'Fresh', 'backlog': 'Backlog', 'want_to_apply': 'Want to apply', 'saved': 'Saved'}
