"""Company evidence, provenance, budgets and tenant boundaries; all APIs mocked."""
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.platform import companies, company_research
from job_radar.platform.companies import Observation, Product, for_job, save_observation, save_product
from job_radar.platform.evaluation import Evaluator, evaluation_key, validated
from job_radar.platform.models import Assessment, Criterion, Finding, Settings
from job_radar.platform.security import Vault
from job_radar.platform.service import execute_run, inbox
from job_radar.platform.store import Store
from job_radar.platform.worker import worker
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_openrouter import reply

OFFICIAL = 'https://acme.example.com/'
SOURCE = OFFICIAL + 'about'


def observation(**changes):
    return Observation(field='engineering', text='Acme publishes an engineering framework and technical career ladder.',
                       source_url=SOURCE, source_kind='employer_claim', **changes)


def is_research_request(body):
    return 'tools' in body or body.get('response_format', {}).get('json_schema', {}).get('name') in {'company_evidence', 'company_ratings'}


def research_response(request, mutate=None, cost=.009):
    data = {'identity': 'matched', 'website': OFFICIAL,
            'observations': [observation().model_dump(mode='json'), {'field': 'employee_count', 'text': 'Acme reports 200 employees worldwide.',
                'value': 200, 'scale': None, 'unit': 'employees', 'review_count': None, 'scope': 'Worldwide',
                'as_of': None, 'source_url': SOURCE, 'source_kind': 'employer_claim'}],
            'products': [{'name': 'Acme Cloud', 'description': 'Acme Cloud provides infrastructure observability for engineering teams.', 'labels': ['developer-tools', 'B2B'], 'source_url': SOURCE}]}
    envelope = {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(data), 'annotations': [
        {'type': 'url_citation', 'url_citation': {'url': SOURCE, 'title': 'About Acme',
            'content': 'Acme reports 200 employees worldwide. Acme publishes an engineering framework and technical career ladder. Acme Cloud provides infrastructure observability for engineering teams.'}}]}}],
        'usage': {'prompt_tokens': 1500, 'completion_tokens': 500, 'cost': cost}}
    if mutate:
        mutate(data, envelope)
        envelope['choices'][0]['message']['content'] = json.dumps(data)
    envelope['usage']['server_tool_use_details'] = {'web_search_requests': 1 if json.loads(request.content).get('tools') else 0}
    if not json.loads(request.content).get('tools'):
        envelope['usage']['cost'] = 0
    return httpx.Response(200, json=envelope)


def prepare(platform, **changes):
    db, key, alice, bob = platform
    vault = Vault(key)
    with Store(db) as store:
        # These tests exercise the official-site adapter alone. Multi-source
        # research and the default enabled sources have their own scenarios.
        changes.setdefault('company_research_sources', [])
        settings = store.settings(alice).model_copy(update=changes)
        store.save_settings(alice, settings)
        store.save_settings(bob, store.settings(bob).model_copy(update={'company_research_sources': []}))
        store.save_secret(alice, 'openrouter', 'fake-openrouter-only', vault)
        company = dict(store.db.execute('SELECT * FROM companies').fetchone())
    return db, vault, alice, bob, company


def run_research(store, vault, user, company, transport):
    run_id = store.enqueue(user, 'company_research', target_company_id=company['id'])
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        status = execute_run(store, vault, store.claim(), client=client)
    return status, run_id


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


def test_public_research_reused_but_cost_and_history_are_owned(platform):
    db, vault, alice, bob, company = prepare(platform, telegram_enabled=True, telegram_chat='123')
    requests = []
    def transport(request):
        requests.append(json.loads(request.content))
        return research_response(request)
    with Store(db) as store:
        assert run_research(store, vault, alice, company, transport)[0] == 'complete'
        assert len(requests) == 2
        payload = requests[0]
        assert payload['max_tool_calls'] == 1 and payload['tools'][0]['parameters']['max_uses'] == 1
        assert payload['tools'][0]['parameters']['max_results'] == 6
        assert 'tools' not in requests[1] and requests[1]['response_format']['json_schema']['strict']
        assert payload['tools'][0]['parameters']['max_characters'] == 2000
        assert 'candidate' not in payload['messages'][0]['content'] and 'fake-company-token' not in payload['messages'][0]['content']
        assert store.db.execute('SELECT COUNT(*) FROM company_products WHERE owner_id IS NULL').fetchone()[0] == 1
        assert len(store.company_sources(bob, 'Acme')) == 4
        assert run_research(store, vault, bob, company, transport)[0] == 'complete'
        assert len(requests) == 2 and store.spending(bob) == 0
        assert store.spending(alice) == .009
        assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
        assert not store.db.execute('SELECT 1 FROM company_research_attempts WHERE user_id=?', (bob,)).fetchone()
    with TestClient(create_app(db, platform[1])) as client:
        sign_in(client, 'bob@example.test')
        text = client.get('/companies/1').text
        assert 'Acme Cloud' in text and 'No research billed to your account' in text
        assert 'fake-company-token' not in text


@pytest.mark.parametrize('fault', ['missing_annotations', 'invented_url', 'third_party', 'restricted', 'missing_excerpt', 'wrong_identity', 'invented_number', 'numeric_substring', 'invented_date', 'text_number_null', 'text_date', 'qualitative_claim', 'product_name', 'product_description', 'product_label', 'metadata_unit', 'workplace_rating', 'invalid_json', 'refusal', 'length'])
def test_untrusted_research_is_rejected_without_losing_reported_cost(platform, fault):
    db, vault, alice, bob, company = prepare(platform)
    def mutate(data, envelope):
        message = envelope['choices'][0]['message']
        if fault == 'missing_annotations': message.pop('annotations')
        if fault == 'invented_url': data['observations'][0]['source_url'] = OFFICIAL + 'invented'
        if fault == 'third_party': data['website'] = 'https://thirdparty.example.com/'
        if fault == 'restricted': data['website'] = 'https://www.glassdoor.com/'
        if fault == 'missing_excerpt': message['annotations'][0]['url_citation'].pop('content')
        if fault == 'wrong_identity': message['annotations'][0]['url_citation'].update(title='Different name', content='Different firm builds products and has 200 employees.')
        if fault == 'invented_number': data['observations'][1]['value'] = 999
        if fault == 'numeric_substring': message['annotations'][0]['url_citation']['content'] = message['annotations'][0]['url_citation']['content'].replace('200', '2000')
        if fault == 'invented_date': data['observations'][1]['as_of'] = '2020-01-01'
        if fault == 'text_number_null': data['observations'][1].update(text='Acme has 99999 employees around the world.', value=None)
        if fault == 'text_date': data['observations'][0]['text'] = 'Acme introduced mentoring on 1994-01-01.'
        if fault == 'qualitative_claim': data['observations'][0]['text'] = 'Acme is universally regarded as an outstanding engineering employer.'
        if fault == 'product_name': data['products'][0]['name'] = 'Medical Robotics System'
        if fault == 'product_description': data['products'][0]['description'] = 'Autonomous medical robots for complex surgery.'
        if fault == 'product_label': data['products'][0]['labels'] = ['medical-robotics']
        if fault == 'metadata_unit': data['observations'][1]['unit'] = 'USD'
        if fault == 'workplace_rating': data['observations'][0].update(field='overall_rating', value=4, scale=5)
        if fault == 'invalid_json': data['products'] = True
        if fault == 'refusal': message['refusal'] = 'untrusted secret-like upstream content'
        if fault == 'length': envelope['choices'][0]['finish_reason'] = 'length'
    with Store(db) as store:
        status, run_id = run_research(store, vault, alice, company, lambda req: research_response(req, mutate))
        assert status == ('complete' if fault == 'missing_annotations' else 'partial')
        assert store.spending(alice) == .009
        item_fault = fault in {'invented_url', 'invented_number', 'numeric_substring', 'invented_date', 'text_number_null', 'text_date', 'qualitative_claim', 'metadata_unit', 'workplace_rating'}
        product_fault = fault in {'product_name', 'product_description', 'product_label'}
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == (2 if product_fault else 1 if item_fault else 0)
        assert store.db.execute('SELECT COUNT(*) FROM company_products').fetchone()[0] == (1 if item_fault else 0)
        attempt = store.db.execute('SELECT * FROM company_research_attempts').fetchone()
        assert attempt['status'] == ('complete' if fault == 'missing_annotations' else 'partial' if item_fault or product_fault else 'failed')
        assert not attempt['error'] or 'upstream' not in attempt['error']
        with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail('automatic paid retry'))) as client:
            evaluator = Evaluator(store, vault, alice, run_id, store.settings(alice), client=client)
            assert company_research.enrich(store, evaluator, company) == ('cached' if fault == 'missing_annotations' else 'deferred')


def test_ambiguous_result_does_not_publish_model_guesses(platform):
    db, vault, alice, bob, company = prepare(platform)
    def mutate(data, envelope): data['identity'] = 'ambiguous'
    with Store(db) as store:
        assert run_research(store, vault, alice, company, lambda r: research_response(r, mutate))[0] == 'partial'
        assert store.db.execute('SELECT researched_at FROM companies').fetchone()[0] is None
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert not store.db.execute('SELECT 1 FROM company_products').fetchone()
        store.save_secret(bob, 'openrouter', 'another-fake-key', vault)
        assert run_research(store, vault, bob, company, research_response)[0] == 'complete'


@pytest.mark.parametrize('limit', ['company_research_budget', 'company_monthly_budget', 'run_budget', 'monthly_budget'])
def test_research_respects_each_budget_and_mid_queue_reductions(platform, limit):
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        store.enqueue(alice, 'company_research', target_company_id=company['id'])
        store.save_settings(alice, store.settings(alice).model_copy(update={limit: 0}))
        with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail('budget must prevent request'))) as client:
            assert execute_run(store, vault, store.claim(), client=client) == 'partial'
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert store.db.execute('SELECT status FROM company_research_attempts').fetchone()[0] == 'budget'


def test_missing_cost_retains_search_reservation_even_with_token_counts(platform):
    db, vault, alice, bob, company = prepare(platform)
    def mutate(data, envelope): envelope['usage'].pop('cost')
    with Store(db) as store:
        assert run_research(store, vault, alice, company, lambda r: research_response(r, mutate))[0] == 'complete'
        ledger = store.db.execute('SELECT * FROM usage_ledger').fetchone()
        assert ledger['charged_usd'] is None and ledger['reserved_usd'] > .007 and ledger['status'] == 'usage_unknown'
        assert store.spending(alice) == ledger['reserved_usd']


def test_cancellation_during_paid_research_discards_facts_and_retains_charge(platform):
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        def transport(request):
            with store.db:
                store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE user_id=? AND status='running'", (alice,))
            return research_response(request)
        assert run_research(store, vault, alice, company, transport)[0] == 'cancelled'
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert store.spending(alice) == .009
        assert store.db.execute('SELECT status FROM company_research_attempts').fetchone()[0] == 'interrupted'


def test_atomic_publication_rolls_back_facts_on_product_write_failure(platform, monkeypatch):
    db, vault, alice, bob, company = prepare(platform)
    monkeypatch.setattr(company_research, 'save_product', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('fake-company-token')))
    with Store(db) as store:
        assert run_research(store, vault, alice, company, research_response)[0] == 'failed'
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert store.spending(alice) == .009
        assert 'fake-company-token' not in store.db.execute('SELECT error FROM company_research_attempts').fetchone()[0]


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
        settings.company_research_budget = 3
        settings.company_research_model = 'deepseek/deepseek-v4-flash-0731'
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


def test_auto_enrichment_deduplicates_companies_and_final_assessment_sees_facts(platform, payload):
    db, vault, alice, bob, company = prepare(platform, screening='jev', company_research_enabled=True)
    requests = []
    def transport(request):
        body = json.loads(request.content)
        requests.append(body)
        return research_response(request) if is_research_request(body) else reply(request)
    with Store(db) as store:
        data = payload | {'public_slug': 'second-acme-role'}
        store.upsert(normalize(WireJob.model_validate(data), data), 'S01')
        store.db.commit()
        run_id = store.enqueue(alice, 'evaluate')
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, vault, store.claim(), client=client) == 'complete', dict(store.db.execute('SELECT error,progress_json FROM app_runs WHERE id=?', (run_id,)).fetchone())
        assert sum('tools' in r for r in requests) == 1
        texts = [json.loads(r['messages'][0]['content']) for r in requests if 'messages' in r and not is_research_request(r)]
        assert len(texts) == 2
        assert all(any('Acme Cloud' in p for p in t['state']['passages'].values()) for t in texts)
        assert all(not j['stale'] for j in inbox(store, alice))
        assert store.db.execute('SELECT COUNT(*) FROM company_research_attempts').fetchone()[0] == 1
        assert len(store.run_results(alice, run_id)) == 2


def test_default_pipeline_does_not_start_company_research(platform):
    db, vault, alice, bob, company = prepare(platform, summaries=False)
    with Store(db) as store:
        store.enqueue(alice, 'evaluate')
        with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail('no paid calls expected'))) as client:
            assert execute_run(store, vault, store.claim(), client=client) == 'complete'
        assert not store.db.execute('SELECT 1 FROM company_research_attempts').fetchone()


def test_worker_restart_interrupts_research_without_replay(platform, monkeypatch):
    db, key, alice, bob = platform
    Vault(key)
    with Store(db) as store:
        run_id = store.enqueue(alice, 'company_research', target_company_id=1)
        store.claim()
        with store.db:
            store.db.execute("INSERT INTO company_research_attempts (company_id,user_id,run_id,status,started_at) VALUES (?,?,?,'running','2026-11-01')", (1, alice, run_id))
    monkeypatch.setattr('signal.signal', lambda *a: None)
    worker(db, key, once=True)
    with Store(db) as store:
        assert store.db.execute('SELECT status FROM app_runs').fetchone()[0] == 'interrupted'
        assert store.db.execute('SELECT status FROM company_research_attempts').fetchone()[0] == 'interrupted'
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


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


def test_failed_research_does_not_block_the_vacancy_assessment(platform):
    db, vault, alice, bob, company = prepare(platform, screening='llm', company_research_enabled=True)
    def transport(request):
        return httpx.Response(503, json={}) if 'tools' in json.loads(request.content) else reply(request)
    with Store(db) as store:
        store.enqueue(alice, 'evaluate')
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, vault, store.claim(), client=client) == 'complete'
        assert inbox(store, alice)[0]['pending'] is False
        assert store.db.execute('SELECT status FROM company_research_attempts').fetchone()[0] == 'failed'


def test_research_failed_once_can_be_retried_only_by_explicit_action(platform):
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        assert run_research(store, vault, alice, company, lambda r: httpx.Response(429, json={}))[0] == 'partial'
        assert run_research(store, vault, alice, company, research_response)[0] == 'complete'
        assert store.db.execute('SELECT COUNT(*) FROM company_research_attempts').fetchone()[0] == 2


def test_unchanged_refresh_reuses_fact_ids_and_keeps_assessment_cache(platform):
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        run_research(store, vault, alice, company, research_response)
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        settings = store.settings(alice)
        key = evaluation_key(job, settings, store.company_sources(alice, 'Acme', 1))
        with store.db:
            store.db.execute("UPDATE companies SET researched_at='2000-01-01'")
        run_research(store, vault, alice, company, research_response)
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 2
        assert evaluation_key(job, settings, store.company_sources(alice, 'Acme', 1)) == key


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
        assert store.settings(user).company_research_enabled is False
        assert store.db.execute('SELECT COUNT(*) FROM companies').fetchone()[0] == 1
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert key.read_bytes() == key_bytes


def test_cancel_after_screening_prevents_new_research_or_text_requests(platform):
    db, vault, alice, bob, company = prepare(platform, screening='jev', company_research_enabled=True)
    calls = []
    with Store(db) as store:
        def transport(request):
            calls.append(request.url.path)
            assert request.url.path == '/api/v1/systemone'
            with store.db:
                store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE user_id=? AND status='running'", (alice,))
            return reply(request)
        store.enqueue(alice, 'evaluate')
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, vault, store.claim(), client=client) == 'cancelled'
        assert calls == ['/api/v1/systemone']
        assert store.db.execute('SELECT COUNT(*) FROM usage_ledger').fetchone()[0] == 1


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


def test_in_flight_research_cannot_overwrite_administrator_identity_correction(platform):
    db, vault, alice, bob, company = prepare(platform)
    with TestClient(create_app(db, platform[1])) as client:
        csrf = sign_in(client)
        assert client.post('/companies/1/identity', data={'csrf': csrf, 'website': OFFICIAL}).status_code == 200
        def transport(request):
            assert client.post('/companies/1/identity', data={'csrf': csrf, 'website': 'https://corrected.example.com/'}).status_code == 200
            return research_response(request)
        with Store(db) as store:
            assert run_research(store, vault, alice, company, transport)[0] == 'partial'
            current = store.db.execute('SELECT * FROM companies WHERE id=1').fetchone()
            assert current['website'] == 'https://corrected.example.com/' and current['identity_status'] == 'confirmed'
            assert not store.db.execute('SELECT 1 FROM company_observations WHERE owner_id IS NULL AND active=1').fetchone()
            assert store.spending(alice) == .009
            assert store.db.execute('SELECT status FROM company_research_attempts').fetchone()[0] == 'interrupted'


def test_disabling_auto_research_during_request_discards_facts_but_allows_explicit_research(platform):
    db, vault, alice, bob, company = prepare(platform, screening='llm', company_research_enabled=True)
    with Store(db) as store:
        def transport(request):
            if 'tools' in json.loads(request.content):
                store.save_settings(alice, store.settings(alice).model_copy(update={'company_research_enabled': False}))
                return research_response(request)
            return reply(request)
        store.enqueue(alice, 'evaluate')
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, vault, store.claim(), client=client) == 'complete'
        assert not store.db.execute('SELECT 1 FROM company_observations WHERE owner_id IS NULL').fetchone()
        assert store.db.execute('SELECT status FROM company_research_attempts').fetchone()[0] == 'interrupted'
        assert store.spending(alice) > .009  # Research charge and the allowed job assessment.
        assert run_research(store, vault, alice, company, research_response)[0] == 'complete'
        assert store.settings(alice).company_research_enabled is False
        assert store.db.execute('SELECT 1 FROM company_observations WHERE owner_id IS NULL').fetchone()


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


@pytest.mark.parametrize('text,value,expected', [
    ('Acme has between 100 and 200 employees worldwide.', 200, None),
    ('Acme has fewer than 200 employees worldwide.', 200, None),
    ('Acme has 1.200 employees worldwide.', 200, None),
    ('Acme reports 20.0 employees worldwide.', 0, None),
    ('Acme has 1 200 employees worldwide.', 200, None),
    ("Acme has 1'200 employees worldwide.", 200, None),
    ('Acme has 1’200 employees worldwide.', 200, None),
    ('Acme has 200 employees or above worldwide.', 200, None),
    ('Acme has as many as 200 employees worldwide.', 200, None),
    ('Acme has 200 employees at peak capacity.', 200, None),
    ('Acme has 100–200 employees worldwide.', 200, None),
    ('Acme has 200+ employees worldwide.', 200, None),
    ('Acme has approximately 200 employees worldwide.', 200, None),
    ('Acme has at most 200 employees worldwide.', 200, None),
    ('Acme has 200 employees or fewer worldwide.', 200, None),
    ('Acme has 1,200 employees worldwide.', 1200, 1200),
    ('Acme has 200 employees worldwide.', 200, 200),
    ('As of 2020-01-01, Acme has 200 employees worldwide.', 200, 200),
])
def test_shared_headcount_does_not_turn_bounds_or_separators_into_exact_values(platform, text, value, expected):
    db, vault, alice, bob, company = prepare(platform)
    def mutate(data, envelope):
        item = data['observations'][1]
        item.update(text=text, value=value, scope='Worldwide' if 'worldwide' in text.casefold() else '')
        data['observations'] = [item]
        data['products'] = []
        envelope['choices'][0]['message']['annotations'][0]['url_citation']['content'] = text
    with Store(db) as store:
        assert run_research(store, vault, alice, company, lambda req: research_response(req, mutate))[0] == 'complete'
        fact = store.db.execute('SELECT * FROM company_observations WHERE owner_id IS NULL').fetchone()
        assert fact['value'] == expected
        assert fact['text'] == text
        assert fact['field'] == ('employee_range' if expected is None else 'employee_count')
        assert store.spending(alice) == .009


@pytest.mark.parametrize('source,expected', [
    ('Acme has fewer than 200 employees worldwide.', None),
    ('Acme has between 100 and 200 employees worldwide.', None),
    ('Acme has 200 employees worldwide.', 200),
])
def test_headcount_extract_cannot_hide_the_surrounding_source_bound(platform, source, expected):
    db, vault, alice, bob, company = prepare(platform)
    def mutate(data, envelope):
        item = data['observations'][1]
        item.update(text='200 employees worldwide.', value=200)
        data['observations'], data['products'] = [item], []
        envelope['choices'][0]['message']['annotations'][0]['url_citation']['content'] = source
    with Store(db) as store:
        assert run_research(store, vault, alice, company, lambda req: research_response(req, mutate))[0] == 'complete'
        fact = store.db.execute('SELECT * FROM company_observations WHERE owner_id IS NULL').fetchone()
        assert fact['value'] == expected
        assert fact['text'] == source
