"""Regression cases for paid discovery boundaries and independently usable facts."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from job_radar.platform.store import Store
from test_dashboard import platform
from test_companies import prepare, research_response, run_research
from test_company_ratings import setup, router


def json_response(response, mutate):
    data = response.json()
    mutate(data)
    return httpx.Response(200, json=data)


def test_discovery_and_extraction_have_separate_contracts_and_charges(platform):
    db, vault, alice, _, company = prepare(platform)
    requests = []
    def transport(request):
        body = json.loads(request.content)
        requests.append(body)
        response = research_response(request)
        return json_response(response, lambda d: d['usage'].update(cost=.001)) if 'tools' not in body else response
    with Store(db) as store:
        status, run_id = run_research(store, vault, alice, company, transport)
        assert status == 'complete' and len(requests) == 2
        assert 'response_format' not in requests[0]
        assert 'tools' not in requests[1]
        schema = requests[1]['response_format']['json_schema']['schema']
        assert set(schema['$defs']['Observation']['properties']) == {'field', 'text', 'source_url'}
        assert schema['$defs']['Observation']['properties']['source_url']['enum'] == ['https://acme.example.com/about']
        assert abs(store.spending(alice) - .01) < 1e-9
        diagnostics = store.provider_diagnostics(alice, run_id)
        assert [d['diagnostic']['step'] for d in diagnostics] == ['discovery', 'extraction']
        assert len(diagnostics[1]['diagnostic']['schema_hash']) == 64


@pytest.mark.parametrize('count', [None, 0, True, 2])
def test_missing_search_execution_cannot_poison_shared_negative_cache(platform, count):
    db, vault, alice, _, company = prepare(platform)
    calls = []
    def transport(request):
        calls.append(request)
        return json_response(research_response(request), lambda d: d['usage'].update(
            server_tool_use_details={'web_search_requests': count}))
    with Store(db) as store:
        status, run_id = run_research(store, vault, alice, company, transport)
        assert status == 'partial' and len(calls) == 1
        assert store.spending(alice) == .009
        assert not store.db.execute('SELECT 1 FROM company_source_checks').fetchone()
        assert not store.db.execute('SELECT 1 FROM research_excerpts').fetchone()
        assert store.provider_diagnostics(alice, run_id)[0]['diagnostic']['code'] == 'not_searched'


def test_confirmed_empty_search_needs_no_extraction_and_is_shared_as_unknown(platform):
    db, vault, alice, bob, company = prepare(platform)
    calls = []
    def transport(request):
        calls.append(request)
        return json_response(research_response(request), lambda d: d['choices'][0]['message'].update(annotations=[]))
    with Store(db) as store:
        assert run_research(store, vault, alice, company, transport)[0] == 'complete'
        assert len(calls) == 1
        assert store.db.execute('SELECT status FROM company_source_checks').fetchone()[0] == 'not_found'
        assert run_research(store, vault, bob, company, lambda r: pytest.fail('cached miss must not bill'))[0] == 'complete'
        assert not store.company_sources(bob, company['source_name'])


def test_explicit_extraction_retry_reuses_private_excerpts_without_repeating_search(platform):
    db, vault, alice, _, company = prepare(platform)
    def broken_extraction(request):
        response = research_response(request)
        if 'tools' not in json.loads(request.content):
            return json_response(response, lambda d: d['choices'][0]['message'].update(content='{}'))
        return response
    with Store(db) as store:
        assert run_research(store, vault, alice, company, broken_extraction)[0] == 'partial'
        assert store.db.execute('SELECT COUNT(*) FROM research_excerpts WHERE user_id=?', (alice,)).fetchone()[0] == 1
        calls = []
        def retry(request):
            body = json.loads(request.content)
            calls.append(body)
            assert 'tools' not in body
            return json_response(research_response(request), lambda d: d['usage'].update(cost=.001))
        status, run_id = run_research(store, vault, alice, company, retry)
        assert status == 'complete' and len(calls) == 1
        assert store.provider_diagnostics(alice, run_id)[0]['diagnostic']['cached_excerpts']
        assert abs(store.spending(alice) - .01) < 1e-9


@pytest.mark.parametrize('change', ['expiry', 'website', 'owner'])
def test_unverified_excerpts_cannot_cross_identity_expiry_or_account_boundaries(platform, change):
    db, vault, alice, bob, company = prepare(platform)
    def broken(request):
        response = research_response(request)
        if 'tools' not in json.loads(request.content):
            return json_response(response, lambda d: d['choices'][0]['message'].update(content='{}'))
        return response
    with Store(db) as store:
        assert run_research(store, vault, alice, company, broken)[0] == 'partial'
        user = alice
        if change == 'expiry':
            with store.db:
                store.db.execute('UPDATE research_excerpts SET expires_at=?', ((datetime.now(UTC) - timedelta(days=1)).isoformat(),))
        elif change == 'website':
            with store.db:
                store.db.execute("UPDATE companies SET website='https://acme.example.com/'")
        else:
            user = bob
            store.save_secret(bob, 'openrouter', 'different-account-key', vault)
        calls = []
        def retry(request):
            calls.append(json.loads(request.content))
            return research_response(request)
        assert run_research(store, vault, user, company, retry)[0] == 'complete'
        assert len(calls) == 2 and 'tools' in calls[0]


@pytest.mark.parametrize('change', ['cancel', 'budget'])
def test_discovery_does_not_authorize_unwanted_or_over_budget_extraction(platform, change):
    db, vault, alice, _, company = prepare(platform)
    calls = []
    with Store(db) as store:
        def transport(request):
            calls.append(request)
            if change == 'cancel':
                with store.db:
                    store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE status='running'")
            else:
                store.save_settings(alice, store.settings(alice).model_copy(update={'company_research_budget': .009}))
            return research_response(request)
        run_research(store, vault, alice, company, transport)
        assert len(calls) == 1 and store.spending(alice) == .009
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()


def test_common_brand_on_multiple_official_domains_needs_identity_confirmation(platform):
    db, vault, alice, _, company = prepare(platform)
    def transport(request):
        response = research_response(request)
        if 'tools' not in json.loads(request.content):
            return response
        def change(data):
            data['choices'][0]['message']['annotations'].append({'type': 'url_citation', 'url_citation': {
                'url': 'https://acme-other.example.com/about', 'title': 'Acme company',
                'content': 'Acme develops industrial systems for a different customer market.'}})
        return json_response(response, change)
    with Store(db) as store:
        assert run_research(store, vault, alice, company, transport)[0] == 'partial'
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert store.db.execute('SELECT status FROM company_source_checks').fetchone()[0] == 'ambiguous'


@pytest.mark.parametrize('first', [True, False])
def test_oversized_duplicate_cannot_hide_qualifying_source_context(platform, first):
    db, vault, alice, _, company = prepare(platform)
    def transport(request):
        def change(data):
            citations = data['choices'][0]['message']['annotations']
            bad = json.loads(json.dumps(citations[0]))
            bad['url_citation']['content'] += ' Context about a different employer.' * 100
            citations.insert(0 if first else len(citations), bad)
        return json_response(research_response(request), change)
    with Store(db) as store:
        assert run_research(store, vault, alice, company, transport)[0] == 'partial'
        assert not store.db.execute('SELECT 1 FROM research_excerpts').fetchone()
        assert store.db.execute('SELECT status FROM company_source_checks').fetchone()[0] == 'invalid'


def test_disabling_all_review_sources_after_search_skips_paid_extraction(platform):
    db, vault, alice, _, company = setup(platform)
    calls = []
    base = router(calls)
    with Store(db) as store:
        def transport(request):
            body = json.loads(request.content)
            if body.get('tools') and 'sources' in json.loads(body['messages'][0]['content']):
                store.save_settings(alice, store.settings(alice).model_copy(update={'company_research_sources': []}))
            return base(request)
        assert run_research(store, vault, alice, company, transport)[0] == 'complete'
        assert len(calls) == 3
        assert not store.db.execute("SELECT 1 FROM company_source_checks WHERE source!='official'").fetchone()


def test_official_quotes_keep_negation_qualifiers_and_original_context(platform):
    db, vault, alice, bob, company = prepare(platform)
    url = 'https://acme.example.com/about'
    career = 'Acme no longer offers software training and career mentoring for employees.'
    product = 'It is false that Acme Cloud provides infrastructure observability for businesses.'
    def transport(request):
        def change(data):
            message = data['choices'][0]['message']
            if json.loads(request.content).get('tools'):
                message['annotations'][0]['url_citation']['content'] = career + '\n\n' + product
            else:
                message['content'] = json.dumps({'identity':'matched','website':'https://acme.example.com/',
                    'observations':[{'field':'career','text':'offers software training and career mentoring for employees.','source_url':url}],
                    'products':[{'name':'Acme Cloud','description':'Acme Cloud provides infrastructure observability for businesses.', 'labels':[], 'source_url':url}]})
        return json_response(research_response(request), change)
    with Store(db) as store:
        assert run_research(store, vault, alice, company, transport)[0] == 'partial'
        fact = store.db.execute('SELECT text,source_context FROM company_observations').fetchone()
        assert fact['text'] == career and career in fact['source_context'] and product in fact['source_context']
        assert not store.db.execute('SELECT description FROM company_products').fetchone()
        assert any('no longer' in source['text'] for source in store.company_sources(bob, company['source_name']))


def test_unrelated_citation_cannot_mask_a_malformed_official_target(platform):
    db, vault, alice, _, company = prepare(platform)
    with Store(db) as store:
        with store.db:
            store.db.execute("UPDATE companies SET website='https://acme.example.com/'")
        def transport(request):
            def change(data):
                message = data['choices'][0]['message']
                message['annotations'][0]['url_citation'].pop('content')
                message['annotations'].append({'type':'url_citation','url_citation':{
                    'url':'https://unrelated.example.com/about','title':'Other company','content':'Other company develops software.'}})
            return json_response(research_response(request), change)
        assert run_research(store, vault, alice, company, transport)[0] == 'partial'
        assert store.db.execute('SELECT status FROM company_source_checks').fetchone()[0] == 'invalid'
        assert not store.db.execute('SELECT 1 FROM research_excerpts').fetchone()


def test_malformed_review_target_cannot_be_cached_as_missing_behind_another_company(platform):
    from test_company_ratings import rating_response
    db, vault, alice, bob, company = setup(platform)
    with Store(db) as store:
        def transport(request):
            body = json.loads(request.content)
            task = json.loads(body['messages'][0]['content'])
            if 'sources' not in task:
                return research_response(request)
            assert body.get('tools'), 'No extraction is needed for a malformed/empty source set'
            def change(data):
                data['choices'][0]['message']['annotations'] = [
                    {'type':'url_citation','url_citation':{'url':'https://www.indeed.com/cmp/Acme','title':'Acme reviews'}},
                    {'type':'url_citation','url_citation':{'url':'https://www.comparably.com/companies/other',
                        'title':'Other reviews','content':'Overall rating: 4 out of 5 based on 20 reviews.'}}]
            return json_response(rating_response(request), change)
        assert run_research(store, vault, alice, company, transport)[0] == 'partial'
        assert store.db.execute("SELECT status FROM company_source_checks WHERE source='indeed'").fetchone()[0] == 'invalid'
        assert not store.db.execute("SELECT 1 FROM research_excerpts WHERE scope='ratings'").fetchone()
        store.save_settings(bob, store.settings(alice))
        store.save_secret(bob, 'openrouter', 'different-account-key', vault)
        calls=[]
        assert run_research(store, vault, bob, company, router(calls))[0] == 'complete'
        assert len(calls) == 2  # Invalid source was retried, not held as a week-long miss.
        assert store.db.execute("SELECT status FROM company_source_checks WHERE source='indeed'").fetchone()[0] == 'found'


def test_malformed_one_source_keeps_other_independent_review_evidence(platform):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        for c in envelope['choices'][0]['message']['annotations']:
            if 'comparably.com' in c['url_citation']['url']:
                c['url_citation'].pop('content')
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'partial'
        statuses = dict(store.db.execute('SELECT source,status FROM company_source_checks'))
        assert statuses['comparably'] == 'invalid'
        assert statuses['indeed'] == statuses['levels'] == 'found'
        assert any('levels.fyi' in item['source_url'] for item in store.company_sources(bob, company['source_name']))


@pytest.mark.parametrize('quote,accepted,as_of', [
    ('As of 2025-01-01, Acme has 200 employees worldwide.', True, '2025-01-01'),
    ('As of 2099-01-01, Acme has 200 employees worldwide.', False, None),
    ('Acme has 9999999999999999999999 employees worldwide.', False, None),
])
def test_server_derived_headcounts_keep_dates_and_storage_bounds(platform, quote, accepted, as_of):
    db, vault, alice, _, company = prepare(platform)
    def transport(request):
        def mutate(data, envelope):
            data['observations'][1].update(text=quote, value=None, unit='', as_of=None)
            c = envelope['choices'][0]['message']['annotations'][0]['url_citation']
            c['content'] = c['content'].replace('Acme reports 200 employees worldwide.', quote)
        return research_response(request, mutate)
    with Store(db) as store:
        status, _ = run_research(store, vault, alice, company, transport)
        assert status == ('complete' if accepted else 'partial')
        row = store.db.execute("SELECT value,as_of FROM company_observations WHERE field='employee_count'").fetchone()
        assert bool(row) == accepted
        if accepted:
            assert row['value'] == 200 and row['as_of'] == as_of
        assert store.db.execute("SELECT COUNT(*) FROM company_observations WHERE field='engineering'").fetchone()[0] == 1


@pytest.mark.parametrize('where', ['title', 'before', 'after'])
def test_product_offering_cannot_drop_status_outside_selected_sentence(platform, where):
    db, vault, alice, bob, company = prepare(platform)
    def transport(request):
        def mutate(data, envelope):
            c = envelope['choices'][0]['message']['annotations'][0]['url_citation']
            if where == 'title':
                c['title'] = 'Products we no longer offer | Acme'
            elif where == 'before':
                c['content'] = 'We no longer offer the product described below.\n\n' + c['content']
            else:
                c['content'] += '\n\nThe product described above is discontinued.'
        return research_response(request, mutate)
    with Store(db) as store:
        assert run_research(store, vault, alice, company, transport)[0] == 'partial'
        assert not store.db.execute('SELECT 1 FROM company_products').fetchone()
        assert not any('eproduct' in item['id'] for item in store.company_sources(bob, company['source_name']))
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 2


def test_product_source_context_survives_storage_and_evaluation_without_tail_slicing(platform):
    from job_radar.platform.companies import Product, save_product
    from job_radar.platform.evaluation import context
    db, vault, alice, bob, company = prepare(platform)
    qualifier = 'Only available to EU customers during the beta period.'
    source_context = 'Product availability\n\n' + 'Bounded technical methodology. ' * 72 + qualifier
    with Store(db) as store:
        item = Product(name='Acme Cloud', description='Acme Cloud provides ' + 'observability ' * 24,
            labels=[str(i) + 'x' * 58 for i in range(10)],source_url='https://acme.example.com/product',source_context=source_context)
        save_product(store, company['id'], None, item)
        source = next(x for x in store.company_sources(bob, company['source_name']) if x['id'].startswith('eproduct'))
        assert len(source['text']) > 3000 and source['bounded']
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        passage = context(job, store.settings(bob), [source])['passages']['c' + source['id']]
        assert qualifier in passage and passage.endswith('}')


def test_legacy_public_product_needs_refresh_but_private_product_is_preserved(platform):
    from job_radar.platform.companies import Product, Observation, save_product, save_observation, visible_products
    db, vault, alice, bob, company = prepare(platform)
    with Store(db) as store:
        item = Product(name='Acme Cloud',description='Acme Cloud provides observability.',source_url='https://acme.example.com/product')
        save_product(store, company['id'], None, item)
        save_product(store, company['id'], alice, item)
        old_fact = Observation(field='career',text='Acme provides career mentoring.',source_kind='employer_claim',source_url=item.source_url)
        save_observation(store, company['id'], None, old_fact)
        save_observation(store, company['id'], alice, old_fact)
        assert len(visible_products(store, bob, company['id'])) == 1
        assert not any(x['id'].startswith('eproduct') for x in store.company_sources(bob, company['source_name']))
        assert not any(x['id'].endswith('_career') for x in store.company_sources(bob, company['source_name']))
        assert any(x['id'].startswith('eproduct') for x in store.company_sources(alice, company['source_name']))
        assert any(x['id'].endswith('_career') for x in store.company_sources(alice, company['source_name']))
        assert store.db.execute('SELECT COUNT(*) FROM company_products WHERE active=1').fetchone()[0] == 2
        assert store.db.execute('SELECT COUNT(*) FROM company_observations WHERE active=1').fetchone()[0] == 2


EXCERPT_CASES = json.loads((Path(__file__).parent / 'fixtures/company_research_excerpt_cases.json').read_text())


@pytest.mark.parametrize('case', EXCERPT_CASES, ids=[c['case'] for c in EXCERPT_CASES])
def test_frozen_public_excerpt_cases_remain_reproducible_without_paid_calls(case):
    from types import SimpleNamespace
    from job_radar.platform.company_research import request_research
    from job_radar.platform.models import Settings
    observations = [{'field': case['field'], 'text': case['quote'], 'source_url': case['url']}]
    content = case['quote']
    extra_citations = []
    if case.get('bad_quote'):
        observations.append({'field': 'career', 'text': case['bad_quote'], 'source_url': case['bad_url']})
        extra_citations.append({'type': 'url_citation', 'url_citation': {'url': case['bad_url'], 'title': case['bad_title'], 'content': case['bad_quote']}})
    products = []
    if case.get('product'):
        products.append(case['product'] | {'labels': [], 'source_url': case['url']})
        content += '\n\n' + case['product']['description']
    answer = {'identity': 'matched', 'website': case['website'], 'observations': observations, 'products': products}
    def request(stage, payload):
        return {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(answer), 'annotations': [
            {'type': 'url_citation', 'url_citation': {'url': case['url'], 'title': case['title'], 'content': content}}] + extra_citations}}],
            'usage': {'server_tool_use_details': {'web_search_requests': 1}}}
    result = request_research(SimpleNamespace(settings=Settings(), request=request),
        {'source_name': case['company'], 'website': case['known_website']})
    assert result.identity == case['expected_identity']
    assert len(result.observations) == case['expected_facts']
    assert result._rejected == case['expected_rejected']
    assert len(result.products) == bool(case.get('product'))
