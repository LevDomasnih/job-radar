"""Company evidence, provenance, budgets and tenant boundaries; all APIs mocked."""
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.platform import companies
from job_radar.platform.companies import Observation, Product, for_job, save_observation, save_product
from job_radar.platform.evaluation import evaluation_key, validated
from job_radar.platform.models import Assessment, Criterion, Finding, Settings
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in

OFFICIAL = 'https://acme.example.com/'
SOURCE = OFFICIAL + 'about'


def observation(**changes):
    return Observation(field='engineering', text='Acme publishes an engineering framework and technical career ladder.',
                       source_url=SOURCE, source_kind='employer_claim', **changes)


def prepare(platform, **changes):
    db, key, alice, bob = platform
    vault = Vault(key)
    with Store(db) as store:
        settings = store.settings(alice).model_copy(update=changes)
        store.save_settings(alice, settings)
        store.save_secret(alice, 'openrouter', 'fake-openrouter-only', vault)
        company = dict(store.db.execute('SELECT * FROM companies').fetchone())
    return db, vault, alice, bob, company


def test_registry_seeded_without_publishing_private_legacy_evidence(platform, payload):
    db, key, alice, bob, company = prepare(platform)
    with Store(db) as store:
        with store.db:
            store.db.execute('INSERT INTO company_evidence (user_id,company,text,source_url,observed_at) VALUES (?,?,?,?,?)', (alice, 'Acme', 'Private evidence only', SOURCE, '2026-11-01'))
        assert store.db.execute('SELECT COUNT(*) FROM companies').fetchone()[0] == 1
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert store.company_sources(alice, 'Acme')[0]['text'] == 'Private evidence only'
        assert store.company_sources(bob, 'Acme') == []
        new = payload | {'company': 'Different Company', 'public_slug': 'different-company'}
        store.upsert(normalize(WireJob.model_validate(new), new), 'S01')
        store.db.commit()
        assert store.db.execute('SELECT COUNT(*) FROM companies').fetchone()[0] == 2


def test_owned_evidence_expiry_history_and_weight_only_cache_stability(platform):
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        settings = store.settings(alice)
        identity = save_observation(store, company['id'], alice, observation())
        sources = store.company_sources(alice, 'Acme')
        key = evaluation_key(job, settings, sources)
        assert store.company_sources(bob, 'Acme') == []
        assert save_observation(store, company['id'], alice, observation(), ttl=180) == identity
        assert evaluation_key(job, settings, store.company_sources(alice, 'Acme')) == key
        settings.criteria[2].weight = 9
        assert evaluation_key(job, settings, sources) == key
        changed = observation().model_copy(update={'text': 'Acme changed its engineering progression framework.'})
        save_observation(store, company['id'], alice, changed)
        assert len(companies.visible_observations(store, alice, company['id'], active_only=False)) == 2
        assert len(companies.visible_observations(store, bob, company['id'], active_only=False)) == 0
        with store.db:
            store.db.execute("UPDATE company_observations SET expires_at='2000-01-01' WHERE owner_id=?", (alice,))
        assert store.company_sources(alice, 'Acme') == []


def test_product_association_is_owned_and_follows_current_version(platform):
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        product = Product(name='Private product', description='Private infrastructure tools.', labels=['B2B'], source_url=SOURCE)
        first = save_product(store, company['id'], alice, product)
        companies.link_job(store, alice, 1, company['id'], first)
        with pytest.raises(ValueError): companies.link_job(store, bob, 1, company['id'], first)
        assert not companies.visible_products(store, bob, company['id'])
        new = save_product(store, company['id'], alice, product.model_copy(update={'description': 'Updated infrastructure product description.'}))
        assert new != first
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        assert for_job(store, alice, job)['product_id'] == new
        assert for_job(store, bob, job)['product_id'] is None
        assert any('Updated infrastructure' in s['text'] for s in store.company_sources(alice, 'Acme', 1))


@pytest.mark.parametrize('field,criterion,allowed', [('engineering', 'company_engineering', True), ('overall_rating', 'company_engineering', False),
    ('employee_count', 'company_prestige', False), ('description', 'company_career', False), ('career_rating', 'company_career', True)])
def test_company_criterion_needs_relevant_evidence_type(row, field, criterion, allowed):
    settings = Settings()
    ref = 'ce1_' + field
    assessment = Assessment(findings=[Finding(criterion_id=criterion, value=8, evidence=[ref])])
    result = validated(assessment, settings, {ref: 'Sourced observation', 'p0': '{}'})
    value = next(f.value for f in result.findings if f.criterion_id == criterion)
    assert value == (8 if allowed else None)
    location = validated(Assessment(findings=[Finding(criterion_id='location', value='met', evidence=[ref])]), settings, {ref: 'Company is in Germany', 'p0': '{}'})
    assert next(f.value for f in location.findings if f.criterion_id == 'location') == 'unknown'


@pytest.mark.parametrize('url', ['http://127.0.0.1/x', 'http://10.0.0.1/x', 'http://localhost/x', 'http://service.internal/x', 'https://name:secret@example.com/', 'javascript:alert(1)', 'https://example.com:1234/x'])
def test_private_and_credential_urls_rejected(url):
    with pytest.raises(ValueError): companies.public_url(url)


def test_metric_scales_dates_and_zero_unknown_distinction():
    base = {'field': 'overall_rating', 'text': 'Employee reviews report a rating.', 'source_url': SOURCE, 'source_kind': 'employee_reviews'}
    for change in [{'value': 9, 'scale': 5}, {'value': 0, 'scale': 5}, {'value': 4.2, 'scale': 10}, {'value': float('nan')}, {'review_count': -1}, {'as_of': (datetime.now(UTC)+timedelta(days=2)).date()}]:
        with pytest.raises(ValidationError): Observation(**(base | change))
    assert Observation(**base).value is None
    assert Observation(**(base | {'field': 'recommendation_rate', 'value': 0, 'scale': 100})).value == 0


def test_dashboard_ownership_csrf_shared_identity_and_private_history(platform):
    db, key, alice, bob = platform
    with TestClient(create_app(db, key)) as client:
        assert client.get('/companies', follow_redirects=False).status_code == 303
        csrf = sign_in(client)
        assert client.get('/companies').status_code == 200
        form = {'csrf': csrf, 'field': 'overall_rating', 'text': 'Private review metrics from my checked source.', 'source_url': 'https://www.kununu.com/de/acme', 'source_kind': 'employee_reviews', 'value': '4.2', 'scale': '5', 'review_count': '123', 'scope': 'Germany engineering'}
        assert client.post('/companies/1/observations', data=form).status_code == 200
        assert '4.2' in client.get('/companies/1').text
        assert client.post('/companies/1/products', data={'csrf': csrf, 'name': 'Hidden product', 'description': 'My private product description.', 'source_url': SOURCE, 'labels': 'B2B,developer-tools'}).status_code == 200
        assert client.post('/companies/1/identity', data={'website': OFFICIAL}).status_code == 403
        client.post('/logout', data={'csrf': csrf})
        csrf = sign_in(client, 'bob@example.test')
        page = client.get('/companies/1').text
        assert 'Private review metrics' not in page and 'Hidden product' not in page and 'Germany engineering' not in page
        assert client.get('/companies/1?edit=1').status_code == 200
        assert client.post('/companies/1/identity', data={'csrf': csrf, 'website': OFFICIAL}).status_code == 403
        assert client.post('/companies/1/observations/1/archive', data={'csrf': csrf}).status_code == 200
        assert client.post('/jobs/1/company', data={'csrf': csrf, 'company_id': 1, 'product_id': 1}).status_code == 400
        with Store(db) as store:
            assert store.db.execute('SELECT active FROM company_observations WHERE id=1').fetchone()[0] == 1


def test_company_aliases_preserve_private_legacy_evidence_and_parent_facts_are_not_inherited(platform, payload):
    db, key, alice, bob = platform
    with Store(db) as store:
        for slug, name in [('variant', 'Acme GmbH'), ('parent', 'Holding Company')]:
            data = payload | {'public_slug': slug, 'company': name}
            store.upsert(normalize(WireJob.model_validate(data), data), 'S01')
        store.db.commit()
        with store.db:
            store.db.execute('INSERT INTO company_evidence (user_id,company,text,source_url,observed_at) VALUES (?,?,?,?,?)', (alice, 'Acme GmbH', 'Original private alias evidence', SOURCE, '2026-11-01'))
        save_observation(store, 3, None, observation())
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        assert client.post('/companies/1/relationships', data={'csrf': csrf, 'parent_id': 3, 'alias_id': 2}).status_code == 200
        assert 'Acme GmbH' in client.get('/companies/1').text
        assert client.post('/companies/3/relationships', data={'csrf': csrf, 'parent_id': 1}).status_code == 400
        with Store(db) as store:
            job = dict(store.db.execute("SELECT * FROM jobs WHERE public_slug='variant'").fetchone())
            assert for_job(store, alice, job)['id'] == 1
            sources = store.company_sources(alice, 'Acme GmbH', job['id'])
            assert any(s['text'] == 'Original private alias evidence' for s in sources)
            assert not any('technical career ladder' in s['text'] for s in sources)
            assert not any(s['text'] == 'Original private alias evidence' for s in store.company_sources(bob, 'Acme GmbH', job['id']))
        assert client.post('/companies/1/aliases/2/reset', data={'csrf': csrf}).status_code == 200
        with Store(db) as store:
            assert for_job(store, alice, job)['id'] == 2


def test_editing_public_identity_does_not_change_another_users_private_data(platform):
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        save_observation(store, 1, None, observation())
        save_observation(store, 1, bob, observation().model_copy(update={'text': 'Private observation kept through identity correction.'}))
        before = dict(store.db.execute('SELECT * FROM company_observations WHERE owner_id=?', (bob,)).fetchone())
    with TestClient(create_app(db, platform[1])) as client:
        csrf = sign_in(client)
        assert client.post('/companies/1/identity', data={'csrf': csrf, 'website': OFFICIAL}).status_code == 200
    with Store(db) as store:
        assert dict(store.db.execute('SELECT * FROM company_observations WHERE owner_id=?', (bob,)).fetchone()) == before
        assert store.db.execute('SELECT active FROM company_observations WHERE owner_id IS NULL').fetchone()[0] == 0


def test_upgrade_from_schema_five_preserves_all_legacy_rows_and_ciphertext(tmp_path, row):
    import sqlite3
    from pathlib import Path
    from job_radar.storage import repository
    path, key = tmp_path / 'legacy.sqlite3', tmp_path / 'legacy.key'
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE schema_migrations (version TEXT PRIMARY KEY,applied_at TEXT NOT NULL)')
    migrations = Path(repository.__file__).parent / 'migrations'
    for migration in sorted(migrations.glob('*.sql')):
        if migration.name >= '006_':
            continue
        db.executescript(migration.read_text())
        db.execute('INSERT INTO schema_migrations VALUES (?,?)', (migration.name, '2026-11-01'))
    db.commit()
    old = Store.__new__(Store)
    old.db = db
    user = old.create_user('legacy@example.test', 'a-long-test-password-only')
    vault = Vault(key)
    old.save_secret(user, 'openrouter', 'old-private-key', vault)
    legacy_settings = old.settings(user).model_dump()
    for field in list(legacy_settings):
        if field.startswith('company_'):
            legacy_settings.pop(field)
    db.execute('UPDATE user_settings SET settings_json=? WHERE user_id=?', (json.dumps(legacy_settings), user))
    data = row | {k: '2026-11-01' for k in ('first_seen_at', 'last_seen_at', 'last_updated_at')}
    db.execute('INSERT INTO jobs (' + ','.join(data) + ') VALUES (' + ','.join('?' for _ in data) + ')', tuple(data.values()))
    db.execute('INSERT INTO company_evidence (user_id,company,text,source_url,observed_at) VALUES (?,?,?,?,?)', (user, 'Acme', 'Legacy confidential source', SOURCE, '2026-11-01'))
    db.execute("INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES ('old-run',?,'evaluate','complete','{}','2026-11-01')", (user,))
    db.commit()
    tables = ('users', 'user_settings', 'user_secrets', 'jobs', 'company_evidence', 'app_runs')
    snapshot = {t: ([r[1] for r in db.execute('PRAGMA table_info('+t+')')], [tuple(r) for r in db.execute('SELECT * FROM '+t)]) for t in tables}
    key_bytes = key.read_bytes()
    db.close()
    with Store(path) as store:
        for table, (columns, rows) in snapshot.items():
            assert [tuple(r) for r in store.db.execute('SELECT '+','.join(columns)+' FROM '+table)] == rows
        assert store.secret(user, 'openrouter', vault) == 'old-private-key'
        assert not any(k.startswith("company_research") for k in store.settings(user).model_dump())
        assert store.db.execute('SELECT COUNT(*) FROM companies').fetchone()[0] == 1
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert key.read_bytes() == key_bytes


def test_reservations_reject_a_different_runs_owner(platform):
    db, key, alice, bob = platform
    with Store(db) as store:
        run_id = store.enqueue(alice, 'evaluate')
        assert store.reserve(bob, run_id, 'company:openrouter:test', .001, store.settings(bob)) is None
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_custom_company_criteria_can_use_library_evidence():
    settings = Settings(criteria=[Criterion(id='company_balance', name='Work-life balance', kind='rating', instructions='Rate work-life balance from the supplied observations.')])
    result = validated(Assessment(findings=[Finding(criterion_id='company_balance', value=8, evidence=['ce1_balance_rating'])]), settings,
                       {'p0': '{}', 'ce1_balance_rating': 'Employee reviews: work-life balance 4.1/5, Germany, 123 reviews.'})
    assert result.findings[0].value == 8


def test_legacy_freeform_notes_follow_the_users_employer_association(platform, payload):
    db, key, alice, bob = platform
    with Store(db) as store:
        data = payload | {'public_slug': 'client-role', 'company': 'ClientCo'}
        store.upsert(normalize(WireJob.model_validate(data), data), 'S01')
        store.db.commit()
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        assert client.post('/jobs/1/company', data={'csrf': csrf, 'company_id': 2}).status_code == 200
        assert client.post('/jobs/1/sources', data={'csrf': csrf, 'url': 'https://client.example.com/careers', 'text': 'The client publishes an engineering career framework.'}).status_code == 200
    with Store(db) as store:
        assert store.db.execute('SELECT company FROM company_evidence WHERE user_id=?', (alice,)).fetchone()[0] == 'ClientCo'
        assert any('client publishes' in s['text'] for s in store.company_sources(alice, 'Acme', 1))
        assert not any('client publishes' in s['text'] for s in store.company_sources(bob, 'Acme', 1))
