"""Presentation-only separation of AI results and personal application decisions."""
from urllib.parse import parse_qsl, urlencode

from job_radar.platform.job_states import LEGACY_VIEWS
from job_radar.platform.applications import STAGES, OUTCOMES
from job_radar.platform.job_states import JOB_STATES
from job_radar.platform.models import neutral_requirement
from job_radar.web.navigation import opportunities_url

INBOX_VIEWS = {
    'match': 'Selected for you by AI',
    'review': 'Needs human review',
    'excluded': 'AI mismatch',
    'processed': 'Processed',
    'ignore': 'Ignored',
    'all': 'All positions',
}
MATCH_VIEWS = {'want_to_apply': 'Want to Apply'}
RESULT_LABELS = {'match': 'AI match', 'review': 'Needs human review', 'excluded': 'AI mismatch'}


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


def _brief_reason(text: str, limit: int | None = 160) -> str:
    clean = ' '.join((text or '').split()).strip()
    if limit is None or len(clean) <= limit:
        return clean
    cut = clean[:limit].rsplit(' ', 1)[0].rstrip(' ,;:')
    return (cut or clean[:limit].rstrip()) + '…'


def triage_reasons(job: dict, settings, *, brief: bool = True) -> list[dict[str, str]]:
    """Explanation of AI mismatch or Needs human review, hidden once decided or tracked."""
    limit = 160 if brief else None
    application = job.get('application')
    if job.get('state') != 'new' or (application and application.get('tracked')) or job.get('pending'):
        return []
    ranking = job.get('ranking') or {}
    status = ranking.get('status')
    if status not in {'excluded', 'review'}:
        return []
    assessment = job.get('assessment') or {}
    findings = {f.get('criterion_id'): f for f in assessment.get('findings', []) if isinstance(f, dict)}
    overrides = job.get('effective_overrides', job.get('overrides')) or {}
    reasons: list[dict[str, str]] = []
    if status == 'excluded':
        confirmed, secondary = [], []
        for c in settings.active_criteria():
            if c.kind != 'requirement':
                continue
            finding = findings.get(c.id, {})
            if c.id in overrides:
                if overrides[c.id] == 'unmet':
                    confirmed.append({'label': c.name, 'detail': 'Marked unmet by your override.'})
                continue
            if finding.get('value') == 'unmet':
                entry = {'label': c.name, 'detail': _brief_reason(finding.get('reason'), limit) or 'Requirement not met.'}
                if finding.get('confidence', 0) >= settings.reject_threshold:
                    confirmed.append(entry)
                else:
                    secondary.append(entry)
        reasons.extend(confirmed or secondary)
        return reasons
    for c in settings.active_criteria():
        if c.kind != 'requirement':
            continue
        finding = findings.get(c.id, {})
        value = overrides.get(c.id, finding.get('value'))
        if value == 'unmet':
            detail = 'Marked unmet by your override.' if c.id in overrides else (
                _brief_reason(finding.get('reason'), limit) or 'Requirement may not be met (below mismatch threshold).'
            )
            reasons.append({'label': c.name, 'detail': detail})
        elif value != 'met' and not (value == 'not_applicable' and neutral_requirement(c, settings)):
            detail = 'Marked unknown by your override.' if c.id in overrides else (
                _brief_reason(finding.get('reason'), limit) or 'Not clearly stated in the posting.'
            )
            reasons.append({'label': c.name, 'detail': detail})
    if ranking.get('cautions'):
        flag = assessment.get('product_caution') or {}
        reasons.append({
            'label': 'Product anti-interests',
            'detail': _brief_reason(flag.get('reason'), limit) or 'Product overlaps your anti-interests.',
        })
    if not reasons and ranking.get('match') is None:
        reasons.append({
            'label': 'No known ratings',
            'detail': 'No scored criteria had enough posting evidence.',
        })
    return reasons


def card_tags(job, settings=None):
    """Canonical visible tag labels for a job card, used by both label filtering and suggestions."""
    tags, seen = [], set()
    def add(value):
        text = str(value or '').strip()
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            tags.append(text)
    assessment = job.get('assessment') or {}
    if isinstance(assessment.get('bonus'), dict) and assessment['bonus'].get('value') == 'yes':
        add('Bonuses')
    if isinstance(assessment.get('equity'), dict) and assessment['equity'].get('value') == 'yes':
        add('Equity')
    if job.get('stale') and not job.get('review_stopped'):
        add('Evaluated with old settings' if job.get('old_settings') else 'Posting has updates')
    if (job.get('ranking') or {}).get('cautions'):
        add('Product review')
    label_ids = {'specialization', 'work_mode', 'product_category'}
    if settings is not None:
        label_ids |= {c.id for c in settings.criteria if c.kind == 'label'}
    effective_overrides = job.get('effective_overrides') or {}
    for finding in assessment.get('findings') or ():
        cid = finding.get('criterion_id')
        value = effective_overrides.get(cid, finding.get('value'))
        if cid in label_ids and isinstance(value, str) and value != 'unknown':
            add(value)
    for cid, value in effective_overrides.items():
        if cid in label_ids and isinstance(value, str) and value != 'unknown':
            add(value)
    for personal in job.get('labels') or ():
        add(personal)
    return tags


def label_catalog(jobs, settings=None):
    """Sorted [label, count] pairs for all visible card tags in the current view."""
    counts, display = {}, {}
    for job in jobs:
        for tag in card_tags(job, settings):
            key = tag.casefold()
            counts[key] = counts.get(key, 0) + 1
            display.setdefault(key, tag)
    return [[display[key], count] for key, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def legacy_shortlist(query):
    view = LEGACY_VIEWS.get(dict(parse_qsl(query)).get('view'), dict(parse_qsl(query)).get('view'))
    if view=='applied':
        fields={k:v[:200] for k,v in parse_qsl(query) if k in {'q','page'}}
        return '/tracking?'+urlencode({'view':'applied',**fields})
    return opportunities_url('/matches', query, view=view) if view in MATCH_VIEWS else None
