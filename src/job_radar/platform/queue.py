"""Account-owned, offline evaluation planning. Queue priority is not a fit rating."""
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from job_radar.platform.evaluation import rule_assessment, key_builder
from job_radar.platform.models import Assessment, score
from job_radar.platform.job_states import AUTOMATICALLY_DEFERRED_STATES
from job_radar.platform import discovery, attempts

QUEUE_REASONS = {"billing_uncertain": "AI cost unconfirmed · confirm retry on the vacancy", "attempt_limit": "AI attempt limit reached · confirm retry on the vacancy", "retry_cooldown": "AI retry cooldown · up to 24 hours", "age_limit": "Beyond your automatic age limit", "source_closed": "Source reports this vacancy closed",
                 "ignore": "Ignored by you", "applied": "Already applied",
                 "dismissed": "Dismissed by you", "snoozed": "Snoozed by you"}  # Old run snapshots only.


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def queue_metadata(job, settings, at=None, explicit=False):
    at = at or datetime.now(UTC)
    posted = timestamp(job.get("posted_at"))
    observed = timestamp(job.get("first_seen_at"))
    # Discovery/updated/last-seen timestamps must never rejuvenate an old posting.
    basis = "posted_at" if posted and posted <= at else "first_seen_at"
    dated = posted if basis == "posted_at" else observed
    age = max(0, (at - dated).days) if dated else None
    state = job.get("state") or "new"
    closed = timestamp(job.get("closed_at"))
    reason = None
    if not explicit:
        if closed and closed <= at:
            reason = "source_closed"
        elif state in AUTOMATICALLY_DEFERRED_STATES:
            reason = state
        elif state != "want_to_apply" and age is not None and age > settings.queue_max_age_days:
            reason = "age_limit"
    return {"age_days": age, "age_basis": basis if dated else "unknown", "deferred": reason,
            "lane": "want_to_apply" if state == "want_to_apply" else "fresh" if age is not None and age <= settings.queue_fresh_days else "backlog"}


@dataclass
class QueueItem:
    job: dict
    sources: list
    key: str
    assessment: Assessment
    cached: bool
    complete: bool
    queue: dict
    priority: float


@dataclass
class QueuePlan:
    items: list[QueueItem]
    selected: list[QueueItem]

    @property
    def pending(self):
        return sum(not item.complete and not item.queue["deferred"] for item in self.items)

    @property
    def deferred(self):
        return sum(not item.complete and bool(item.queue["deferred"]) for item in self.items)


def plan_queue(store, user_id, settings, target_job_id=None, run_id=None, at=None, *, inputs=None, baselines=None):
    """Use only current owned caches, rules and user corrections; make no paid calls."""
    at = at or datetime.now(UTC)
    if inputs is not None and inputs.owner != user_id:
        raise ValueError('Workspace owner mismatch')
    items = []
    baseline = baselines.bind(user_id, settings) if baselines is not None else lambda job: rule_assessment(job, settings)
    final_key, screen_key = key_builder(settings), key_builder(settings, screening=True)
    personal = settings.searches is not None and target_job_id is None
    rows = store.db.execute("""SELECT j.*,u.state,u.overrides_json FROM jobs j
        LEFT JOIN user_jobs u ON u.job_id=j.id AND u.user_id=?
        WHERE (? IS NULL OR j.id=?) """ + ('AND '+discovery.scope() if personal else '')+
        ' ORDER BY j.first_seen_at DESC,j.id DESC',
        (user_id,target_job_id,target_job_id,*((user_id,)*3 if personal else ())))
    for row in rows:
        job = dict(row)
        sources = inputs.sources(job, inputs.company(job)) if inputs is not None else store.company_sources(user_id, job["company"], job["id"])
        key = final_key(job, sources)
        screen = screen_key(job, sources) if settings.screening == 'jev' else None
        cached = (inputs.results.get((job['id'],key)),) if inputs is not None and (job['id'],key) in inputs.cached else None
        if inputs is None:
            cached = store.db.execute("SELECT result_json FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?", (user_id, job["id"], key)).fetchone()
        screened = None
        if not cached and settings.screening == "jev":
            screened = (inputs.results.get((job['id'],screen)),) if inputs is not None and (job['id'],screen) in inputs.cached else None
            if inputs is None:
                screened = store.db.execute("SELECT result_json FROM evaluations WHERE user_id=? AND job_id=? AND evaluation_key=?", (user_id, job["id"], screen)).fetchone()
        assessment = Assessment.model_validate_json((cached or screened)[0]) if cached or screened else baseline(job)
        complete = bool(cached) and assessment.stage == "complete"
        meta = queue_metadata(job, settings, at, explicit=target_job_id is not None)
        if not complete and not meta['deferred']:
            meta['deferred']=attempts.pending_reason(store,user_id,job,settings,sources,run_id=run_id,at=at.timestamp(),inputs=inputs,final_key=key,screen_key=screen)
        overrides = json.loads(job["overrides_json"] or "{}")
        rank = score(assessment.model_dump(), settings, overrides)
        components = rank["components"]
        weight = sum(c["weight"] for c in components)
        # Provisional ratings can help order work even before enough coverage
        # exists to publish a match. Unknowns are a neutral prior, never zero fit.
        rating = sum(c["value"] * c["weight"] for c in components) / weight if weight else 5
        known_met = sum(overrides.get(f.criterion_id, f.value) == "met" for f in assessment.findings
                        if any(c.id == f.criterion_id and c.kind == "requirement" and c.enabled for c in settings.active_criteria()))
        priority = (rating + known_met) * (.25 if rank["unmet"] else 1) * 2 ** (-(meta["age_days"] or 0) / 30)
        items.append(QueueItem(job, sources, key, assessment, bool(cached), complete, meta, priority))

    def newest(item):
        dated = timestamp(item.job.get(item.queue["age_basis"]))
        return (min(dated, at).timestamp() if dated else 0, item.job["id"])

    available = [item for item in items if not item.complete and not item.queue["deferred"]]
    fresh = sorted((item for item in available if item.queue["lane"] == "fresh"), key=newest, reverse=True)
    backlog = sorted((item for item in available if item.queue["lane"] != "fresh"),
                     key=lambda item: (item.queue["lane"] == "want_to_apply", item.priority, newest(item)), reverse=True)
    # Carry the share across small/budget-limited runs using completed automatic
    # evaluations, rather than rounding a 20% slot down forever for max_jobs=1.
    offset = store.db.execute("""SELECT COALESCE(SUM(CAST(json_extract(progress_json,'$.evaluated') AS INTEGER)),0)
        FROM app_runs WHERE user_id=? AND target_job_id IS NULL AND mode IN ('evaluate','pipeline')
        AND ended_at IS NOT NULL AND id IS NOT ?""", (user_id, run_id)).fetchone()[0]
    selected = []
    for i in range(min(settings.max_jobs, len(available))):
        position = offset + i
        use_backlog = (position+1)*settings.queue_backlog_percent//100 > position*settings.queue_backlog_percent//100
        lane = backlog if use_backlog else fresh
        if not lane:
            lane = fresh if fresh else backlog
        selected.append(lane.pop(0))
    return QueuePlan(items, selected)
