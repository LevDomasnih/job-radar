import json
from job_radar.platform.evaluation import rule_assessment, key_builder
from job_radar.platform.locations import display_location
from job_radar.platform.models import assessment_complete, score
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
    from job_radar.platform.workspace import Inputs
    settings = settings or store.settings(user_id)
    inputs = Inputs(store, user_id)
    final_key = key_builder(settings)
    screen_key = key_builder(settings, screening=True) if settings.screening == 'jev' else None
    load = lambda ident: dict(store.db.execute('SELECT * FROM jobs WHERE id=?', (ident,)).fetchone())
    baseline = baselines.bind(user_id, settings, load, payload=True) if baselines is not None else lambda job: rule_assessment(job, settings).model_dump()
    application_records = applications.summaries(store, user_id)
    columns = 'j.*' if full or baselines is None else ','.join('j."'+r[1].replace('"','""')+'"' for r in store.db.execute('PRAGMA table_info(jobs)') if r[1] not in {'description','raw_payload'})
    where, args = [], [user_id, user_id]
    where.append(discovery.scope()); args.extend([user_id]*6)
    if target_job_id is not None:
        where.append('j.id=?'); args.append(target_job_id)
    rows = list(store.db.execute("SELECT "+columns+""",
        e.result_json,e.evaluation_key,e.input_hash,e.created_at AS evaluated_at,
        u.state,u.notes,u.labels_json,u.overrides_json
        FROM jobs j LEFT JOIN evaluations e ON e.id=(SELECT x.id FROM evaluations x WHERE x.user_id=? AND x.job_id=j.id ORDER BY x.created_at DESC,x.id DESC LIMIT 1)
        LEFT JOIN user_jobs u ON u.job_id=j.id AND u.user_id=? """ +
        ('WHERE '+' AND '.join(where) if where else '')+' ORDER BY j.first_seen_at DESC,j.id DESC', args))
    # Prefer the current semantic result even when a different configuration
    # was evaluated more recently. Keep the latest row only for stale history.
    rows = [dict(row) for row in rows]
    for row in rows:
        key = final_key(row)
        result = inputs.results.get((row['id'], key))
        if result is not None:
            row.update(result_json=result, evaluation_key=key, input_hash=row['content_hash'],
                       evaluated_at=inputs.evaluated_at[(row['id'], key)])
    signature = inputs.signature(settings, rows, application_records) if baselines is not None and not full else None
    cached = baselines.view(user_id, signature) if signature is not None else None
    if cached is not None:
        for job in cached['items']:
            job['queue'] = queue_metadata(job, settings)
            if job['pending']:
                final, screen = cached['retry_keys'][str(job['id'])]
                job['retry_reason'] = attempts.pending_reason(store,user_id,job,settings,
                    inputs=inputs,final_key=final,screen_key=screen)
                if not job['queue']['deferred']: job['queue']['deferred'] = job['retry_reason']
        return cached['items']
    items = []
    retry_keys = {}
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
        job['effective_overrides'] = job['overrides']
        job["queue"] = queue_metadata(job, settings)
        job["stale"] = bool(job["result_json"]) and job["evaluation_key"] != key
        # Previous results remain in history. Do not rank current opportunities
        # using retired research or other inputs that no longer match the cache.
        job["assessment"] = json.loads(job["result_json"]) if job["result_json"] and not job["stale"] else baseline(job)
        job["ranking"] = score(job["assessment"], settings, job["effective_overrides"])
        job['pending'] = job['stale'] or not job['result_json'] or not assessment_complete(job['assessment'], settings, job['effective_overrides'])
        if job['pending']:
            screen = screen_key(job) if screen_key else None
            retry_keys[str(job['id'])] = [key, screen]
            job['retry_reason']=attempts.pending_reason(store,user_id,job,settings,inputs=inputs,final_key=key,screen_key=screen)
            if not job['queue']['deferred']:job['queue']['deferred']=job['retry_reason']
        job["company_record"] = company
        job["location"] = display_location(job)
        job["url"] = safe_url(job["original_url"])
        job["criterion_values"] = {f["criterion_id"]: f.get("value") for f in job["assessment"]["findings"]}
        items.append(job)
    if signature is not None: baselines.remember(user_id, signature, items, retry_keys)
    return items
