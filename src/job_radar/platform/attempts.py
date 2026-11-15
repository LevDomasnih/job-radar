"""Durable stage-specific retry policy; acknowledgements never erase bills."""
import time
from datetime import datetime

COOLDOWN_SECONDS = 24 * 60 * 60
MAX_AUTOMATIC_ATTEMPTS = 3


class RetryBlocked(Exception):
    pass


def reason(store, user_id, job_id, stage, key, *, run_id=None, at=None, inputs=None, job=None, sources=None):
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
        # Pre-upgrade ledgers lack job IDs. Conservatively guard a failed job
        # with matching posting/settings if its old run has unconfirmed usage.
        # A subsequent acknowledged, attributed attempt supersedes this barrier.
        from job_radar.platform.models import Settings
        from job_radar.platform.evaluation import evaluation_key, screening_key
        legacy=inputs.legacy.get((job_id, stage), []) if inputs is not None else store.db.execute("""SELECT r.settings_json,x.snapshot_json,l.created_at,l.charged_usd
            FROM run_results x JOIN app_runs r ON r.id=x.run_id JOIN usage_ledger l ON l.run_id=r.id AND l.user_id=r.user_id
            JOIN jobs j ON j.id=x.job_id
            WHERE r.user_id=? AND x.job_id=? AND json_extract(x.snapshot_json,'$.error') IS NOT NULL
            AND json_extract(x.snapshot_json,'$.signature')=j.content_hash
            AND json_extract(l.diagnostics_json,'$.scope')=?
            AND NOT EXISTS(SELECT 1 FROM ai_attempts a WHERE a.ledger_id=l.id)
            ORDER BY l.id DESC LIMIT 100""",(user_id,job_id,stage)).fetchall()
        if not legacy:return None
        job=job if job is not None else store.db.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone()
        if job:
            sources=sources if sources is not None else store.company_sources(user_id,job['company'],job_id)
            key_fn=screening_key if stage=='jev' else evaluation_key
            for row in legacy:
                if row['charged_usd'] is not None:continue
                try:
                    matches=key_fn(dict(job),Settings.model_validate_json(row['settings_json']),sources)==key
                except (ValueError,TypeError):
                    matches=True  # Unreadable historical settings cannot authorize a paid replay.
                if matches:return 'billing_uncertain'
        return None
    if any(r['charged_usd'] is None for r in rows):return 'billing_uncertain'
    if len(rows)>=MAX_AUTOMATIC_ATTEMPTS:return 'attempt_limit'
    latest=datetime.fromisoformat(rows[0]['created_at'].replace('Z','+00:00')).timestamp()
    if (time.time() if at is None else at) < latest+COOLDOWN_SECONDS:return 'retry_cooldown'
    return None


def pending_reason(store, user_id, job, settings, sources, *, run_id=None, at=None, inputs=None, final_key=None, screen_key=None):
    from job_radar.platform.evaluation import evaluation_key, screening_key
    stages=[]
    if settings.screening=='jev':
        key=screen_key if screen_key is not None else screening_key(job,settings,sources)
        cached=(job['id'],key) in inputs.cached if inputs is not None else store.db.execute('SELECT 1 FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?',(user_id,job['id'],key)).fetchone()
        if not cached:stages.append(('jev',key))
    if settings.screening=='llm' or settings.summaries:
        stages.append(('text',final_key if final_key is not None else evaluation_key(job,settings,sources)))
    for stage,key in stages:
        blocked=reason(store,user_id,job['id'],stage,key,run_id=run_id,at=at,inputs=inputs,job=job,sources=sources)
        if blocked:return blocked
    return None
