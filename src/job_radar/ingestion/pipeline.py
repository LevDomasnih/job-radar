import json
import logging
import uuid

from job_radar.config import build_params
from job_radar.api.client import CollectionCancelled
from job_radar.filtering.classifier import classify
from job_radar.ingestion.normalize import normalize
from job_radar.storage.repository import now

logger = logging.getLogger(__name__)


def ingest(repo, client, config, profile, search_id=None, discovery_country=None, cancelled=None, owner_id=None):
    def check():
        if cancelled and cancelled():raise CollectionCancelled
    selected = [s for s in config.searches if search_id is None or s.id == search_id]
    if not selected:
        raise ValueError(f"unknown search: {search_id}")
    batch_id = str(uuid.uuid4())
    summaries = []
    for search in selected:
        if cancelled and cancelled():break
        run_id = str(uuid.uuid4())
        repo.search(search)
        if owner_id:
            repo.db.execute('UPDATE searches SET owner_id=? WHERE id=?',(owner_id,search.id))
        repo.db.execute("""INSERT INTO ingestion_runs
            (id,batch_id,search_id,config_json,started_at,status) VALUES (?,?,?,?,?,'running')""",
                        (run_id, batch_id, search.id, json.dumps({"search": search.model_dump(), "settings": config.model_dump(exclude={"searches"}), "discovery_country": discovery_country or profile.country}), now()))
        repo.db.commit()
        start_requests = client.requests
        counts = {"new": 0, "updated": 0, "duplicate": 0, "retrieved": 0}
        errors, status = [], "complete"
        try:
            budget = search.max_records or config.max_records_per_search
            # Reserve a share for each synonym query rather than letting the first exhaust the budget.
            for index, query in enumerate(search.queries):
                check()
                quota = budget // len(search.queries) + (index < budget % len(search.queries))
                if not quota:
                    continue
                params = build_params(search, config, query, country=discovery_country or profile.country)
                for page, raw, request in client.pages(params, page_size=config.page_size, max_records=quota):
                    check()
                    page_counts = {"new": 0, "updated": 0, "duplicate": 0, "retrieved": 0}
                    with repo.db:
                        for job, payload in zip(page.data, raw["data"], strict=True):
                            row = normalize(job, payload)
                            job_id, outcome = repo.upsert(row, search.id)
                            if owner_id:
                                repo.db.execute('INSERT OR IGNORE INTO user_discoveries VALUES (?,?,?)',(owner_id,job_id,now()))
                            repo.save_classification(job_id, classify(row, profile))
                            page_counts[outcome] += 1
                            page_counts["retrieved"] += 1
                        repo.db.execute("INSERT INTO ingestion_pages (run_id,params_json,meta_json,record_count,fetched_at) VALUES (?,?,?,?,?)",
                                        (run_id, json.dumps(request), json.dumps(raw["meta"]), len(page.data), now()))
                    for key in counts:
                        counts[key] += page_counts[key]
                    check()
        except CollectionCancelled:
            status='cancelled'
        except Exception as exc:
            status = "failed"
            # APIError messages are intentionally sanitized; validation failures do not dump payloads.
            message = str(exc) if type(exc).__name__ == "APIError" else type(exc).__name__
            errors.append(message)
            logger.error("search=%s run=%s error=%s", search.id, run_id, message)
        finally:
            requests = client.requests - start_requests
            repo.db.execute("""UPDATE ingestion_runs SET ended_at=?,status=?,api_requests=?,records_retrieved=?,
                new_records=?,updated_records=?,duplicate_records=?,errors=? WHERE id=?""",
                            (now(), status, requests, counts["retrieved"], counts["new"], counts["updated"], counts["duplicate"], json.dumps(errors), run_id))
            repo.db.commit()
        summary = dict(search=search.id, run_id=run_id, batch_id=batch_id, status=status, api_requests=requests, **counts, errors=errors)
        summaries.append(summary)
        logger.info("search=%s status=%s retrieved=%d new=%d updated=%d duplicates=%d",
                    search.id, status, counts["retrieved"], counts["new"], counts["updated"], counts["duplicate"])
        if status=='cancelled':break
    return summaries
