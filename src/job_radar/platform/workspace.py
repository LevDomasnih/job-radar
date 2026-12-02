"""Request-local batched inputs and bounded owner-scoped prepared reads.

Every view reuse is checked against current owner-scoped database inputs.
Queue age and billing barriers are refreshed on every read. No HTML, credentials
or authorization decisions are cached.
"""
import json
import threading
from collections import OrderedDict, defaultdict

from job_radar.platform.evaluation import rule_assessment
from job_radar.platform.models import Assessment, fingerprint


class Baselines:
    def __init__(self, max_entries=4096, max_bytes=32 * 1024 * 1024):
        self.entries = OrderedDict()
        self.max_entries, self.max_bytes, self.size = max_entries, max_bytes, 0
        self.lock = threading.Lock()

    def bind(self, owner, settings, load=None, *, payload=False):
        settings = settings.model_copy(deep=True)
        config = fingerprint(settings.evaluation_config())

        def assess(job):
            # Ingestion hashes every material baseline input.
            fields = {k: job.get(k) for k in ('content_hash', 'title', 'location', 'countries', 'work_mode', 'employment_type',
                'closed_at', 'company_type', 'salary_min', 'salary_max', 'salary_currency', 'salary_period', 'salary_kind')}
            key = (owner, job['id'], config, fingerprint(fields))
            with self.lock:
                value = self.entries.pop(key, None)
                if value is not None: self.entries[key] = value
            if value is None:
                # A slow miss must not lock out another owner's warm reads.
                source = load(job['id']) if 'description' not in job and load else job
                value = rule_assessment(source, settings).model_dump_json().encode()
                if len(value) <= self.max_bytes:
                    with self.lock:
                        previous = self.entries.pop(key, None)
                        if previous is not None: self.size -= len(previous)
                        self.entries[key] = value; self.size += len(value)
                        while len(self.entries) > self.max_entries or self.size > self.max_bytes:
                            self.size -= len(self.entries.popitem(last=False)[1])
            # Callers never receive a shared mutable assessment.
            return json.loads(value) if payload else Assessment.model_validate_json(value)
        return assess

    def view(self, owner, signature):
        with self.lock:
            key = (owner, None, signature)
            value = self.entries.pop(key, None)
            if value is not None: self.entries[key] = value
        return json.loads(value) if value is not None else None

    def remember(self, owner, signature, items, retry_keys):
        value = json.dumps({'items':items,'retry_keys':retry_keys},ensure_ascii=False).encode()
        if len(value) > self.max_bytes: return
        with self.lock:
            key = (owner, None, signature)
            previous = self.entries.pop(key, None)
            if previous is not None: self.size -= len(previous)
            self.entries[key] = value; self.size += len(value)
            while len(self.entries) > self.max_entries or self.size > self.max_bytes:
                self.size -= len(self.entries.popitem(last=False)[1])

    def clear_owner(self, owner):
        with self.lock:
            for key in list(self.entries):
                if key[0] == owner: self.size -= len(self.entries.pop(key))


def _config_fingerprint(raw):
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return fingerprint(parsed) if isinstance(parsed, dict) else None


def is_final_evaluation(result_json):
    if not result_json:
        return False
    try:
        return json.loads(result_json).get('stage') != 'screened'
    except (TypeError, ValueError):
        return False


def resolve_evaluation(rows, content_hash, final_key, config_fp):
    """Resolve the newest completed evaluation, treating evaluator-version bumps as transparent."""
    exact = None
    transparent = None
    latest_final = None
    for row in rows:
        if not is_final_evaluation(row.get('result_json')):
            continue
        if latest_final is None:
            latest_final = row
        if row['evaluation_key'] == final_key:
            exact = row
            break
        if transparent is None and row.get('input_hash') == content_hash and _config_fingerprint(row.get('config_json')) == config_fp:
            transparent = row
    if exact is not None:
        return {'row': exact, 'exact': True, 'old_settings': False, 'posting_updated': False}
    if transparent is not None:
        return {'row': transparent, 'exact': False, 'old_settings': False, 'posting_updated': False}
    if latest_final is not None:
        return {
            'row': latest_final,
            'exact': False,
            'old_settings': _config_fingerprint(latest_final.get('config_json')) != config_fp,
            'posting_updated': latest_final.get('input_hash') != content_hash,
        }
    return {'row': None, 'exact': False, 'old_settings': False, 'posting_updated': False}


class Inputs:
    """One owner's current inputs, discarded at the end of the read operation."""
    def __init__(self, store, owner, *, target_job_id=None):
        from job_radar.platform.discovery import owned_jobs_cte
        self.owner = owner
        if target_job_id is not None:
            self.companies = {
                r['id']: dict(r)
                for r in store.db.execute(
                    'SELECT DISTINCT c.* FROM jobs j JOIN companies c ON c.source_name=j.company WHERE j.id=?',
                    (target_job_id,),
                )
            }
            attempt_rows = store.db.execute(
                '''SELECT a.job_id,a.stage,a.semantic_key,a.created_at,l.charged_usd,l.diagnostics_json
                FROM ai_attempts a JOIN usage_ledger l ON l.id=a.ledger_id AND l.user_id=a.user_id
                WHERE a.user_id=? AND a.job_id=? ORDER BY a.ledger_id DESC''',
                (owner, target_job_id),
            )
            evaluations = [
                dict(r)
                for r in store.db.execute(
                    'SELECT id,job_id,evaluation_key,input_hash,result_json,config_json,created_at FROM evaluations WHERE user_id=? AND job_id=? ORDER BY created_at DESC,id DESC',
                    (owner, target_job_id),
                )
            ]
        else:
            self.companies = {
                r['id']: dict(r)
                for r in store.db.execute(
                    owned_jobs_cte() + 'SELECT DISTINCT c.* FROM owned_jobs oj JOIN jobs j ON j.id=oj.job_id JOIN companies c ON c.source_name=j.company',
                    (owner,) * 6,
                )
            }
            attempt_rows = store.db.execute(
                '''SELECT a.job_id,a.stage,a.semantic_key,a.created_at,l.charged_usd,l.diagnostics_json
                FROM ai_attempts a JOIN usage_ledger l ON l.id=a.ledger_id AND l.user_id=a.user_id
                WHERE a.user_id=? ORDER BY a.ledger_id DESC''',
                (owner,),
            )
            evaluations = [
                dict(r)
                for r in store.db.execute(
                    'SELECT id,job_id,evaluation_key,input_hash,result_json,config_json,created_at FROM evaluations WHERE user_id=? ORDER BY created_at DESC,id DESC',
                    (owner,),
                )
            ]
        self.names = {r['source_name']: r['id'] for r in self.companies.values()}
        self.attempts = defaultdict(list)
        for r in attempt_rows:
            self.attempts[(r['job_id'], r['stage'], r['semantic_key'])].append(dict(r))
        self.results = {(r['job_id'],r['evaluation_key']):r['result_json'] for r in evaluations}
        self.evaluated_at = {(r['job_id'],r['evaluation_key']):r['created_at'] for r in evaluations}
        self.cached = set(self.results)
        self.evaluations_by_job = defaultdict(list)
        for r in evaluations:
            self.evaluations_by_job[r['job_id']].append(r)

    def signature(self, settings, rows, applications):
        # Actual row values catch edits/deletes/in-place assessment updates;
        # no TTL, MAX(timestamp), worker heartbeat or session-write heuristic.
        return fingerprint([settings.model_dump(),[list(r.values()) for r in rows],applications,
            self.companies, sorted(self.attempts.items()), sorted(self.results.items()), sorted(self.evaluated_at.items())])

    def company(self, job):
        return self.companies.get(self.names.get(job['company']))
