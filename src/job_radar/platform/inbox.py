import json
from job_radar.platform.evaluation import rule_assessment, key_builder
from job_radar.platform.locations import location_details, preferred_countries
from job_radar.platform.models import assessment_complete, fingerprint, score
from job_radar.platform.queue import queue_metadata
from job_radar.platform.job_states import review_stop_reason
from job_radar.platform import applications, discovery, attempts
from job_radar.platform.results import safe_url


def inbox(store, user_id, settings=None, *, baselines=None, full=True, target_job_id=None):
    own_snapshot = not store.db.in_transaction
    if own_snapshot: store.db.execute('BEGIN')
    try:
        return _read_inbox(store,user_id,settings,baselines=baselines,full=full,target_job_id=target_job_id)
    finally:
        if own_snapshot: store.db.rollback()  # A read snapshot never commits unrelated caller work.


def _read_inbox(store, user_id, settings=None, *, baselines=None, full=True, target_job_id=None):
    from job_radar.platform.workspace import Inputs, resolve_evaluation
    settings = settings or store.settings(user_id)
    inputs = Inputs(store, user_id, target_job_id=target_job_id)
    final_key = key_builder(settings)
    screen_key = key_builder(settings, screening=True) if settings.screening == 'jev' else None
    config_fp = fingerprint(settings.evaluation_config())
    load = lambda ident: dict(store.db.execute('SELECT * FROM jobs WHERE id=?', (ident,)).fetchone())
    baseline = baselines.bind(user_id, settings, load, payload=True) if baselines is not None else lambda job: rule_assessment(job, settings).model_dump()
    application_records = applications.summaries(store, user_id)
    excluded_cols = {'raw_payload'} if full or baselines is None else {'description', 'raw_payload'}
    columns = ','.join('j."'+r[1].replace('"','""')+'"' for r in store.db.execute('PRAGMA table_info(jobs)') if r[1] not in excluded_cols)
    if target_job_id is not None:
        rows = [dict(row) for row in store.db.execute(
            "SELECT " + columns + ",u.state,u.notes,u.labels_json,u.overrides_json "
            "FROM jobs j LEFT JOIN user_jobs u ON u.job_id=j.id AND u.user_id=? "
            "WHERE j.id=? AND " + discovery.scope() + " ORDER BY j.first_seen_at DESC,j.id DESC",
            [user_id, target_job_id, *([user_id] * 6)])]
    else:
        rows = [dict(row) for row in store.db.execute(
            discovery.owned_jobs_cte() +
            "SELECT " + columns + ",u.state,u.notes,u.labels_json,u.overrides_json "
            "FROM owned_jobs oj JOIN jobs j ON j.id=oj.job_id "
            "LEFT JOIN user_jobs u ON u.job_id=j.id AND u.user_id=? "
            "ORDER BY j.first_seen_at DESC,j.id DESC",
            [*([user_id] * 6), user_id])]
    signature = inputs.signature(settings, rows, application_records) if baselines is not None and not full and target_job_id is None else None
    cached = baselines.view(user_id, signature) if signature is not None else None
    if cached is not None:
        for job in cached['items']:
            job['queue'] = queue_metadata(job, settings)
            if job['pending'] or job['stale']:
                final, screen = cached['retry_keys'][str(job['id'])]
                job['retry_state'] = attempts.pending_state(store,user_id,job,settings,
                    inputs=inputs,final_key=final,screen_key=screen)
                job['retry_reason'] = job['retry_state']['reason']
                if not job['queue']['deferred']: job['queue']['deferred'] = job['retry_reason']
        return cached['items']
    items = []
    retry_keys = {}
    pref_countries = preferred_countries(settings)
    for raw in rows:
        job = dict(raw)
        job["state"] = job["state"] or "new"
        job['application'] = application_records.get(job['id'])
        job['review_stopped'] = bool(review_stop_reason(job))
        job["notes"] = job["notes"] or ""
        job["labels"] = json.loads(job["labels_json"] or "[]")
        job["overrides"] = json.loads(job["overrides_json"] or "{}")
        company = inputs.company(job)
        key = final_key(job)
        resolved = resolve_evaluation(inputs.evaluations_by_job.get(job['id'], ()), job['content_hash'], key, config_fp)
        eval_row = resolved['row']
        job['result_json'] = eval_row['result_json'] if eval_row else None
        job['evaluation_key'] = eval_row['evaluation_key'] if eval_row else None
        job['input_hash'] = eval_row['input_hash'] if eval_row else None
        job['evaluated_at'] = eval_row['created_at'] if eval_row else None
        job['effective_overrides'] = job['overrides']
        job["queue"] = queue_metadata(job, settings)
        job["old_settings"] = resolved["old_settings"]
        job["posting_updated"] = resolved["posting_updated"]
        job["stale"] = resolved["old_settings"] or resolved["posting_updated"]
        screen = screen_key(job) if screen_key else None
        screened_json = None
        if eval_row is None:
            screened_json = inputs.results.get((job['id'], key)) or (inputs.results.get((job['id'], screen)) if screen else None)
        # Preserve the latest completed evaluation so settings/posting changes
        # never wipe visible summaries or scores; evaluator-version bumps stay transparent.
        job["assessment"] = json.loads(eval_row["result_json"]) if eval_row is not None else (json.loads(screened_json) if screened_json else baseline(job))
        job["ranking"] = score(job["assessment"], settings, job["effective_overrides"])
        job['pending'] = eval_row is None or not assessment_complete(job['assessment'], settings, job['effective_overrides'])
        if job['pending'] or job['stale']:
            retry_keys[str(job['id'])] = [key, screen]
            job['retry_state']=attempts.pending_state(store,user_id,job,settings,inputs=inputs,final_key=key,screen_key=screen)
            job['retry_reason']=job['retry_state']['reason']
            if not job['queue']['deferred']:job['queue']['deferred']=job['retry_reason']
        job["company_record"] = company
        job["location"], job["location_full"] = location_details(job, preferred=pref_countries)
        job["url"] = safe_url(job["original_url"])
        job["criterion_values"] = {f["criterion_id"]: f.get("value") for f in job["assessment"]["findings"]}
        items.append(job)
    if signature is not None: baselines.remember(user_id, signature, items, retry_keys)
    return items


def assessment_backlog(jobs):
    counts = dict.fromkeys(('Awaiting assessment', 'Awaiting retry', 'Cooling down', 'Billing unconfirmed', 'Needs attention'), 0)
    for job in jobs:
        if job.get('pending') and not job.get('review_stopped') and job.get('retry_state'):
            if job['queue']['deferred'] in {None, 'retry_cooldown', 'billing_uncertain', 'attempt_limit'}:
                counts[job['retry_state']['label']] += 1
    return counts
