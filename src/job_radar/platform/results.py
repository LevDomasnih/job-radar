import json
from job_radar.ingestion.normalize import freehire_apply_url, freehire_job_url
from job_radar.platform.locations import display_location
from job_radar.platform.models import score
from job_radar.platform.telegram import http_url
from job_radar.storage.repository import now


def safe_url(value):
    return http_url(value)


def posting_url(job):
    raw_original = job.get("original_url")
    if isinstance(raw_original, str) and raw_original.strip():
        return safe_url(raw_original.strip())
    raw_apply = job.get("apply_url")
    if isinstance(raw_apply, str) and raw_apply.strip():
        return safe_url(raw_apply.strip())
    direct_apply = bool(job.get("direct_apply"))
    raw_payload = job.get("raw_payload")
    if isinstance(raw_payload, str) and ('"apply_url"' in raw_payload or '"direct_apply"' in raw_payload):
        try:
            parsed_payload = json.loads(raw_payload)
        except ValueError:
            parsed_payload = None
        if isinstance(parsed_payload, dict):
            payload_apply = parsed_payload.get("apply_url")
            if isinstance(payload_apply, str) and payload_apply.strip():
                return safe_url(payload_apply.strip())
            if parsed_payload.get("direct_apply") is True:
                direct_apply = True
    if job.get("source") == "freehire":
        fallback = freehire_job_url(job.get("public_slug")) if direct_apply else freehire_apply_url(job.get("public_slug"))
        return safe_url(fallback)
    return None


def run_snapshot(job, assessment, ranking, pending=False, overrides=None, effective_overrides=None, settings=None):
    values = {f["criterion_id"]: f.get("value") for f in assessment["findings"]}
    overrides = overrides if overrides is not None else job.get('overrides', {})
    position_summary = assessment.get("position_summary") or assessment.get("summary", "")
    return {"id": job["id"], "signature": job["content_hash"], "title": job["title"], "company": job["company"],
            "location": display_location(job, settings=settings), "url": posting_url(job), "work_mode": values.get("work_mode"),
            "assessment": assessment, "summary": position_summary, "fit_summary": assessment.get("fit_summary", ""), "ranking": ranking, "match": ranking["match"],
            "review": ranking["status"] == "review", "pending": pending, "overrides": overrides,
            "effective_overrides": effective_overrides if effective_overrides is not None else job.get('effective_overrides', overrides)}


def record_result(store, user_id, run_id, job, assessment, settings, pending=False, error=None, queue=None):
    row = store.db.execute("SELECT overrides_json FROM user_jobs WHERE user_id=? AND job_id=?", (user_id, job["id"])).fetchone()
    raw = assessment.model_dump()
    overrides = json.loads(row[0]) if row else {}
    effective_overrides = overrides
    snapshot = run_snapshot(job, raw, score(raw, settings, effective_overrides), pending, overrides, effective_overrides, settings=settings)
    if error:
        snapshot["error"] = error
    if queue is not None:
        snapshot["queue"] = queue
    store.save_run_result(user_id, run_id, job["id"], snapshot)
    return snapshot


def save_evaluation(store, user_id, job, key, assessment, settings=None, run_id=None, config=None):
    with store.transaction():
        store.db.execute("""INSERT INTO evaluations (user_id,job_id,evaluation_key,input_hash,result_json,created_at,config_json,run_id) VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(user_id,job_id,evaluation_key) DO UPDATE SET result_json=excluded.result_json,created_at=excluded.created_at,
            config_json=excluded.config_json,run_id=COALESCE(evaluations.run_id,excluded.run_id)""",
                         (user_id, job["id"], key, job["content_hash"], assessment.model_dump_json(), now(), json.dumps(config if config is not None else settings.evaluation_config() if settings else {}), run_id))
