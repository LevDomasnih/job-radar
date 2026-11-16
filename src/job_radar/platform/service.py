import json
import os
import sqlite3
import time

import httpx

from job_radar.api.client import FreehireClient, CollectionCancelled
from job_radar.config import Profile, load_searches
from job_radar.ingestion.pipeline import ingest
from job_radar.platform.evaluation import BudgetReached, Evaluator, JobAssessmentError, ProviderError, context, evaluation_key, rule_assessment, screening_key, screening_config, key_builder
from job_radar.platform.models import Assessment, Settings, RETIRED_CRITERION_IDS, fingerprint, score
from job_radar.platform.providers import OPENROUTER_MODELS
from job_radar.platform.queue import plan_queue, queue_metadata
from job_radar.platform.companies import for_job, job_marks, seed
from job_radar.platform.job_states import AUTOMATICALLY_DEFERRED_STATES
from job_radar.platform.compensation import BENEFIT_INSTRUCTIONS
from job_radar.platform.cv_contract import CVError
from job_radar.platform.telegram import digest_messages, http_url, run_url
from job_radar.platform import applications, email_digests, discovery, attempts
from job_radar.storage.repository import now


def safe_url(value):
    return http_url(value)


def run_snapshot(job, assessment, ranking, pending=False, overrides=None, company_marks=None, effective_overrides=None):
    values = {f["criterion_id"]: f.get("value") for f in assessment["findings"]}
    overrides = overrides if overrides is not None else job.get('overrides', {})
    company_marks = company_marks if company_marks is not None else job.get('company_marks', {})
    return {"id": job["id"], "signature": job["content_hash"], "title": job["title"], "company": job["company"],
            "location": job.get("location"), "url": safe_url(job.get("original_url")), "work_mode": values.get("work_mode"),
            "assessment": assessment, "summary": assessment["summary"], "ranking": ranking, "match": ranking["match"],
            "review": ranking["status"] == "review", "pending": pending, "overrides": overrides,
            "company_marks": company_marks, "effective_overrides": effective_overrides if effective_overrides is not None else job.get('effective_overrides', overrides)}


def record_result(store, user_id, run_id, job, assessment, settings, pending=False, error=None, queue=None):
    row = store.db.execute("SELECT overrides_json FROM user_jobs WHERE user_id=? AND job_id=?", (user_id, job["id"])).fetchone()
    raw = assessment.model_dump()
    overrides = json.loads(row[0]) if row else {}
    company_marks = job_marks(store, user_id, job)
    effective_overrides = {k: v for k, v in overrides.items() if k not in RETIRED_CRITERION_IDS}
    snapshot = run_snapshot(job, raw, score(raw, settings, effective_overrides), pending, overrides, company_marks, effective_overrides)
    if error:
        snapshot["error"] = error
    if queue is not None:
        snapshot["queue"] = queue
    store.save_run_result(user_id, run_id, job["id"], snapshot)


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
    personal = settings.searches is not None
    columns = 'j.*' if full or baselines is None else ','.join('j."'+r[1].replace('"','""')+'"' for r in store.db.execute('PRAGMA table_info(jobs)') if r[1] not in {'description','raw_payload'})
    where, args = [], [user_id, user_id]
    if personal:
        where.append(discovery.scope()); args.extend([user_id]*3)
    if target_job_id is not None:
        where.append('j.id=?'); args.append(target_job_id)
    rows = list(store.db.execute("SELECT "+columns+""",json_extract(j.raw_payload,'$.enrichment.relocation') AS _relocation,
        e.result_json,e.evaluation_key,e.input_hash,e.created_at AS evaluated_at,
        u.state,u.notes,u.labels_json,u.overrides_json
        FROM jobs j LEFT JOIN evaluations e ON e.id=(SELECT x.id FROM evaluations x WHERE x.user_id=? AND x.job_id=j.id ORDER BY x.created_at DESC,x.id DESC LIMIT 1)
        LEFT JOIN user_jobs u ON u.job_id=j.id AND u.user_id=? """ +
        ('WHERE '+' AND '.join(where) if where else '')+' ORDER BY j.first_seen_at DESC,j.id DESC', args))
    signature = inputs.signature(settings, rows, application_records) if baselines is not None and not full else None
    cached = baselines.view(user_id, signature) if signature is not None else None
    if cached is not None:
        for job in cached['items']:
            job['queue'] = queue_metadata(job, settings)
            if job['pending']:
                final, screen = cached['retry_keys'][str(job['id'])]
                sources = inputs.sources(job, job['company_record'])
                job['retry_reason'] = attempts.pending_reason(store,user_id,job,settings,sources,
                    inputs=inputs,final_key=final,screen_key=screen)
                if not job['queue']['deferred']: job['queue']['deferred'] = job['retry_reason']
        return cached['items']
    items = []
    retry_keys = {}
    for raw in rows:
        job = dict(raw)
        job["state"] = job["state"] or "new"
        job['application'] = application_records.get(job['id'])
        job["notes"] = job["notes"] or ""
        job["labels"] = json.loads(job["labels_json"] or "[]")
        job["overrides"] = json.loads(job["overrides_json"] or "{}")
        company = inputs.company(job)
        sources = inputs.sources(job, company)
        key = final_key(job, sources)
        job['company_marks'] = inputs.job_marks(company)
        job['effective_overrides'] = {k: v for k, v in job['overrides'].items() if k not in RETIRED_CRITERION_IDS}
        job["queue"] = queue_metadata(job, settings)
        job["stale"] = bool(job["result_json"]) and job["evaluation_key"] != key
        # Previous results remain in history. Do not rank current opportunities
        # using retired research or other inputs that no longer match the cache.
        job["assessment"] = json.loads(job["result_json"]) if job["result_json"] and not job["stale"] else baseline(job)
        job["ranking"] = score(job["assessment"], settings, job["effective_overrides"])
        job["pending"] = job["stale"] or not job["result_json"] or job["assessment"].get("stage") != "complete"
        if job['pending']:
            screen = screen_key(job,sources) if screen_key else None
            retry_keys[str(job['id'])] = [key, screen]
            job['retry_reason']=attempts.pending_reason(store,user_id,job,settings,sources,inputs=inputs,final_key=key,screen_key=screen)
            if not job['queue']['deferred']:job['queue']['deferred']=job['retry_reason']
        job["company_record"] = company
        job["url"] = safe_url(job["original_url"])
        job["criterion_values"] = {f["criterion_id"]: f.get("value") for f in job["assessment"]["findings"]}
        job['company_tier'] = None  # Retained compatibility field; company judgments never rank jobs.
        items.append(job)
    if signature is not None: baselines.remember(user_id, signature, items, retry_keys)
    return items


def save_evaluation(store, user_id, job, key, assessment, settings=None, run_id=None, config=None):
    with store.db:
        store.db.execute("""INSERT INTO evaluations (user_id,job_id,evaluation_key,input_hash,result_json,created_at,config_json,run_id) VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(user_id,job_id,evaluation_key) DO UPDATE SET result_json=excluded.result_json,created_at=excluded.created_at,
            config_json=excluded.config_json,run_id=COALESCE(evaluations.run_id,excluded.run_id)""",
                         (user_id, job["id"], key, job["content_hash"], assessment.model_dump_json(), now(), json.dumps(config if config is not None else settings.evaluation_config() if settings else {}), run_id))


def estimate_work(store, user_id, settings, *, baselines=None):
    """Offline planning estimate; the exact atomic reservation still happens before each call."""
    from job_radar.platform.workspace import Inputs
    inputs = Inputs(store, user_id) if baselines is not None else None
    plan, estimate = plan_queue(store, user_id, settings, inputs=inputs, baselines=baselines), 0.0
    criteria_size = len(json.dumps(settings.evaluation_config()["criteria"]).encode())
    screen_key = key_builder(settings, screening=True)
    for item in plan.selected:
        job, sources = item.job, item.sources
        state = context(job, settings, sources)
        size = len(json.dumps(state).encode()) + criteria_size + 16000 + (settings.cv_context.text_bytes if settings.cv_context else 0)
        screened = ((job['id'],screen_key(job,sources)) in inputs.cached if inputs is not None else store.db.execute("SELECT 1 FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?", (user_id, job["id"], screen_key(job,sources))).fetchone()) if settings.screening == "jev" else None
        if settings.screening == "jev" and not item.cached and not screened:
            estimate += (size + (len(settings.active_criteria())+len(BENEFIT_INSTRUCTIONS))*len(state["passages"])*100) * .042 / 1_000_000
        if settings.screening == "llm" or settings.summaries:
            prices = OPENROUTER_MODELS[settings.openrouter_model][1:]
            estimate += (size * prices[0] + 6000 * prices[1]) / 1_000_000
    return {"pending": plan.pending, "deferred": plan.deferred, "planned_jobs": len(plan.selected), "estimated_usd": round(estimate, 4), "run_limit": settings.run_budget,
            "monthly_remaining": round(max(0, settings.monthly_budget-store.spending(user_id)), 4)}


def execute_run(store, vault, run, search_config="config/searches.yaml", client=None, telegram_client=None):
    if run['mode'] == 'suggest_searches':
        from job_radar.platform.search_suggestions import execute
        return execute(store, vault, run, client=client)
    user_id, run_id = run["user_id"], run["id"]
    if run["mode"] not in {"collect", "evaluate", "pipeline", "notify"}:
        with store.db:
            store.db.execute("UPDATE app_runs SET status='cancelled',ended_at=?,error=? WHERE id=? AND user_id=?",
                             (now(), "This run mode has been retired; no request was made.", run_id, user_id))
        return "cancelled"
    settings = Settings.model_validate_json(run["settings_json"])
    progress = {"collected": 0, "new": 0, "updated": 0, "evaluated": 0, "cached": 0, "excluded": 0, "pending": 0, "deferred": 0, "failed": 0}
    from job_radar.platform.deadlines import RUN_SECONDS
    deadline=time.monotonic()+RUN_SECONDS
    status, error = "complete", None
    evaluator = Evaluator(store, vault, user_id, run_id, settings, client=client)
    evaluator.deadline=deadline
    def check_deadline():
        if time.monotonic()>=deadline:raise ProviderError("Run time limit reached; completed work is retained.")
    def cancelled():
        row=store.db.execute('SELECT r.status,u.active,u.approval_status FROM app_runs r JOIN users u ON u.id=r.user_id WHERE r.id=? AND r.user_id=?',(run_id,user_id)).fetchone()
        return not row or row['status'] in {'cancel_requested','cancelled','interrupted'} or not row['active'] or row['approval_status']!='approved'
    try:
        if cancelled():raise CollectionCancelled
        seed(store)
        if run["mode"] in {"collect", "pipeline"}:
            config = load_searches(search_config)
            config.max_records_per_search = settings.collection_limit
            config.open_within_days = settings.queue_max_age_days
            # The legacy shared rule table keeps its default profile; personal results live in evaluations.
            profile = Profile()
            token = store.secret(user_id, "freehire", vault)
            with FreehireClient(interval=config.request_interval_seconds, token=token, use_environment_token=False,cancelled=cancelled,deadline=deadline) as source:
                results = (discovery.collect(store,source,settings,user_id,cancelled,run_id=run_id) if settings.searches is not None else
                    ingest(store, source, config, profile, discovery_country=settings.country,cancelled=cancelled,cursor_owner=user_id,app_run_id=run_id))
            progress.update(collected=sum(r["retrieved"] for r in results), new=sum(r["new"] for r in results), updated=sum(r["updated"] for r in results))
            if cancelled() or any(r['status']=='cancelled' for r in results):raise CollectionCancelled
            if any(r["status"] != "complete" for r in results):
                status, error = "partial", "Some collection segments failed; available jobs were retained."
        if run["mode"] in {"evaluate", "pipeline"}:
            plan = plan_queue(store, user_id, settings, run["target_job_id"], run_id)
            selected_ids = {item.job["id"] for item in plan.selected}
            for item in plan.items:
                if cancelled():raise CollectionCancelled
                item.queue["selected"] = item.job["id"] in selected_ids
                if item.complete:
                    save_evaluation(store, user_id, item.job, item.key, item.assessment, settings, run_id)
                    progress["cached"] += 1
                record_result(store, user_id, run_id, item.job, item.assessment, settings, pending=not item.complete, queue=item.queue)
            progress["pending"], progress["deferred"] = plan.pending, plan.deferred
            store.progress(run_id, progress)
            consecutive_job_errors = 0
            for item in plan.selected:
                check_deadline()
                job, sources, key, cached = item.job, item.sources, item.key, item.cached
                result = item.assessment
                current = store.db.execute("SELECT status FROM app_runs WHERE id=?", (run_id,)).fetchone()[0]
                if current == "cancel_requested":
                    status = "cancelled"
                    break
                if not store.db.execute("SELECT active FROM users WHERE id=?", (user_id,)).fetchone()[0]:
                    status = "cancelled"
                    break
                # Shortlist edits made while a run is active must still stop
                # new paid work. Keep the run's settings and source snapshot.
                live = store.db.execute("SELECT state FROM user_jobs WHERE user_id=? AND job_id=?", (user_id, job["id"])).fetchone()
                item.queue = queue_metadata(job | (dict(live) if live else {}), settings, explicit=run["target_job_id"] is not None) | {"selected": True}
                if item.queue["deferred"]:
                    record_result(store, user_id, run_id, job, result, settings, pending=True, queue=item.queue)
                    progress["pending"] -= 1
                    progress["deferred"] += 1
                    store.progress(run_id, progress)
                    continue
                try:
                    # Account-owned notes may change during a run. Refresh the context.
                    current_sources = store.company_sources(user_id, job["company"], job["id"])
                    current_key = evaluation_key(job, settings, current_sources)
                    if current_key != key:
                        sources, key = current_sources, current_key
                        current_cache = store.db.execute("SELECT result_json FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?", (user_id, job["id"], key)).fetchone()
                        cached = bool(current_cache)
                        result = Assessment.model_validate_json(current_cache[0]) if current_cache else rule_assessment(job, settings)
                        if cached and result.stage == "complete":
                            record_result(store, user_id, run_id, job, result, settings, queue=item.queue)
                            progress["cached"] += 1
                            progress["pending"] -= 1
                            continue
                    evaluator.job_attempt=(job["id"], {"jev":screening_key(job,settings,sources),"text":key})
                    from job_radar.platform.cv import text as cv_text
                    state = context(job, settings, sources, cv_text=cv_text(settings, vault, user_id))
                    if not cached and settings.screening == "jev":
                        stage_key = screening_key(job, settings, sources)
                        screened = store.db.execute("SELECT result_json FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?", (user_id, job["id"], stage_key)).fetchone()
                        result = Assessment.model_validate_json(screened[0]) if screened else evaluator.jev(state)
                        if not screened:
                            save_evaluation(store, user_id, job, stage_key, result, settings, run_id, config=screening_config(settings))
                        save_evaluation(store, user_id, job, key, result, settings, run_id)
                    rank = score(result.model_dump(), settings)
                    confirmed_failure = settings.screening == "jev" and any(f.value == "unmet" and f.confidence >= settings.reject_threshold and f.evidence
                                            for f in result.findings if any(c.id == f.criterion_id and c.enabled and c.kind == "requirement" for c in settings.active_criteria()))
                    if settings.screening == "llm":
                        result = evaluator.text(state)
                    elif settings.summaries and not confirmed_failure and rank["status"] != "excluded":
                        result = evaluator.text(state, result)
                    elif rank["unmet"] and settings.screening == "jev":
                        result.summary = "Review required: " + ", ".join(rank["unmet"]) + ". The paid brief was skipped because source evidence indicates an unmet requirement."
                    # Strong legacy exclusions remain visible even if a model overlooks them.
                    guards = {f.criterion_id: f for f in rule_assessment(job, settings).findings if f.value == "unmet"}
                    for index, finding in enumerate(result.findings):
                        if finding.criterion_id in guards:
                            result.findings[index] = guards[finding.criterion_id]
                    result.stage = "complete"
                    save_evaluation(store, user_id, job, key, result, settings, run_id)
                    record_result(store, user_id, run_id, job, result, settings, queue=item.queue)
                    progress["evaluated"] += 1
                    progress["pending"] -= 1
                    progress["excluded"] += score(result.model_dump(), settings)["status"] == "excluded"
                    consecutive_job_errors = 0
                except BudgetReached as exc:
                    record_result(store, user_id, run_id, job, result, settings, pending=True, queue=item.queue)
                    status, error = "partial", str(exc)
                    break
                except JobAssessmentError as exc:
                    record_result(store, user_id, run_id, job, result, settings, pending=True, error=str(exc), queue=item.queue)
                    progress["failed"] += 1
                    consecutive_job_errors += 1
                    status, error = "partial", f"{progress['failed']} assessment(s) failed and remain pending. Latest failure: {exc}"
                    store.progress(run_id, progress)
                    # Do not multiply bills if the route is systematically
                    # incompatible. Never retry this vacancy in the same run.
                    if consecutive_job_errors >= 3:
                        error = "Stopped after three consecutive assessment failures; check the model route. " + error
                        break
                    continue
                except (ProviderError, CVError) as exc:
                    record_result(store, user_id, run_id, job, result, settings, pending=True, error=str(exc), queue=item.queue)
                    progress["failed"] += 1
                    status, error = "partial", str(exc)
                    # Configuration/credit failures affect subsequent jobs; stop rather than multiplying calls.
                    break
                store.progress(run_id, progress)
            if progress["pending"] and status == "complete":
                status = "partial"
                error = "Job limit reached; remaining evaluations are pending."
        store.progress(run_id, progress)
        delivery = None
        if run.get("retry_delivery_id"):
            row = store.db.execute("SELECT * FROM deliveries WHERE id=? AND user_id=?", (run["retry_delivery_id"], user_id)).fetchone()
            if row:
                send_delivery(store, vault, dict(row), telegram_client, active_run_id=run_id)
                delivery = dict(store.db.execute("SELECT * FROM deliveries WHERE id=? AND user_id=?", (row["id"], user_id)).fetchone())
        if store.db.execute("SELECT status FROM app_runs WHERE id=? AND user_id=?", (run_id, user_id)).fetchone()[0] == "cancel_requested":
            status, error = "cancelled", None
        elif delivery and delivery["status"] != "sent":
            status, error = "partial", "Telegram delivery did not finish. Review its status before retrying in Runs & delivery."
    except ProviderError as exc:
        status,error="partial",str(exc)
    except CollectionCancelled:
        status,error='cancelled',None
    except Exception as exc:
        # Error types only: third-party exceptions can contain credentials and request URLs.
        status, error = "failed", f"Run stopped ({type(exc).__name__}). Check settings and service health."
    finally:
        evaluator.close()
        if cancelled():status,error='cancelled',None
        bot_requested=bool(store.db.execute('SELECT 1 FROM telegram_command_updates WHERE user_id=? AND run_id=?',(user_id,run_id)).fetchone())
        if settings.telegram_enabled and (store.settings(user_id).telegram_enabled or bot_requested) and not run.get('retry_delivery_id') and run['mode']!='collect' and status!='cancelled':
            try:
                delivery=notify(store,vault,user_id,run_id,settings,progress,status,telegram_client)
                if delivery and delivery['status']!='sent':
                    if status=='complete':status='partial'
                    error=(error+' ' if error else '')+'Telegram delivery did not finish. Review its status before retrying in Runs & delivery.'
            except Exception:
                if status=='complete':status='partial'
                error=(error+' ' if error else '')+'Telegram delivery could not finish. Review its status in Runs & delivery.'
        with store.db:
            if not store.db.in_transaction:store.db.execute('BEGIN IMMEDIATE')
            if cancelled():status,error='cancelled',None
            if settings.email_enabled and not run.get('retry_delivery_id') and run['mode']!='collect' and status!='cancelled':
                store.db.execute('SAVEPOINT email_digest')
                try:
                    email_digests.enqueue(store,user_id,run_id,settings,progress,status)
                    store.db.execute('RELEASE email_digest')
                except (ValueError,TypeError,KeyError,sqlite3.Error):
                    store.db.execute('ROLLBACK TO email_digest')
                    store.db.execute('RELEASE email_digest')
                    if status=='complete':status='partial'
                    error=(error+' ' if error else '')+'Email digest could not be queued. Results are retained.'
            store.db.execute("UPDATE app_runs SET status=?,ended_at=?,heartbeat=?,progress_json=?,error=? WHERE id=?", (status, now(), time.time(), json.dumps(progress), error, run_id))
    return status


def select_notifications(store,user_id,settings,channel="telegram"):
    table = {"telegram":"notified_jobs","email":"email_notified_jobs"}[channel]
    selected = []
    for job in sorted(inbox(store, user_id, settings), key=lambda j: j["ranking"]["match"] or -1, reverse=True):
        rank = job["ranking"]
        if job["queue"]["deferred"] or job["state"] in AUTOMATICALLY_DEFERRED_STATES or job["pending"] or job["stale"] or rank["match"] is None or rank["match"] < settings.notification_min:
            continue
        if rank["status"] == "excluded" or rank["status"] == "review" and not settings.notify_review:
            continue
        previous = store.db.execute(f"SELECT signature,match FROM {table} WHERE user_id=? AND job_id=?"+(' AND signature=?' if channel=='email' else ''),
                                    (user_id,job['id'],job['content_hash']) if channel=='email' else (user_id,job['id'])).fetchone()
        if previous and previous["signature"] == job["content_hash"] and rank["match"] < (previous["match"] or 0) + 1:
            continue
        if channel=='email':
            reserved=store.db.execute("""SELECT 1 FROM email_deliveries d,json_each(d.payload_json,'$.jobs') j
                WHERE d.user_id=? AND d.status IN ('queued','sending','uncertain')
                AND json_extract(j.value,'$.id')=? AND json_extract(j.value,'$.signature')=?
                AND ?<json_extract(j.value,'$.match')+1 LIMIT 1""",
                (user_id,job['id'],job['content_hash'],rank['match'])).fetchone()
            if reserved:continue
        selected.append(run_snapshot(job, job["assessment"], rank))
        if len(selected) >= settings.notification_limit:
            break
    return selected


def notify(store, vault, user_id, run_id, settings, progress, status, client=None):
    existing = store.db.execute("SELECT * FROM deliveries WHERE user_id=? AND run_id=? ORDER BY id LIMIT 1", (user_id, run_id)).fetchone()
    if existing:
        return dict(existing)  # Never regenerate a partially sent digest or replay it implicitly.
    selected = select_notifications(store,user_id,settings)
    run = store.db.execute("SELECT mode,created_at FROM app_runs WHERE id=? AND user_id=?", (run_id, user_id)).fetchone()
    if not run:
        raise ValueError("Run not found")
    url = run_url(os.getenv("JOB_RADAR_PUBLIC_ORIGIN") or "http://localhost:8805", run_id)
    messages = digest_messages(selected, url=url, status=status, progress=progress, mode=run["mode"], created_at=run["created_at"])
    payload = {"messages": messages, "jobs": selected, "chat_id": settings.telegram_chat, "sent_count": 0, "message_ids": []}
    signature = fingerprint({"run": run_id, "jobs": selected})
    with store.db:
        for job in selected:
            store.save_run_result(user_id, run_id, job["id"], job, replace=False)
        store.db.execute("INSERT OR IGNORE INTO deliveries (user_id,run_id,fingerprint,payload_json,created_at,updated_at) VALUES (?,?,?,?,?,?)", (user_id, run_id, signature, json.dumps(payload), now(), now()))
    delivery = store.db.execute("SELECT * FROM deliveries WHERE user_id=? AND fingerprint=?", (user_id, signature)).fetchone()
    if delivery["status"] == "queued":
        send_delivery(store, vault, dict(delivery), client, active_run_id=run_id)
    return dict(store.db.execute("SELECT * FROM deliveries WHERE user_id=? AND id=?", (user_id, delivery["id"])).fetchone())


def send_delivery(store, vault, delivery, client=None, active_run_id=None):
    user_id = delivery["user_id"]
    with store.db:
        claim = store.db.execute("UPDATE deliveries SET status='sending',updated_at=? WHERE id=? AND user_id=? AND status='queued'", (now(), delivery["id"], user_id))
        if not claim.rowcount:
            return
        delivery = dict(store.db.execute("SELECT * FROM deliveries WHERE id=? AND user_id=?", (delivery["id"], user_id)).fetchone())
    try:
        token = store.secret(user_id, "telegram", vault)
        payload = json.loads(delivery["payload_json"])
        if not isinstance(payload, dict) or "chat_id" not in payload:
            raise ValueError
    except (ValueError, TypeError):
        with store.db:
            store.db.execute("UPDATE deliveries SET status='failed',updated_at=? WHERE id=? AND user_id=?", (now(), delivery["id"], user_id))
        return
    if not token or not payload["chat_id"]:
        with store.db:
            store.db.execute("UPDATE deliveries SET status='failed',updated_at=? WHERE id=?", (now(), delivery["id"]))
        return
    owned = client is None
    client = client or httpx.Client(timeout=20, follow_redirects=False, trust_env=False)
    state, message_id = "sent", delivery.get("message_id")
    try:
        messages = payload.get("messages") or [{"text": payload["text"], "jobs": payload["jobs"]}]
        for index in range(payload.get("sent_count", 0), len(messages)):
            if active_run_id:
                active = store.db.execute("SELECT r.status,u.active FROM app_runs r JOIN users u ON u.id=r.user_id WHERE r.id=? AND r.user_id=?", (active_run_id, user_id)).fetchone()
                if not active or not active["active"] or active["status"] in {"cancel_requested", "cancelled", "interrupted"}:
                    state = "queued"
                    break
            message = messages[index]
            body = {"chat_id": payload["chat_id"], "text": message["text"], "link_preview_options": {"is_disabled": True}}
            body.update({k: message[k] for k in ("parse_mode", "reply_markup") if k in message})
            response = client.post(f"https://api.telegram.org/bot{token}/sendMessage", json=body)
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            if response.status_code != 200 or not data.get("ok"):
                state = "uncertain" if response.status_code >= 500 or data.get("error_code", 0) >= 500 else "failed"
                break
            received = data["result"]["message_id"]
            if type(received) is not int or received <= 0:
                raise ValueError
            message_id = str(received)
            payload["sent_count"] = index + 1
            payload.setdefault("message_ids", []).append(message_id)
            with store.db:
                store.db.execute("UPDATE deliveries SET payload_json=?,message_id=?,updated_at=? WHERE id=? AND user_id=?", (json.dumps(payload), message_id, now(), delivery["id"], user_id))
                store.db.execute("INSERT INTO worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat", (time.time(),))
                for job in message["jobs"]:
                    store.db.execute("INSERT INTO notified_jobs VALUES (?,?,?,?,?) ON CONFLICT(user_id,job_id) DO UPDATE SET signature=excluded.signature,match=excluded.match,updated_at=excluded.updated_at", (user_id, job["id"], job["signature"], job["match"], now()))
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        state = "uncertain"
    finally:
        if owned:
            client.close()
    with store.db:
        store.db.execute("UPDATE deliveries SET status=?,message_id=?,updated_at=? WHERE id=? AND user_id=?", (state, message_id, now(), delivery["id"], user_id))
