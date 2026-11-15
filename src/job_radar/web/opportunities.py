"""Presentation-only separation of AI results and personal application decisions."""
from urllib.parse import parse_qsl

from job_radar.platform.job_states import LEGACY_VIEWS
from job_radar.web.navigation import opportunities_url

INBOX_VIEWS = {'match': 'Matches', 'review': 'Needs review', 'processed': 'Processed', 'all': 'All opportunities'}
MATCH_VIEWS = {'want_to_apply': 'Want to apply', 'applied': 'Applied', 'ignore': 'Ignored'}
RESULT_LABELS = {'match': 'Approved', 'review': 'Needs review', 'excluded': 'Mismatch'}


def processing_result(job):
    if job['pending'] or job['stale']:
        return None
    return job['ranking']['status']


def legacy_shortlist(query):
    view = LEGACY_VIEWS.get(dict(parse_qsl(query)).get('view'), dict(parse_qsl(query)).get('view'))
    return opportunities_url('/matches', query, view=view) if view in MATCH_VIEWS else None
