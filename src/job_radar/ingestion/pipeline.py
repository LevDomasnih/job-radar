import json
import logging
import uuid

from job_radar.config import build_params
from job_radar.api.client import CollectionCancelled, APIError
from job_radar.filtering.classifier import classify
from job_radar.ingestion.normalize import normalize
from job_radar.storage.repository import now
from job_radar.platform.models import fingerprint

logger = logging.getLogger(__name__)


def ingest(repo, client, config, profile, search_id=None, discovery_country=None, cancelled=None, owner_id=None, cursor_owner=None, app_run_id=None, *, classify_jobs=True):
    def check():
        if cancelled and cancelled():raise CollectionCancelled
    selected = [s for s in config.searches if search_id is None or s.id == search_id]
    if not selected and search_id is not None:
        raise ValueError(f"unknown search: {search_id}")
    batch_id = str(uuid.uuid4())
    summaries = []
    batch_seen = set()
    for search in selected:
        if cancelled and cancelled():break
        run_id = str(uuid.uuid4())
        with repo.transaction():
            repo.search(search)
            if owner_id:
                repo.db.execute('UPDATE searches SET owner_id=? WHERE id=?',(owner_id,search.id))
            repo.db.execute("""INSERT INTO ingestion_runs
                (id,batch_id,search_id,config_json,started_at,status) VALUES (?,?,?,?,?,'running')""",
                            (run_id, batch_id, search.id, json.dumps({"search": search.model_dump(), "settings": config.model_dump(exclude={"searches"}), "discovery_country": discovery_country or profile.country}), now()))
            if app_run_id:
                repo.db.execute('UPDATE ingestion_runs SET app_run_id=? WHERE id=?',(app_run_id,run_id))
        start_requests = client.requests
        counts = {"new": 0, "updated": 0, "duplicate": 0, "retrieved": 0}
        errors, status, coverage = [], "complete", []
        stop = False
        try:
            budget = search.max_records or config.max_records_per_search
            owner = cursor_owner or owner_id
            rotation_key = 'rotation:'+fingerprint([build_params(search,config,q,country=discovery_country or profile.country) for q in search.queries])
            rotation = repo.db.execute('SELECT turn FROM discovery_cursors WHERE user_id=? AND query_key=?',(owner,rotation_key)).fetchone() if owner and budget<len(search.queries) else None
            rotation_start = rotation[0]%len(search.queries) if rotation else 0
            # Reserve a share for each synonym query rather than letting the first exhaust the budget.
            for index, query in enumerate(search.queries):
                check()
                quota = budget // len(search.queries) + ((index-rotation_start)%len(search.queries) < budget % len(search.queries))
                if not quota:
                    continue
                params = build_params(search, config, query, country=discovery_country or profile.country)
                query_key = fingerprint(params)
                owner = cursor_owner or owner_id
                cursor = repo.db.execute('SELECT * FROM discovery_cursors WHERE user_id=? AND query_key=?', (owner,query_key)).fetchone() if owner else None
                fresh_quota = max(1,quota*3//5) if quota>1 else 1
                refresh_size = fresh_quota
                back_quota = quota-fresh_quota
                next_offset = cursor['next_offset'] if cursor else fresh_quota
                turn = cursor['turn'] if cursor else 0
                if owner and quota==1 and cursor and turn%2:
                    fresh_quota,back_quota = 0,1
                windows = [('newest',0,fresh_quota)]
                if owner and back_quota:
                    windows.append(('backfill',max(fresh_quota,next_offset-min(2,back_quota//4)),back_quota))
                elif not owner:
                    windows = [('newest',0,quota)]  # Preserve legacy CLI paging.
                detail = {'query':index+1,'cap_reached':False,'next_offset':next_offset,'new':0,'updated':0,'duplicate':0,'retrieved':0,
                    'distinct_retrieved':0,'additional_in_run':0,'overlap_in_run':0,'rejected':0}
                earlier_queries, query_seen = set(batch_seen), set()
                coverage.append(detail)
                total = None
                for lane,offset,limit in windows:
                    if not limit or total is not None and lane=='backfill' and offset>=total:continue
                    if offset>=10000:offset=fresh_quota
                    args = {'page_size':config.page_size,'max_records':limit}
                    if offset:args['start_offset']=offset
                    for page, raw, request in client.pages(params, **args):
                        check()
                        page_counts = {k:0 for k in counts}
                        total = page.meta.total
                        end = request['offset']+page.source_count
                        exhausted = not page.source_count or page.source_count<request['limit'] or end>=min(page.meta.total,10000)
                        if lane=='newest' and next_offset>=min(total,10000):next_offset=refresh_size
                        if lane=='backfill' or not cursor:
                            next_offset = refresh_size if exhausted else end
                        detail.update(total=page.meta.total,cap_reached=page.meta.total>quota,
                                      query_bound_reached=page.meta.total>10000,next_offset=next_offset)
                        with repo.transaction():
                            page_ids = set()
                            for job, payload in zip(page.data, raw['data'], strict=True):
                                row = normalize(job, payload)
                                job_id, outcome = repo.upsert(row, search.id)
                                page_ids.add(job_id)
                                if owner_id:
                                    repo.db.execute('INSERT OR IGNORE INTO user_discoveries VALUES (?,?,?)',(owner_id,job_id,now()))
                                if classify_jobs:
                                    repo.save_classification(job_id, classify(row, profile))
                                page_counts[outcome] += 1
                                page_counts['retrieved'] += 1
                            repo.db.execute('INSERT INTO ingestion_pages (run_id,params_json,meta_json,record_count,fetched_at) VALUES (?,?,?,?,?)',
                                            (run_id, json.dumps(request), json.dumps(raw['meta']), page.source_count, now()))
                            if owner:
                                repo.db.execute('''INSERT INTO discovery_cursors VALUES (?,?,?,?,?)
                                    ON CONFLICT(user_id,query_key) DO UPDATE SET next_offset=excluded.next_offset,turn=excluded.turn,updated_at=excluded.updated_at''',
                                    (owner,query_key,min(10000,next_offset),turn+1,now()))
                            if owner and budget<len(search.queries):
                                repo.db.execute("""INSERT INTO discovery_cursors VALUES (?,?,0,?,?)
                                    ON CONFLICT(user_id,query_key) DO UPDATE SET turn=excluded.turn,updated_at=excluded.updated_at""",
                                    (owner,rotation_key,rotation_start+budget,now()))
                            distinct_ids = page_ids-query_seen
                            page_detail = detail | {k:detail[k]+page_counts[k] for k in counts}
                            page_detail.update(distinct_retrieved=detail['distinct_retrieved']+len(distinct_ids),
                                additional_in_run=detail['additional_in_run']+len(distinct_ids-earlier_queries),
                                overlap_in_run=detail['overlap_in_run']+len(distinct_ids & earlier_queries),
                                rejected=detail['rejected']+len(page.rejected_records))
                            repo.db.execute('UPDATE ingestion_runs SET coverage_json=? WHERE id=?',(json.dumps(coverage[:-1]+[page_detail]),run_id))
                        detail.update(page_detail)
                        query_seen.update(page_ids)
                        batch_seen.update(page_ids)
                        for key in counts:counts[key]+=page_counts[key]
                        if page.rejected_records:
                            status = 'partial'
                            if not errors:errors.append('record_schema: Invalid vacancy records were skipped; valid positions were retained.')
                        check()
        except CollectionCancelled:
            status='cancelled'
        except APIError as exc:
            status='failed'
            errors.append(str(exc))
            stop = exc.code in {'transport_error','deadline','retry_later'} or exc.status in {401,403,429,500,502,503,504}
        except Exception as exc:
            status = "failed"
            # APIError messages are intentionally sanitized; validation failures do not dump payloads.
            message = str(exc) if type(exc).__name__ == "APIError" else type(exc).__name__
            errors.append(message)
            logger.error("search=%s run=%s error=%s", search.id, run_id, message)
        finally:
            requests = client.requests - start_requests
            with repo.transaction():
                repo.db.execute("""UPDATE ingestion_runs SET ended_at=?,status=?,api_requests=?,records_retrieved=?,
                    new_records=?,updated_records=?,duplicate_records=?,errors=? WHERE id=?""",
                                (now(), status, requests, counts["retrieved"], counts["new"], counts["updated"], counts["duplicate"], json.dumps(errors), run_id))
        summary = dict(search=search.id, run_id=run_id, batch_id=batch_id, status=status, api_requests=requests, **counts, errors=errors, coverage=coverage)
        summaries.append(summary)
        logger.info("search=%s status=%s retrieved=%d new=%d updated=%d duplicates=%d",
                    search.id, status, counts["retrieved"], counts["new"], counts["updated"], counts["duplicate"])
        if status=='cancelled' or stop:break
    return summaries
