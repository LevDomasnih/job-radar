import json
import sqlite3
import time
from job_radar.api.client import FreehireClient, CollectionCancelled
from job_radar.platform.evaluation import BudgetReached, Evaluator, JobAssessmentError, ProviderError, context, screening_key, screening_config, key_builder
from job_radar.platform.models import Assessment, Settings, brief_required, score
from job_radar.platform.providers import OPENROUTER_MODELS
from job_radar.platform.queue import plan_queue, queue_metadata
from job_radar.platform.job_states import review_stop_reason, ReviewStopped
from job_radar.platform.compensation import BENEFIT_INSTRUCTIONS
from job_radar.platform.cv_contract import CVError
from job_radar.platform import email_digests, discovery, run_alerts
from job_radar.storage.repository import now
from job_radar.platform.results import record_result, save_evaluation
from job_radar.platform.notifications import notify, send_delivery


def estimate_work(store, user_id, settings, *, baselines=None):
    """Offline planning estimate; the exact atomic reservation still happens before each call."""
    from job_radar.platform.workspace import Inputs
    inputs = Inputs(store, user_id) if baselines is not None else None
    plan, estimate = plan_queue(store, user_id, settings, inputs=inputs, baselines=baselines), 0.0
    criteria_size = len(json.dumps(settings.evaluation_config()["criteria"]).encode())
    screen_key = key_builder(settings, screening=True)
    for item in plan.selected:
        job = item.job
        state = context(job, settings)
        size = len(json.dumps(state).encode()) + criteria_size + 16000 + (settings.cv_context.text_bytes if settings.cv_context else 0)
        screened = ((job['id'],screen_key(job)) in inputs.cached if inputs is not None else store.db.execute("SELECT 1 FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?", (user_id, job["id"], screen_key(job))).fetchone()) if settings.screening == "jev" else None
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
        with store.transaction():
            store.db.execute("UPDATE app_runs SET status='cancelled',ended_at=?,error=? WHERE id=? AND user_id=?",
                             (now(), "This run mode has been retired; no request was made.", run_id, user_id))
        return "cancelled"
    settings = Settings.model_validate_json(run["settings_json"])
    progress = {"collected": 0, "new": 0, "updated": 0, "evaluated": 0, "cached": 0, "excluded": 0, "pending": 0, "deferred": 0, "failed": 0}
    from job_radar.platform.deadlines import RUN_SECONDS
    deadline=time.monotonic()+RUN_SECONDS
    status, error, failure_code = "complete", None, None
    evaluator = Evaluator(store, vault, user_id, run_id, settings, client=client)
    evaluator.deadline=deadline
    def check_deadline():
        if time.monotonic()>=deadline:raise ProviderError("Run time limit reached; completed work is retained.")
    def cancelled():
        row=store.db.execute('SELECT r.status,u.active,u.approval_status FROM app_runs r JOIN users u ON u.id=r.user_id WHERE r.id=? AND r.user_id=?',(run_id,user_id)).fetchone()
        return not row or row['status'] in {'cancel_requested','cancelled','interrupted'} or not row['active'] or row['approval_status']!='approved'
    try:
        if cancelled():raise CollectionCancelled
        if run["mode"] in {"collect", "pipeline"}:
            if not store.search_initialized(user_id):
                raise ProviderError(discovery.SEARCH_REQUIRED)
            token = store.secret(user_id, "freehire", vault)
            with FreehireClient(interval=1.0, token=token, use_environment_token=False,cancelled=cancelled,deadline=deadline,
                                checkpoint=lambda: store.progress(run_id, progress)) as source:
                results = discovery.collect(store,source,settings,user_id,cancelled,run_id=run_id)
            progress.update(collected=sum(r["retrieved"] for r in results), new=sum(r["new"] for r in results), updated=sum(r["updated"] for r in results))
            if cancelled() or any(r['status']=='cancelled' for r in results):raise CollectionCancelled
            if any(r["status"] != "complete" for r in results):
                status, error = "partial", "Some collection segments failed; available jobs were retained."
                failure_code = 'collection_error'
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
                job, key, cached = item.job, item.key, item.cached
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
                live = store.job_review_state(user_id,job['id'])
                item.queue = queue_metadata(job | live, settings, explicit=run["target_job_id"] is not None) | {"selected": True}
                if item.queue["deferred"]:
                    record_result(store, user_id, run_id, job, result, settings, pending=True, queue=item.queue)
                    progress["pending"] -= 1
                    progress["deferred"] += 1
                    store.progress(run_id, progress)
                    continue
                try:
                    evaluator.job_attempt=(job["id"], {"jev":screening_key(job,settings),"text":key})
                    from job_radar.platform.cv import text as cv_text
                    state = context(job, settings, cv_text=cv_text(settings, vault, user_id))
                    if not cached and settings.screening == "jev":
                        stage_key = screening_key(job, settings)
                        screened = store.db.execute("SELECT result_json FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?", (user_id, job["id"], stage_key)).fetchone()
                        result = Assessment.model_validate_json(screened[0]) if screened else evaluator.jev(state)
                        if not screened:
                            save_evaluation(store, user_id, job, stage_key, result, settings, run_id, config=screening_config(settings))
                        save_evaluation(store, user_id, job, key, result, settings, run_id)
                    row = store.job_review_state(user_id,job['id'])
                    # A decision made during screening stops the separate paid brief.
                    # Keep the accepted screening result and its reported charges.
                    if review_stop_reason(row):
                        item.queue=queue_metadata(job|row,settings)|{'selected':True}
                        record_result(store,user_id,run_id,job,result,settings,pending=True,queue=item.queue)
                        progress['pending']-=1
                        progress['deferred']+=1
                        store.progress(run_id,progress)
                        continue
                    overrides = json.loads(row['overrides_json']) if row else {}
                    if settings.screening == "llm":
                        result = evaluator.text(state)
                    elif brief_required(result.model_dump(), settings, overrides):
                        result = evaluator.text(state, result)
                    elif settings.summaries:
                        result.stage = 'brief_skipped'
                        rank = score(result.model_dump(), settings, overrides)
                        result.summary = 'Review required: ' + ', '.join(rank['unmet']) + '. The paid brief was skipped because a requirement is unmet.'
                    else:
                        result.stage = 'complete'
                    save_evaluation(store, user_id, job, key, result, settings, run_id)
                    snapshot = record_result(store, user_id, run_id, job, result, settings, queue=item.queue)
                    progress["evaluated"] += 1
                    progress["pending"] -= 1
                    progress["excluded"] += snapshot['ranking']['status'] == 'excluded'
                    consecutive_job_errors = 0
                except ReviewStopped as exc:
                    item.queue=queue_metadata(job|store.job_review_state(user_id,job['id']),settings)|{'selected':True,'deferred':exc.reason}
                    record_result(store,user_id,run_id,job,result,settings,pending=True,queue=item.queue)
                    progress['pending']-=1
                    progress['deferred']+=1
                except BudgetReached as exc:
                    record_result(store, user_id, run_id, job, result, settings, pending=True, queue=item.queue)
                    status, error = "partial", str(exc)
                    break
                except JobAssessmentError as exc:
                    failure_code = 'assessment_error'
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
                    failure_code = exc.code if isinstance(exc, ProviderError) else 'cv_error'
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
        failure_code = exc.code
    except CollectionCancelled:
        status,error='cancelled',None
    except Exception as exc:
        # Error types only: third-party exceptions can contain credentials and request URLs.
        status, error = "failed", f"Run stopped ({type(exc).__name__}). Check settings and service health."
        failure_code = 'run_error'
    finally:
        evaluator.close()
        if cancelled():status,error='cancelled',None
        bot_requested=bool(store.db.execute('SELECT 1 FROM telegram_command_updates WHERE user_id=? AND run_id=?',(user_id,run_id)).fetchone())
        if failure_code and status != 'cancelled':
            progress['failure_code'] = failure_code
        if settings.telegram_enabled and (store.settings(user_id).telegram_enabled or bot_requested) and not run.get('retry_delivery_id') and (run['mode']!='collect' or failure_code) and status!='cancelled':
            try:
                delivery=notify(store,vault,user_id,run_id,settings,progress,status,telegram_client)
                if delivery and delivery['status']!='sent':
                    if status=='complete':status='partial'
                    delivery_code = json.loads(delivery['payload_json']).get('failure_code', 'telegram_error')
                    failure_code = failure_code or delivery_code
                    if delivery_code in run_alerts.MESSAGES:
                        error=(error+' ' if error else '')+run_alerts.message(delivery_code)
                    error=(error+' ' if error else '')+'Telegram delivery did not finish. Review its status before retrying in Runs & delivery.'
            except Exception:
                if status=='complete':status='partial'
                failure_code = failure_code or 'telegram_error'
                error=(error+' ' if error else '')+'Telegram delivery could not finish. Review its status in Runs & delivery.'
        with store.transaction():
            if cancelled():status,error='cancelled',None
            if failure_code and status != 'cancelled':
                progress['failure_code'] = failure_code
            else:
                progress.pop('failure_code', None)
            if settings.email_enabled and not run.get('retry_delivery_id') and (run['mode']!='collect' or failure_code) and status!='cancelled':
                store.db.execute('SAVEPOINT email_digest')
                try:
                    email_digests.enqueue(store,user_id,run_id,settings,progress,status)
                    store.db.execute('RELEASE email_digest')
                except (ValueError,TypeError,KeyError,sqlite3.Error):
                    store.db.execute('ROLLBACK TO email_digest')
                    store.db.execute('RELEASE email_digest')
                    if status=='complete':status='partial'
                    progress['failure_code'] = failure_code or 'email_error'
                    error=(error+' ' if error else '')+'Email digest could not be queued. Results are retained.'
            store.db.execute("UPDATE app_runs SET status=?,ended_at=?,heartbeat=?,progress_json=?,error=? WHERE id=?", (status, now(), time.time(), json.dumps(progress), error, run_id))
    return status
