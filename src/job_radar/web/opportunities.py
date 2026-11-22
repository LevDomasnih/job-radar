"""Presentation-only separation of AI results and personal application decisions."""
from urllib.parse import parse_qsl, urlencode

from job_radar.platform.job_states import LEGACY_VIEWS
from job_radar.platform.applications import STAGES, OUTCOMES
from job_radar.platform.job_states import JOB_STATES
from job_radar.web.navigation import opportunities_url

INBOX_VIEWS = {'match': 'Selected for you by AI', 'review': 'Needs human review', 'processed': 'Processed', 'ignore': 'Ignored', 'all': 'All positions'}
MATCH_VIEWS = {'want_to_apply': 'Want to Apply'}
RESULT_LABELS = {'match': 'AI match', 'review': 'Needs human review', 'excluded': 'Mismatch'}


def activity_ids(store, owner):
    """Position-specific owner activity; merely collecting a position does not count."""
    tables=('user_jobs','evaluations','ai_attempts','applications')
    sql=' UNION '.join('SELECT job_id FROM '+table+' WHERE user_id=?' for table in tables)
    sql+=' UNION SELECT x.job_id FROM run_results x JOIN app_runs r ON r.id=x.run_id WHERE r.user_id=?'
    return {r[0] for r in store.db.execute(sql,[owner]*(len(tables)+1))}


def position_state(job):
    application=job.get('application')
    state=job['state']
    if state=='applied' and application and application['tracked']:
        value=application['outcome'] or application['stage']
        return value, OUTCOMES.get(value,STAGES.get(value,JOB_STATES[state]))
    return state, 'Ignored' if state=='ignore' else JOB_STATES[state]


def processing_result(job):
    if job['pending']:
        return None
    return job['ranking']['status']


def effective_state(job):
    """Single effective lifecycle state: personal decisions supersede AI triage."""
    if job['state'] != 'new':
        code, label = position_state(job)
        return {'code': code, 'label': label, 'context': 'application', 'is_outcome': code in OUTCOMES}
    result = processing_result(job)
    if result is not None:
        return {'code': result, 'label': RESULT_LABELS[result], 'context': 'assessment', 'is_outcome': False}
    return {'code': 'pending', 'label': 'Pending AI', 'context': 'assessment', 'is_outcome': False}


def awaiting_decision(job):
    """A personal choice clears this queue; reading or evaluation does not."""
    return job['state'] == 'new'


def legacy_shortlist(query):
    view = LEGACY_VIEWS.get(dict(parse_qsl(query)).get('view'), dict(parse_qsl(query)).get('view'))
    if view=='applied':
        fields={k:v[:200] for k,v in parse_qsl(query) if k in {'q','page'}}
        return '/tracking?'+urlencode({'view':'applied',**fields})
    return opportunities_url('/matches', query, view=view) if view in MATCH_VIEWS else None
