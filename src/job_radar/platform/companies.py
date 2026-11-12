"""Company directory, account-owned notes and retained historical archives."""
import ipaddress
import json
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from job_radar.platform.telegram import http_url
from job_radar.platform.models import COMPANY_RATING_IDS
from job_radar.storage.repository import now

FIELDS = {
    'description': 'What the company builds', 'business_model': 'Business model',
    'employee_count': 'Employee count', 'employee_range': 'Employee range',
    'headcount_trend': 'Headcount trend', 'funding': 'Funding / ownership', 'business_event': 'Business event',
    'engineering': 'Engineering practices', 'career': 'Learning / career environment',
    'compensation': 'Compensation reputation', 'prestige': 'Career reputation',
    'overall_rating': 'Overall workplace rating', 'career_rating': 'Career opportunities rating',
    'management_rating': 'Management rating', 'balance_rating': 'Work-life balance rating',
    'compensation_rating': 'Compensation rating', 'recommendation_rate': 'Recommendation rate',
    'culture_rating': 'Workplace culture rating',
}
RATINGS = {'overall_rating', 'career_rating', 'management_rating', 'balance_rating', 'compensation_rating', 'culture_rating'}
COMPANY_SUPPORT = {'company_engineering': {'engineering'}, 'company_career': {'career', 'career_rating', 'prestige'},
                   'company_compensation': {'compensation', 'compensation_rating'}, 'company_prestige': {'prestige'}}
RATING_NAMES = {'company_engineering': 'Engineering quality', 'company_career': 'Career value',
                'company_compensation': 'Compensation reputation', 'company_prestige': 'Prestige'}
RESTRICTED_DOMAINS = ('kununu.com', 'glassdoor.com', 'glassdoor.de', 'glassdoor.co.uk', 'glassdoor.fr',
                      'glassdoor.at', 'glassdoor.ca', 'linkedin.com', 'opencorporates.com',
                      'indeed.com', 'indeed.de', 'indeed.co.uk', 'comparably.com', 'levels.fyi')


def public_url(value):
    """Validate links only. The VM never fetches submitted or model-provided URLs."""
    if not http_url(value) or len(value) > 2000:
        raise ValueError('Use a public HTTP(S) source URL without credentials.')
    parts = urlsplit(value)
    host = parts.hostname.lower().rstrip('.')
    if parts.port not in {None, 80, 443} or not host or '.' not in host or '\\' in value:
        raise ValueError('Use a public source URL with a standard port.')
    try:
        if not ipaddress.ip_address(host).is_global:
            raise ValueError('Private source URLs are not supported.')
    except ValueError as exc:
        if str(exc) == 'Private source URLs are not supported.':
            raise
    if host == 'localhost' or host.endswith(('.localhost', '.local', '.internal', '.invalid', '.test')):
        raise ValueError('Private source URLs are not supported.')
    # Do not publish query strings/fragments that could carry account identifiers.
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or '/', '', ''))


def host_of(url):
    return urlsplit(url).hostname.removeprefix('www.').lower().rstrip('.')


def official_website(value):
    parts = urlsplit(public_url(value))
    return urlunsplit((parts.scheme, parts.netloc, '/', '', ''))


def same_domain(url, website):
    host, domain = host_of(url), host_of(website)
    return host == domain or host.endswith('.' + domain)


def restricted(url):
    host = host_of(url)
    return any(host == domain or host.endswith('.' + domain) for domain in RESTRICTED_DOMAINS) or 'glassdoor.' in host


class Observation(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    field: str
    text: str = Field(min_length=10, max_length=600)
    source_context: str = Field(default='', max_length=2500)
    value: float | None = Field(default=None, ge=0, le=1e12)
    scale: float | None = Field(default=None, gt=0, le=100)
    unit: str = Field(default='', max_length=40)
    review_count: int | None = Field(default=None, ge=0, le=1000000000)
    scope: str = Field(default='', max_length=160)
    as_of: date | None = None
    source_url: str = Field(max_length=2000)
    source_kind: Literal['employer_claim', 'employee_reviews', 'public_reporting', 'user_observation'] = 'user_observation'

    @model_validator(mode='after')
    def valid(self):
        if self.field not in FIELDS:
            raise ValueError('Choose a supported company evidence field.')
        self.source_url = public_url(self.source_url)
        if self.as_of and self.as_of > datetime.now(UTC).date():
            raise ValueError('Evidence date cannot be in the future.')
        if self.value is not None and self.scale is not None and self.value > self.scale:
            raise ValueError('A rating cannot exceed its original scale.')
        if self.field in RATINGS and self.value is not None:
            comparably = same_domain(self.source_url, 'https://comparably.com/')
            if self.scale not in ({5, 100} if comparably else {5}) or self.scale == 5 and self.value < 1:
                raise ValueError('Keep the original rating scale: 1–5, or Comparably scores out of 100.')
        if self.field == 'recommendation_rate' and self.value is not None and self.scale != 100:
            raise ValueError('Store recommendation rates on a 0–100 scale.')
        if self.field == 'employee_count' and self.value is not None and (self.value != int(self.value) or self.scale is not None):
            raise ValueError('Employee counts must be whole numbers without a rating scale.')
        return self


class Product(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=10, max_length=400)
    labels: list[str] = Field(default_factory=list, max_length=12)
    source_url: str = Field(max_length=2000)
    source_context: str = Field(default='', max_length=2500)

    @model_validator(mode='after')
    def valid(self):
        self.name = self.name.strip()
        if not self.name or any(not x.strip() or len(x) > 60 for x in self.labels):
            raise ValueError('Use a product name and short labels.')
        self.labels = list(dict.fromkeys(x.strip().lower() for x in self.labels))
        self.source_url = public_url(self.source_url)
        return self


class CompanyMarks(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    labels: list[str] = Field(default_factory=list, max_length=20)
    notes: str = Field(default='', max_length=3000)
    ratings: dict[str, float | Literal['unknown']] = Field(default_factory=dict, max_length=4)

    @model_validator(mode='before')
    @classmethod
    def valid_ratings(cls, data):
        if isinstance(data, dict):
            ratings = data.get('ratings', {})
            if not isinstance(ratings, dict) or any(
                key not in COMPANY_RATING_IDS or not (
                    type(value) is str and value == 'unknown' or
                    type(value) in {int, float} and 0 <= value <= 10
                ) for key, value in ratings.items()
            ):
                raise ValueError('Choose company ratings from 0–10 or unknown.')
        return data

    @model_validator(mode='after')
    def valid_labels(self):
        if any(not label.strip() or len(label.strip()) > 60 for label in self.labels):
            raise ValueError('Use labels of 1–60 characters.')
        self.labels = list(dict.fromkeys(label.strip().lower() for label in self.labels))
        self.notes = self.notes.strip()
        return self


def marks(store, user_id, company_id):
    row = store.db.execute('SELECT * FROM company_marks WHERE user_id=? AND company_id=?', (user_id, company_id)).fetchone()
    if not row:
        return CompanyMarks().model_dump() | {'updated_at': None}
    return {'labels': json.loads(row['labels_json']), 'notes': row['notes'],
            'ratings': json.loads(row['ratings_json']), 'updated_at': row['updated_at']}


def save_marks(store, user_id, company_id, value: CompanyMarks):
    with store.db:
        store.db.execute('''INSERT INTO company_marks (user_id,company_id,labels_json,notes,ratings_json,updated_at)
            VALUES (?,?,?,?,?,?) ON CONFLICT(user_id,company_id) DO UPDATE SET
            labels_json=excluded.labels_json,notes=excluded.notes,ratings_json=excluded.ratings_json,updated_at=excluded.updated_at''',
            (user_id, company_id, json.dumps(value.labels), value.notes, json.dumps(value.ratings), now()))


def job_marks(store, user_id, job):
    company = for_job(store, user_id, job)
    return marks(store, user_id, company['id'] if company else None) | {'company_id': company['id'] if company else None}


def rating_overrides(company_marks, settings):
    # Criterion IDs can be edited/reused; a personal score cannot become a
    # requirement decision or categorical label after such a configuration edit.
    allowed = {c.id for c in settings.criteria if c.kind == 'rating'}
    return {key: value for key, value in company_marks.get('ratings', {}).items() if key in allowed}


def seed(store):
    with store.db:
        store.db.execute('INSERT OR IGNORE INTO companies (source_name,updated_at) SELECT company,MIN(first_seen_at) FROM jobs GROUP BY company')


def for_job(store, user_id, job):
    linked = store.db.execute('SELECT company_id,product_id FROM company_job_links WHERE user_id=? AND job_id=?', (user_id, job['id'])).fetchone()
    if linked:
        company = store.db.execute('SELECT * FROM companies WHERE id=?', (linked['company_id'],)).fetchone()
    else:
        company = store.db.execute('''SELECT * FROM companies WHERE id=COALESCE(
            (SELECT company_id FROM company_aliases WHERE source_name=?),
            (SELECT id FROM companies WHERE source_name=?))''', (job['company'], job['company'])).fetchone()
    product_id = linked['product_id'] if linked else None
    if product_id:
        product = store.db.execute('''SELECT name,owner_id FROM company_products WHERE id=? AND company_id=?
            AND (owner_id IS NULL OR owner_id=?)''', (product_id, company['id'], user_id)).fetchone()
        if product:
            current = store.db.execute('SELECT id FROM company_products WHERE company_id=? AND owner_id IS ? AND name=? AND active=1 ORDER BY id DESC LIMIT 1', (company['id'], product['owner_id'], product['name'])).fetchone()
            product_id = current['id'] if current else product_id
    return (dict(company) | {'product_id': product_id, 'linked': bool(linked)}) if company else None


def visible_observations(store, user_id, company_id, active_only=True):
    rows = store.db.execute('''SELECT * FROM company_observations WHERE company_id=? AND (owner_id IS NULL OR owner_id=?)
        AND (?=0 OR active=1) ORDER BY observed_at DESC,id DESC''', (company_id, user_id, int(active_only)))
    return [dict(row) | {'stale': row['expires_at'] <= now(), 'public': row['owner_id'] is None} for row in rows]


def visible_products(store, user_id, company_id, active_only=True):
    rows = store.db.execute('''SELECT * FROM company_products WHERE company_id=? AND (owner_id IS NULL OR owner_id=?)
        AND (?=0 OR active=1) ORDER BY name,id''', (company_id, user_id, int(active_only)))
    return [dict(row) | {'labels': json.loads(row['labels_json']), 'stale': row['expires_at'] <= now(), 'public': row['owner_id'] is None} for row in rows]


def evidence_sources(store, user_id, company_id, product_id=None):
    sources = []
    for item in visible_observations(store, user_id, company_id):
        if item['owner_id'] is None or item['stale']:
            continue
        details = {k: item[k] for k in ('field', 'text', 'value', 'scale', 'unit', 'review_count', 'scope', 'as_of', 'source_kind')}
        if item['source_context']:
            details['source_context'] = item['source_context']
        sources.append({'id': f"e{item['id']}_{item['field']}", 'text': json.dumps(details, ensure_ascii=False),
                        'source_url': item['source_url'], 'observed_at': item['observed_at'],
                        'bounded': True,
                        'kind': 'Private sourced observation'})
    for item in visible_products(store, user_id, company_id):
        if item['owner_id'] is None or item['stale'] or product_id is not None and item['id'] != product_id:
            continue
        text = {'product': item['name'], 'description': item['description'], 'labels': item['labels'],
                'role_association': 'Selected by the user for this vacancy' if product_id else 'Company product; vacancy association unconfirmed'}
        if item['source_context']:
            text['source_context'] = item['source_context']
        sources.append({'id': f"eproduct{item['id']}", 'text': json.dumps(text, ensure_ascii=False), 'source_url': item['source_url'],
                        'observed_at': item['observed_at'], 'bounded': True, 'kind': 'Company product evidence'})
    # Keep the context bounded and deterministic, without letting one company
    # silently crowd every other evidence category out of the prompt.
    return sources[:24]


def save_observation(store, company_id, owner_id, item: Observation, ttl=90, transaction=True):
    data = item.model_dump(mode='json')
    expires = (datetime.now(UTC) + timedelta(days=ttl)).isoformat()
    existing = store.db.execute('''SELECT * FROM company_observations WHERE company_id=? AND owner_id IS ? AND field=?
        AND source_url=? AND scope=? AND active=1 ORDER BY id DESC LIMIT 1''', (company_id, owner_id, item.field, item.source_url, item.scope)).fetchone()
    with store.db if transaction else nullcontext():
        if existing and all(existing[k] == v for k, v in data.items()):
            store.db.execute('UPDATE company_observations SET expires_at=? WHERE id=?', (expires, existing['id']))
            return existing['id']
        store.db.execute('''UPDATE company_observations SET active=0 WHERE company_id=? AND owner_id IS ?
            AND field=? AND source_url=? AND scope=?''', (company_id, owner_id, item.field, item.source_url, item.scope))
        columns = list(data)
        return store.db.execute('INSERT INTO company_observations (company_id,owner_id,' + ','.join(columns) + ',observed_at,expires_at) VALUES (' + ','.join('?' for _ in range(len(columns)+4)) + ')',
                                (company_id, owner_id, *data.values(), now(), expires)).lastrowid


def save_product(store, company_id, owner_id, item: Product, ttl=180, transaction=True):
    labels = json.dumps(item.labels)
    expires = (datetime.now(UTC) + timedelta(days=ttl)).isoformat()
    existing = store.db.execute('SELECT * FROM company_products WHERE company_id=? AND owner_id IS ? AND name=? AND active=1 ORDER BY id DESC LIMIT 1', (company_id, owner_id, item.name)).fetchone()
    with store.db if transaction else nullcontext():
        if existing and existing['description'] == item.description and existing['source_url'] == item.source_url and existing['labels_json'] == labels and existing['source_context'] == item.source_context:
            store.db.execute('UPDATE company_products SET expires_at=? WHERE id=?', (expires, existing['id']))
            return existing['id']
        store.db.execute('UPDATE company_products SET active=0 WHERE company_id=? AND owner_id IS ? AND name=?', (company_id, owner_id, item.name))
        return store.db.execute('''INSERT INTO company_products (company_id,owner_id,name,description,labels_json,source_url,observed_at,expires_at,source_context)
            VALUES (?,?,?,?,?,?,?,?,?)''', (company_id, owner_id, item.name, item.description, labels, item.source_url, now(), expires, item.source_context)).lastrowid


def link_job(store, user_id, job_id, company_id, product_id=None):
    if not store.db.execute('SELECT 1 FROM jobs WHERE id=?', (job_id,)).fetchone() or not store.db.execute('SELECT 1 FROM companies WHERE id=?', (company_id,)).fetchone():
        raise ValueError('Choose an existing vacancy and company.')
    if product_id and not store.db.execute('''SELECT 1 FROM company_products WHERE id=? AND company_id=?
        AND (owner_id IS NULL OR owner_id=?) AND active=1''', (product_id, company_id, user_id)).fetchone():
        raise ValueError('Choose a product belonging to this company and your workspace.')
    with store.db:
        store.db.execute('''INSERT INTO company_job_links VALUES (?,?,?,?) ON CONFLICT(user_id,job_id)
            DO UPDATE SET company_id=excluded.company_id,product_id=excluded.product_id''', (user_id, job_id, company_id, product_id))


def listing(store, user_id, settings, query=''):
    rows = store.db.execute('''SELECT c.*,(SELECT COUNT(*) FROM jobs j WHERE j.company=c.source_name
            OR j.company IN (SELECT source_name FROM company_aliases WHERE company_id=c.id)) AS jobs
        FROM companies c LEFT JOIN company_marks m ON m.company_id=c.id AND m.user_id=?
        WHERE (source_name LIKE ? OR c.id IN (SELECT company_id FROM company_aliases WHERE source_name LIKE ?)
            OR m.labels_json LIKE ? OR m.notes LIKE ?)
            AND NOT EXISTS (SELECT 1 FROM company_aliases a WHERE a.source_name=c.source_name AND a.company_id<>c.id)
        ORDER BY jobs DESC,source_name''', (user_id, *(['%'+query+'%'] * 4)))
    items = []
    for row in rows:
        company = dict(row)
        company['marks'] = marks(store, user_id, company['id'])
        observations = visible_observations(store, user_id, company['id'])
        company['summary'] = next((o['text'] for o in observations if o['field'] == 'description' and not o['public'] and not o['stale']), '')
        company['products'] = [p for p in visible_products(store, user_id, company['id']) if not p['public']]
        company['notes_count'] = sum(not o['public'] for o in observations)
        items.append(company)
    return items
