"""Request-local batched inputs and bounded owner-scoped prepared reads.

Every view reuse is checked against current owner-scoped database inputs.
Queue age and billing barriers are refreshed on every read. No HTML, credentials
or authorization decisions are cached.
"""
import json
import threading
from collections import OrderedDict, defaultdict

from job_radar.platform import companies
from job_radar.platform.evaluation import rule_assessment
from job_radar.platform.models import Assessment, fingerprint
from job_radar.storage.repository import now


class Baselines:
    def __init__(self, max_entries=4096, max_bytes=32 * 1024 * 1024):
        self.entries = OrderedDict()
        self.max_entries, self.max_bytes, self.size = max_entries, max_bytes, 0
        self.lock = threading.Lock()

    def bind(self, owner, settings, load=None, *, payload=False):
        settings = settings.model_copy(deep=True)
        config = fingerprint(settings.evaluation_config())

        def assess(job):
            # Include normalized inputs and the ingestion content hash, plus
            # relocation metadata that lies outside the normalized hash.
            fields = {k: job.get(k) for k in ('content_hash', 'title', 'location', 'countries', 'work_mode', 'employment_type',
                'closed_at', 'company_type', 'salary_min', 'salary_max', 'salary_currency', 'salary_period', 'salary_kind')}
            # Ingestion hashes every normalized material field. Raw relocation
            # is the classifier's only additional raw-payload dependency.
            fields['relocation'] = job['_relocation'] if '_relocation' in job else (json.loads(job.get('raw_payload') or '{}').get('enrichment') or {}).get('relocation')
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


class Inputs:
    """One owner's current inputs, discarded at the end of the read operation."""
    def __init__(self, store, owner):
        self.store, self.owner, self.at = store, owner, now()
        self.companies = {r['id']: dict(r) for r in store.db.execute('SELECT * FROM companies')}
        self.names = {r['source_name']: r['id'] for r in self.companies.values()}
        self.aliases = dict(store.db.execute('SELECT source_name,company_id FROM company_aliases'))
        self.links = {r['job_id']: dict(r) for r in store.db.execute('SELECT * FROM company_job_links WHERE user_id=?', (owner,))}
        self.marks = {r['company_id']: dict(r) for r in store.db.execute('SELECT * FROM company_marks WHERE user_id=?', (owner,))}
        self.observations = defaultdict(list)
        for r in store.db.execute('SELECT * FROM company_observations WHERE owner_id=? AND active=1 ORDER BY observed_at DESC,id DESC', (owner,)):
            self.observations[r['company_id']].append(dict(r) | {'stale': r['expires_at'] <= self.at, 'public': False})
        self.products, self.active_products, self.versions = {}, defaultdict(list), {}
        for r in store.db.execute('SELECT * FROM company_products WHERE owner_id IS NULL OR owner_id=? ORDER BY name,id', (owner,)):
            item = dict(r) | {'labels': json.loads(r['labels_json']), 'stale': r['expires_at'] <= self.at, 'public': r['owner_id'] is None}
            self.products[r['id']] = item
            if r['active']:
                self.active_products[r['company_id']].append(item)
                group = (r['company_id'], r['owner_id'], r['name'])
                self.versions[group] = max(self.versions.get(group, 0), r['id'])
        self.private = defaultdict(list)
        for r in store.db.execute('SELECT id,company,text,source_url,observed_at FROM company_evidence WHERE user_id=? ORDER BY id', (owner,)):
            item = dict(r); del item['company']
            self.private[r['company']].append(item)
        self.attempts = defaultdict(list)
        for r in store.db.execute('''SELECT a.job_id,a.stage,a.semantic_key,a.created_at,l.charged_usd
            FROM ai_attempts a JOIN usage_ledger l ON l.id=a.ledger_id AND l.user_id=a.user_id
            WHERE a.user_id=? ORDER BY a.ledger_id DESC''', (owner,)):
            self.attempts[(r['job_id'], r['stage'], r['semantic_key'])].append(dict(r))
        self.results = {(r['job_id'],r['evaluation_key']):r['result_json'] for r in store.db.execute(
            'SELECT job_id,evaluation_key,result_json FROM evaluations WHERE user_id=?', (owner,))}
        self.cached = set(self.results)
        self.legacy = defaultdict(list)
        for r in store.db.execute('''SELECT x.job_id,r.settings_json,x.snapshot_json,l.created_at,l.charged_usd,
            json_extract(l.diagnostics_json,'$.scope') AS stage FROM run_results x
            JOIN app_runs r ON r.id=x.run_id JOIN usage_ledger l ON l.run_id=r.id AND l.user_id=r.user_id
            JOIN jobs j ON j.id=x.job_id WHERE r.user_id=? AND json_extract(x.snapshot_json,'$.error') IS NOT NULL
            AND json_extract(x.snapshot_json,'$.signature')=j.content_hash
            AND json_extract(l.diagnostics_json,'$.scope') IN ('jev','text')
            AND NOT EXISTS(SELECT 1 FROM ai_attempts a WHERE a.ledger_id=l.id) ORDER BY l.id DESC''', (owner,)):
            group = self.legacy[(r['job_id'], r['stage'])]
            if len(group) < 100: group.append(dict(r))

    def signature(self, settings, rows, applications):
        # Actual row values catch edits/deletes/in-place assessment updates;
        # no TTL, MAX(timestamp), worker heartbeat or session-write heuristic.
        return fingerprint([settings.model_dump(),[tuple(r) for r in rows],applications,
            self.companies,self.aliases,self.links,self.marks,self.observations,self.products,self.private,
            sorted(self.attempts.items()),sorted(self.cached),sorted(self.legacy.items())])

    def company(self, job):
        link = self.links.get(job['id'])
        ident = link['company_id'] if link else self.aliases.get(job['company'], self.names.get(job['company']))
        company = self.companies.get(ident)
        if not company: return None
        product_id = link['product_id'] if link else None
        product = self.products.get(product_id)
        if product and product['company_id'] == ident:
            product_id = self.versions.get((ident, product['owner_id'], product['name']), product_id)
        return company | {'product_id': product_id, 'linked': bool(link)}

    def job_marks(self, company):
        ident = company['id'] if company else None
        return companies.mark_values(self.marks.get(ident)) | {'company_id': ident}

    def sources(self, job, company):
        names = {job['company']}
        if company:
            names = {company['source_name'], job['company'] if not company['linked'] else company['source_name']}
        private = sorted((r for name in names for r in self.private[name]), key=lambda r: r['id'])
        evidence = companies.format_sources(self.observations[company['id']], self.active_products[company['id']], company['product_id']) if company else []
        return self.store.source_context(company, job['company'], private, evidence)
