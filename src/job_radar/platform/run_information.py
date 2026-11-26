"""User-facing run explanations built from safe codes and owner-scoped records."""
import json
import re

from job_radar.platform.queue import QUEUE_REASONS
from job_radar.platform.assessment_components import component_notice


RECOVERY_MESSAGES = {
    'waiting': 'Recovery is waiting until other postings have been processed.',
    'succeeded': 'One automatic recovery attempt succeeded.',
    'failed': 'One automatic recovery attempt did not produce an accepted assessment.',
    'no_longer_required': 'A recovery call was no longer required after your criteria corrections.',
    'recovery_limit': 'Recovery was not attempted because this run reached its recovery attempt limit.',
    'recovery_budget': 'Recovery was not attempted because the remaining recovery spending allowance was insufficient.',
    'budget': 'Recovery was not attempted because the run or monthly spending limit was reached.',
    'billing_uncertain': 'Recovery was not attempted because an earlier charge is unconfirmed.',
    'attempt_limit': 'Recovery was not attempted because the automatic attempt limit was reached.',
    'not_recoverable': 'This failure does not qualify for automatic recovery.',
    'recovery_unavailable': 'This failure does not qualify for automatic recovery.',
    'stopped': 'Recovery was not attempted because evaluation stopped early.',
    'decision': 'Recovery was skipped because your decision stopped further review.',
}


def assessment_events(results, requests, *, active=False):
    """Preserve the run's outcome; live retry guidance is attached separately."""
    by_job = {}
    for item in requests:
        by_job.setdefault(item['diagnostic'].get('job_id'), []).append(item['diagnostic'])
    events = []
    for job in results:
        recovery = job.get('queue', {}).get('recovery_status')
        diagnostics = by_job.get(job['id'], [])
        if recovery is None:
            children = [d for d in diagnostics if d.get('recovery_of')]
            if children:
                recovery = 'succeeded' if children[-1]['code'] == 'accepted' else 'failed'
        if recovery == 'waiting' and not active:
            recovery = 'stopped'
        if not job.get('error') and not recovery:
            if notice := component_notice(job.get('assessment',{})):
                events.append({'id':job['id'],'title':job['title'],'unresolved':False,'cause':notice,'recovery':''})
            continue
        originals = [d for d in diagnostics if not d.get('recovery_of') and d['code'] != 'accepted']
        diagnostic = originals[-1] if originals else {}
        cause = job.get('error') or 'The original assessment could not be accepted.'
        code = diagnostic.get('code')
        if code == 'answer_json':
            cause = ('The model returned extra text outside the assessment, so its answer was rejected.'
                     if diagnostic.get('parse_error') == 'trailing_data' else
                     'The model returned an unreadable assessment, so its answer was rejected.')
        elif code == 'schema':
            cause = 'The model returned an incomplete or invalid assessment, so its answer was rejected.'
        elif code == 'empty_content':
            cause = 'The model returned no assessment text.'
        elif code == 'finish' and diagnostic.get('finish') == 'length':
            cause = 'The model reached its answer length limit before completing the assessment.'
        elif code == 'refusal':
            cause = 'The model declined to assess this posting.'
        events.append({'id': job['id'], 'title': job['title'], 'unresolved': bool(job.get('error')),
                       'cause': cause, 'recovery': RECOVERY_MESSAGES.get(recovery, 'Recovery details were not recorded for this run.')})
    return events


def current_status(job):
    if job is None:
        return {'label': 'Outside current search scope'}
    if job.get('review_stopped'):
        return {'label': 'Review stopped by your decision'}
    if not job['pending'] and not job.get('stale'):
        return {'label': 'Assessment completed since this run'}
    deferred = job['queue'].get('deferred')
    if deferred and deferred not in {'retry_cooldown', 'billing_uncertain', 'attempt_limit'}:
        return {'label': QUEUE_REASONS[deferred]}
    return job.get('retry_state') or {'label': 'Awaiting assessment'}


def discovery_errors(raw, status):
    """Historical error strings are untrusted: show only mapped codes/statuses."""
    try:
        errors = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        errors = None
    if not isinstance(errors, list):
        errors = []
    messages = []
    for error in errors[:10] or ([None] if status == 'failed' else []):
        match = re.match(r'^([a-z_]+):', error[:512]) if isinstance(error, str) else None
        code = match[1] if match else None
        http = re.search(r'\(HTTP ([0-9]{3})\)$', error[-16:]) if isinstance(error, str) else None
        http = int(http[1]) if http else None
        if code == 'http_error' and http in {401, 403}:
            message = 'The vacancy source denied access. Check your source connection before collecting again.'
        elif code == 'retry_later' or code == 'http_error' and http == 429:
            message = 'The vacancy source rate-limited this search. Wait before collecting again.'
        elif code == 'http_error' and http and http >= 500:
            message = 'The vacancy source was temporarily unavailable. Try a later collection run.'
        else:
            message = {
                'record_schema': 'Some vacancy records were invalid and skipped. Valid positions were retained and discovery continued.',
                'transport_error': 'The vacancy source could not be reached. Try a later collection run.',
                'deadline': 'Collection reached its time limit. Collected positions are retained; a later run can continue discovery.',
                'http_error': 'The vacancy source rejected this search. Review the saved search before collecting again.',
                'schema_error': 'The vacancy source returned unusable vacancy data. Try a later collection run.',
                'ignored_filter': 'The vacancy source did not apply the requested filters. Review the saved search before collecting again.',
                'pagination_mismatch': 'The vacancy source returned an unexpected result page. Try a later collection run.',
                'response_encoding': 'The vacancy source returned an unreadable response. Try a later collection run.',
                'too_large': 'The vacancy source response exceeded the size limit. Review the saved search before collecting again.',
            }.get(code, 'This search could not finish. Collected positions are retained; review the saved search and try a later run.')
        if message not in messages:
            messages.append(message)
    return messages
