"""Fixed, credential-free failure labels shared by web, email and Telegram."""

MESSAGES = {
    'openrouter_missing': 'Add an OpenRouter API key in Connectors before running AI evaluation.',
    'openrouter_invalid': 'OpenRouter did not accept your API key. It may be invalid, disabled or expired. Replace it in Connectors.',
    'openrouter_expired': 'Your OpenRouter API key has expired. Create a new key and replace it in Connectors.',
    'openrouter_credit': 'OpenRouter cannot fund this request. Check your credit balance and API key spending limit, or choose a less expensive model.',
    'openrouter_limit': 'Your OpenRouter spending limit is exhausted. Check the key or workspace budget and its reset date.',
    'openrouter_rate': 'OpenRouter rate-limited this request. Wait before starting another run; no automatic paid retry was made.',
    'openrouter_busy': 'OpenRouter temporarily blocked spending while other requests settle. Wait before starting another run.',
    'openrouter_payment_rejected': 'OpenRouter rejected this request (HTTP 402) without confirming an exhausted balance or spending limit. Check the run details before trying again.',
    'openrouter_forbidden': 'OpenRouter blocked this request. Check key permissions, workspace budgets and provider restrictions.',
    'provider_error': 'AI evaluation could not finish. Check Connectors and the run details before trying again.',
    'collection_error': 'Some vacancy searches failed. Collected positions are retained; review the run details.',
    'assessment_error': 'Some AI assessments need attention. Completed results are retained; review pending assessments and their recovery status.',
    'assessment_stopped': 'Evaluation stopped after three consecutive assessment failures. Completed results are retained; check the model route before retrying.',
    'budget_reached': 'Evaluation stopped at your run or monthly spending limit. Completed results are retained. Review Budget before starting another run.',
    'cv_error': 'Your saved CV could not be used. Check your profile and the run details.',
    'run_error': 'The run stopped unexpectedly. Completed work is retained; review the run details.',
    'email_error': 'Your email digest could not be queued. Results are retained; review the run details and notification settings.',
    'telegram_invalid': 'Telegram did not accept your bot token. Replace it under Connectors → Notifications (Advanced setup); email and website run details remain available.',
    'telegram_forbidden': 'Telegram cannot send to your chat. Start or unblock your bot and check its chat permissions.',
    'telegram_error': 'Telegram delivery could not finish. Check the bot token, chat access and delivery status before retrying.',
}


NON_EMAIL_FAILURES = {'openrouter_busy', 'openrouter_payment_rejected', 'budget_reached'}


def failure_code(progress):
    """The execution stop takes precedence over an earlier posting failure."""
    if progress.get('stop_reason') == 'budget':
        return 'budget_reached'
    return progress.get('failure_code')


def action(code):
    if code and code.startswith('openrouter_'):
        return {'href': '/connections?section=keys', 'label': 'Connectors'}
    if code == 'budget_reached':
        return {'href': '/budget', 'label': 'Budget'}
    if code in {'assessment_error', 'assessment_stopped'}:
        return {'href': '/evaluation?section=ai', 'label': 'AI evaluation'}
    return {
        'collection_error': {'href': '/searches', 'label': 'Search setup'},
        'cv_error': {'href': '/preferences/cv', 'label': 'Your CV'},
        'email_error': {'href': '/connections?section=notifications', 'label': 'Notifications'},
        'telegram_invalid': {'href': '/connections?section=notifications#telegram-custom', 'label': 'Notifications'},
        'telegram_forbidden': {'href': '/connections?section=notifications#telegram', 'label': 'Notifications'},
        'telegram_error': {'href': '/connections?section=notifications#telegram', 'label': 'Notifications'},
    }.get(code)


def message(code):
    return MESSAGES.get(code, MESSAGES['run_error'])


def status_label(status, progress):
    if status == 'partial' and progress.get('execution_outcome') == 'stopped':
        return 'Stopped early'
    if status == 'partial' and progress.get('execution_outcome') == 'completed':
        return 'Completed with assessment issues' if progress.get('failure_code') == 'assessment_error' else 'Completed with issues'
    return status.replace('_', ' ').capitalize()


def should_email(code):
    """Suppress failure emails for transient or unconfirmed 402 responses."""
    return code in MESSAGES and code not in NON_EMAIL_FAILURES


def openrouter_failure(status, data=None):
    """Interpret only documented codes/exact literals; never echo provider text."""
    error = data.get('error') if isinstance(data, dict) else None
    error = error if isinstance(error, dict) else {}
    if status == 200 and type(error.get('code')) is int:
        status = error['code']
    metadata = error.get('metadata')
    metadata = metadata if isinstance(metadata, dict) else {}
    source = metadata.get('limit_source')
    reason = metadata.get('reason')
    if status in {402, 403} and (source in {'openrouter_key_limit', 'openrouter_guardrail_budget', 'openrouter_workspace_budget'} or reason == 'key_limit_exceeded'):
        return 'openrouter_limit'
    if status == 402:
        if source == 'openrouter_in_flight_budget' or reason == 'in_flight_budget_exhausted':
            return 'openrouter_busy'
        if source == 'openrouter_credits' or reason in {'insufficient_credits', 'weight_exceeds_budget'}:
            return 'openrouter_credit'
        return 'openrouter_payment_rejected'
    if status == 401:
        return 'openrouter_expired' if error.get('message') == 'API key expired' else 'openrouter_invalid'
    if status == 403:
        return 'openrouter_forbidden'
    if status == 429:
        return 'openrouter_rate'
    return 'provider_error'
