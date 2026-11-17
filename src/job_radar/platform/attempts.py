"""Durable stage-specific retry policy; acknowledgements never erase bills."""
import time
from datetime import datetime

COOLDOWN_SECONDS = 24 * 60 * 60
MAX_AUTOMATIC_ATTEMPTS = 3


class RetryBlocked(Exception):
    pass


def reason(store, user_id, job_id, stage, key, *, run_id=None, at=None, inputs=None):
    if inputs is not None and inputs.owner != user_id:
        raise ValueError('Workspace owner mismatch')
    if run_id:
        if store.db.execute("""SELECT 1 FROM ai_attempts a JOIN usage_ledger l ON l.id=a.ledger_id
            WHERE a.user_id=? AND a.job_id=? AND a.stage=? AND a.semantic_key=? AND l.run_id=?""",(user_id,job_id,stage,key,run_id)).fetchone():
            return 'attempt_limit'
        run = store.db.execute('SELECT retry_ai,target_job_id FROM app_runs WHERE id=? AND user_id=?', (run_id,user_id)).fetchone()
        if run and run['retry_ai'] and run['target_job_id']==job_id:
            return None
    rows = inputs.attempts.get((job_id, stage, key), []) if inputs is not None else store.db.execute('''SELECT a.created_at,l.charged_usd FROM ai_attempts a
        JOIN usage_ledger l ON l.id=a.ledger_id AND l.user_id=a.user_id
        WHERE a.user_id=? AND a.job_id=? AND a.stage=? AND a.semantic_key=? ORDER BY a.ledger_id DESC''',
        (user_id,job_id,stage,key)).fetchall()
    if not rows:
        return None
    if any(r['charged_usd'] is None for r in rows):return 'billing_uncertain'
    if len(rows)>=MAX_AUTOMATIC_ATTEMPTS:return 'attempt_limit'
    latest=datetime.fromisoformat(rows[0]['created_at'].replace('Z','+00:00')).timestamp()
    if (time.time() if at is None else at) < latest+COOLDOWN_SECONDS:return 'retry_cooldown'
    return None


def pending_reason(store, user_id, job, settings, *, run_id=None, at=None, inputs=None, final_key=None, screen_key=None):
    from job_radar.platform.evaluation import evaluation_key, screening_key
    stages=[]
    if settings.screening=='jev':
        key=screen_key if screen_key is not None else screening_key(job,settings)
        cached=(job['id'],key) in inputs.cached if inputs is not None else store.db.execute('SELECT 1 FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?',(user_id,job['id'],key)).fetchone()
        if not cached:stages.append(('jev',key))
    if settings.screening=='llm' or settings.summaries:
        stages.append(('text',final_key if final_key is not None else evaluation_key(job,settings)))
    for stage,key in stages:
        blocked=reason(store,user_id,job['id'],stage,key,run_id=run_id,at=at,inputs=inputs)
        if blocked:return blocked
    return None
