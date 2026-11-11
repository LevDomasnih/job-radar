"""Review/pay source integration, including partial and completely empty searches."""
import json
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import company_ratings, company_research
from job_radar.platform.companies import Observation, save_observation
from job_radar.platform.evaluation import evaluation_key, screening_key, validated
from job_radar.platform.models import Assessment, Finding
from job_radar.platform.service import execute_run, inbox
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_companies import OFFICIAL, prepare, research_response, run_research, is_research_request
from test_dashboard import platform, sign_in
from test_openrouter import reply

SOURCE_IDS = ['indeed', 'comparably', 'levels']
PROFILES = {'indeed': 'https://www.indeed.com/cmp/Acme/reviews',
            'comparably': 'https://www.comparably.com/companies/acme',
            'levels': 'https://www.levels.fyi/companies/acme/salaries/software-engineer/locations/germany'}
QUOTES = {'indeed': 'Acme overall rating: 4.2 out of 5, based on 123 employee reviews in Germany.',
          'comparably': 'Acme Compensation score: 84 out of 100, based on 250 employee ratings worldwide.',
          'levels': 'Acme Software Engineer in Germany median total compensation is EUR 145,000 per year, including base salary, bonus and equity.'}


def rating_response(request, statuses=None, mutate=None, cost=.009):
    blocks, citations = [], []
    for source in SOURCE_IDS:
        quote, url = QUOTES[source], PROFILES[source]
        item = Observation(field={'indeed': 'overall_rating', 'comparably': 'compensation_rating', 'levels': 'compensation'}[source],
            text=quote, source_url=url, source_kind='public_reporting' if source == 'levels' else 'employee_reviews',
            value={'indeed': 4.2, 'comparably': 84, 'levels': None}[source],
            scale={'indeed': 5, 'comparably': 100, 'levels': None}[source],
            review_count={'indeed': 123, 'comparably': 250, 'levels': None}[source],
            scope='Germany' if source != 'comparably' else 'worldwide')
        status = (statuses or {}).get(source, 'found')
        blocks.append({'source': source, 'status': status, 'profile_url': url if status == 'found' else None,
                       'observations': [item.model_dump(mode='json')] if status == 'found' else []})
        if status == 'found':
            citations.append({'type': 'url_citation', 'url_citation': {'url': url, 'title': 'Acme Salaries' if source == 'levels' else 'Working at Acme: Reviews' if source == 'indeed' else 'Acme Culture', 'content': quote}})
    # The search covers only enabled/due sources, not all three every time.
    requested = json.loads(json.loads(request.content)['messages'][0]['content'])['sources']
    data = {'sources': [b for b in blocks if b['source'] in requested]}
    envelope = {'choices': [{'finish_reason': 'stop', 'message': {'content': '', 'annotations': citations}}],
                'usage': {'prompt_tokens': 1800, 'completion_tokens': 600, 'cost': cost}}
    if mutate:
        mutate(data, envelope)
    envelope['choices'][0]['message']['content'] = json.dumps(data)
    envelope['usage']['server_tool_use_details'] = {'web_search_requests': 1 if json.loads(request.content).get('tools') else 0}
    if not json.loads(request.content).get('tools'):
        envelope['usage']['cost'] = 0
    return httpx.Response(200, json=envelope)


def router(calls, statuses=None, mutate=None, official_missing=False):
    def transport(request):
        body = json.loads(request.content)
        task = json.loads(body['messages'][0]['content'])
        calls.append(task)
        if 'sources' in task:
            return rating_response(request, statuses, mutate)
        if official_missing:
            return research_response(request, lambda data, env: data.update(identity='not_found'))
        return research_response(request)
    return transport


def setup(platform, **changes):
    return prepare(platform, company_research_sources=SOURCE_IDS, **changes)


def test_defaults_enable_the_three_optional_sources_without_enabling_automatic_work(platform):
    with Store(platform[0]) as store:
        settings = store.settings(platform[2])
        assert settings.company_research_sources == SOURCE_IDS
        assert settings.company_research_enabled is False


def test_three_sources_use_one_bounded_additional_search_and_original_metrics(platform):
    db, vault, alice, bob, company = setup(platform)
    calls = []
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router(calls))[0] == 'complete'
        assert len(calls) == 4
        facts = [dict(r) for r in store.db.execute('SELECT * FROM company_observations ORDER BY id')]
        assert [(r['field'], r['value'], r['scale']) for r in facts[-3:]] == [
            ('overall_rating', 4.2, 5), ('compensation_rating', 84, 100), ('compensation', None, None)]
        assert facts[-1]['text'] == QUOTES['levels']
        assert facts[-2]['review_count'] == 250
        assert store.spending(alice) == .018
        assert len(store.company_sources(bob, 'Acme')) == 7
        assert store.db.execute('SELECT COUNT(*) FROM company_source_checks').fetchone()[0] == 4
        # Shares evidence and lookup status, never bills or owned attempts.
        store.save_settings(bob, store.settings(bob).model_copy(update={'company_research_sources': SOURCE_IDS}))
        assert run_research(store, vault, bob, company, lambda r: pytest.fail('cached search billed twice'))[0] == 'complete'
        assert store.spending(bob) == 0
        assert not store.db.execute('SELECT 1 FROM company_research_attempts WHERE user_id=?', (bob,)).fetchone()
    with TestClient(create_app(db, platform[1])) as client:
        sign_in(client, 'bob@example.test')
        page = client.get('/companies/1').text
        assert all(x in page for x in ('Indeed', 'Comparably', 'Levels.fyi', 'Evidence found', '84.0', '100.0'))
        assert 'No research billed to your account' in page


@pytest.mark.parametrize('missing', [('indeed',), ('comparably',), ('levels',), tuple(SOURCE_IDS)])
@pytest.mark.parametrize('absence', ['not_found', 'unavailable'])
def test_any_or_all_missing_sources_are_successful_unknowns(platform, missing, absence):
    db, vault, alice, bob, company = setup(platform)
    calls = []
    with Store(db) as store:
        status, run_id = run_research(store, vault, alice, company, router(calls, {s: absence for s in missing}))
        assert status == 'complete'
        assert store.db.execute('SELECT error FROM app_runs WHERE id=?', (run_id,)).fetchone()[0] is None
        assert len(calls) == (3 if len(missing) == 3 else 4)
        for source in missing:
            assert store.db.execute('SELECT status FROM company_source_checks WHERE source=?', (source,)).fetchone()[0] == ('not_found' if len(missing) == 3 else absence)
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 5 - len(missing)
        assert run_research(store, vault, alice, company, lambda r: pytest.fail('negative cache ignored'))[0] == 'complete'


def test_nothing_found_anywhere_is_complete_cached_and_does_not_invent_zero_ratings(platform):
    db, vault, alice, bob, company = setup(platform)
    calls = []
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router(calls, {s: 'not_found' for s in SOURCE_IDS}, official_missing=True))[0] == 'complete'
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert not store.db.execute('SELECT 1 FROM company_products').fetchone()
        assert store.company_sources(alice, 'Acme') == []
        assert store.db.execute("SELECT COUNT(*) FROM company_source_checks WHERE status='not_found'").fetchone()[0] == 4
        assert run_research(store, vault, alice, company, lambda r: pytest.fail('empty lookup replayed'))[0] == 'complete'
        # Missing shared facts do not supply evidence for any company factor.
        store.save_settings(alice, store.settings(alice).model_copy(update={'summaries': False}))
        store.enqueue(alice, 'evaluate')
        assert execute_run(store, vault, store.claim()) == 'complete'
        assert all(f['value'] is None for f in inbox(store, alice)[0]['assessment']['findings'] if f['criterion_id'].startswith('company_'))
    with TestClient(create_app(db, platform[1])) as client:
        sign_in(client)
        page = client.get('/companies/1').text
        assert 'No usable evidence found' in page and 'Recheck after' in page


def test_official_site_missing_does_not_block_independent_review_sources(platform):
    db, vault, alice, bob, company = setup(platform)
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], official_missing=True))[0] == 'complete'
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 3
        assert store.db.execute('SELECT website FROM companies').fetchone()[0] is None


@pytest.mark.parametrize('fault', ['wrong_company', 'lookalike_domain', 'wrong_title', 'invented_url', 'missing_content',
                                 'fabricated_number', 'wrong_count', 'invented_scope', 'invented_date', 'unquoted_text',
                                 'wrong_scale', 'letter_grade', 'enps', 'rank', 'partial_fragment', 'duplicate_source', 'missing_source', 'generated_context'])
def test_invalid_comparably_block_cannot_poison_other_sources(platform, fault):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        block = next(b for b in data['sources'] if b['source'] == 'comparably')
        item = block['observations'][0]
        citation = next(c['url_citation'] for c in envelope['choices'][0]['message']['annotations'] if 'comparably' in c['url_citation']['url'])
        if fault == 'wrong_company': block['profile_url'] = item['source_url'] = citation['url'] = 'https://www.comparably.com/companies/acme-other'
        if fault == 'lookalike_domain': block['profile_url'] = item['source_url'] = citation['url'] = 'https://comparably.com.evil.example.com/companies/acme'
        if fault == 'wrong_title': citation['title'] = 'Other Corp Culture'; citation['content'] += ' Acme is a competitor.'
        if fault == 'invented_url': block['profile_url'] = 'https://www.comparably.com/companies/acme/reviews/invented'
        if fault == 'missing_content': citation.pop('content')
        if fault == 'fabricated_number': item['value'] = 85
        if fault == 'wrong_count': item['review_count'] = 251
        if fault == 'invented_scope': item['scope'] = 'Berlin engineering'
        if fault == 'invented_date': item['as_of'] = '2020-01-01'
        if fault == 'unquoted_text': item['text'] = 'Acme is one of the best employers with excellent compensation.'
        if fault == 'wrong_scale': item['scale'] = 5; item['value'] = 4.2
        if fault in {'letter_grade', 'enps', 'rank'}:
            item['text'] = citation['content'] = {'letter_grade': 'Acme compensation has an A grade worldwide.', 'enps': 'Acme employee net promoter score is 84 worldwide.', 'rank': 'Acme compensation ranks in the top 84 percent worldwide.'}[fault]
            item['review_count'] = None
        if fault == 'partial_fragment': citation['content'] = QUOTES['comparably'].replace('100', '1000')
        if fault == 'duplicate_source': data['sources'] = [block, deepcopy(block)]
        if fault == 'missing_source': data['sources'].remove(block)
        if fault == 'generated_context': item['source_context'] = 'The model invents an unrelated company claim.'
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'partial'
        assert store.db.execute("SELECT status FROM company_source_checks WHERE source='comparably'").fetchone()[0] == ('ambiguous' if fault == 'wrong_title' else 'invalid')
        assert not store.db.execute("SELECT 1 FROM company_observations WHERE source_url LIKE '%comparably%'").fetchone()
        if fault != 'duplicate_source':
            assert store.db.execute("SELECT COUNT(*) FROM company_observations WHERE source_url LIKE '%indeed%' OR source_url LIKE '%levels%'").fetchone()[0] == 2
        assert store.spending(alice) == .018


def test_expired_negative_source_researches_only_that_source_and_preserves_good_evidence(platform):
    db, vault, alice, bob, company = setup(platform)
    with Store(db) as store:
        run_research(store, vault, alice, company, router([], {'indeed': 'not_found'}))
        with store.db:
            store.db.execute("UPDATE company_source_checks SET expires_at='2000-01-01' WHERE source='indeed'")
        calls = []
        assert run_research(store, vault, alice, company, router(calls))[0] == 'complete'
        assert len(calls) == 2 and list(calls[0]['sources']) == ['indeed']
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 5


def test_failed_rating_provider_retains_official_facts_and_explicit_retry_skips_cached_official(platform):
    db, vault, alice, bob, company = setup(platform)
    with Store(db) as store:
        def transport(request):
            return httpx.Response(503, json={}) if 'sources' in json.loads(json.loads(request.content)['messages'][0]['content']) else research_response(request)
        assert run_research(store, vault, alice, company, transport)[0] == 'partial'
        attempt = store.db.execute('SELECT * FROM company_research_attempts').fetchone()
        assert attempt['observations'] == 2 and attempt['products'] == 1 and attempt['status'] == 'failed'
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 2
        # Retained uncertain reservation can use the default allowance, so
        # increase this test's budget explicitly before the authorized retry.
        store.save_settings(alice, store.settings(alice).model_copy(update={'company_research_budget': .2}))
        calls = []
        assert run_research(store, vault, alice, company, router(calls))[0] == 'complete'
        assert len(calls) == 2 and 'sources' in calls[0]


def test_source_toggles_save_per_user_and_do_not_invalidate_paid_assessment_keys(platform):
    db, vault, alice, bob, company = setup(platform)
    with Store(db) as store:
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        settings = store.settings(alice)
        keys = evaluation_key(job, settings, []), screening_key(job, settings, [])
    with TestClient(create_app(db, platform[1])) as client:
        csrf = sign_in(client)
        response = client.post('/connections', data={'csrf': csrf, 'screening': 'rules', 'company_sources_present': '1',
            'company_research_sources': ['levels'], 'telegram_chat': '', 'telegram_command_user': ''})
        assert response.status_code == 200
        assert 'Levels.fyi · compensation context' in response.text
    with Store(db) as store:
        updated = store.settings(alice)
        assert updated.company_research_sources == ['levels']
        # This form also changes summaries to false; compare the same semantics.
        updated.summaries = settings.summaries
        assert (evaluation_key(job, updated, []), screening_key(job, updated, [])) == keys
        assert store.settings(bob).company_research_sources == []


@pytest.mark.parametrize('change', ['cancel', 'identity', 'disable_source', 'disable_auto'])
def test_mid_request_changes_discard_pending_rating_results(platform, change):
    db, vault, alice, bob, company = setup(platform, company_research_enabled=True, screening='llm')
    with Store(db) as store:
        def transport(request):
            body = json.loads(request.content)
            if not is_research_request(body):
                return reply(request)
            task = json.loads(body['messages'][0]['content'])
            if 'sources' not in task:
                return research_response(request)
            if change == 'cancel':
                with store.db:
                    store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE status='running'")
            elif change == 'identity':
                with store.db:
                    store.db.execute("UPDATE companies SET website='https://corrected.example.com/'")
            else:
                store.save_settings(alice, store.settings(alice).model_copy(update={
                    'company_research_sources': ['indeed', 'levels']} if change == 'disable_source' else {'company_research_enabled': False}))
            return rating_response(request)
        if change == 'disable_auto':
            store.enqueue(alice, 'evaluate')
            with httpx.Client(transport=httpx.MockTransport(transport)) as client:
                assert execute_run(store, vault, store.claim(), client=client) == 'complete'
        else:
            run_research(store, vault, alice, company, transport)
        assert not store.db.execute("SELECT 1 FROM company_observations WHERE source_url LIKE '%comparably%'").fetchone()
        expected = 2 if change == 'disable_source' else 0
        assert store.db.execute("SELECT COUNT(*) FROM company_observations WHERE source_url LIKE '%indeed%' OR source_url LIKE '%levels%'").fetchone()[0] == expected
        assert store.spending(alice) >= .018


@pytest.mark.parametrize('source,text,field', [
    ('indeed', 'Overall rating\n\n3.7\n\nBased on 3 reviews', 'overall_rating'),
    ('comparably', 'Overall Culture\nA grade\nBased on 250 employee ratings', 'culture_rating'),
])
def test_unstructured_review_tables_and_letter_grades_remain_quoted_without_numeric_invention(platform, source, text, field):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        block = next(b for b in data['sources'] if b['source'] == source)
        block['observations'] = [Observation(field=field, text=text, source_url=PROFILES[source], source_kind='employee_reviews').model_dump(mode='json')]
        next(c['url_citation'] for c in envelope['choices'][0]['message']['annotations'] if c['url_citation']['url'] == PROFILES[source])['content'] = text
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'complete'
        fact = store.db.execute('SELECT * FROM company_observations WHERE source_url=?', (PROFILES[source],)).fetchone()
        assert fact['text'] == text and fact['value'] is None and fact['scale'] is None and fact['review_count'] is None


def test_budget_exhaustion_after_official_stage_keeps_accepted_facts_and_no_empty_lookups(platform):
    db, vault, alice, bob, company = setup(platform, company_research_budget=.04)
    calls = []
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router(calls))[0] == 'partial'
        assert len(calls) == 2
        assert store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0] == 2
        assert store.db.execute("SELECT status FROM company_research_attempts").fetchone()[0] == 'budget'
        assert store.db.execute('SELECT COUNT(*) FROM company_source_checks').fetchone()[0] == 1


def test_pipeline_completes_job_verification_when_every_company_source_is_missing(platform):
    db, vault, alice, bob, company = setup(platform, screening='llm', company_research_enabled=True)
    calls = []
    research = router(calls, {s: 'not_found' for s in SOURCE_IDS}, official_missing=True)
    def transport(request):
        return research(request) if is_research_request(json.loads(request.content)) else reply(request)
    with Store(db) as store:
        store.enqueue(alice, 'evaluate')
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, vault, store.claim(), client=client) == 'complete'
        job = inbox(store, alice)[0]
        assert len(calls) == 3 and not job['pending']
        assert all(f['value'] is None for f in job['assessment']['findings'] if f['criterion_id'].startswith('company_'))


def test_salary_reports_cannot_establish_vacancy_salary_or_hiring_eligibility():
    from job_radar.platform.models import Settings
    settings = Settings()
    result = validated(Assessment(findings=[Finding(criterion_id='location', value='met', evidence=['ce1_compensation']),
                                           Finding(criterion_id='compensation_fit', value=9, evidence=['ce1_compensation'])]),
                       settings, {'p0': '{}', 'ce1_compensation': QUOTES['levels']})
    findings = {f.criterion_id: f for f in result.findings}
    assert findings['location'].value == 'unknown' and findings['compensation_fit'].value is None


def test_expired_official_fact_missing_on_refresh_does_not_repeat_paid_research(platform):
    db, vault, alice, bob, company = setup(platform)
    with Store(db) as store:
        run_research(store, vault, alice, company, router([]))
        with store.db:
            store.db.execute("UPDATE company_observations SET expires_at='2000-01-01' WHERE field='engineering'")
        def refresh(request):
            return research_response(request, lambda data, env: data.update(observations=[]))
        assert run_research(store, vault, alice, company, refresh)[0] == 'complete'
        assert not store.db.execute("SELECT active FROM company_observations WHERE field='engineering'").fetchone()[0]
        assert run_research(store, vault, alice, company, lambda r: pytest.fail('expired fact caused repeated paid refresh'))[0] == 'complete'


@pytest.mark.parametrize('quote', ['Acme Compensation score: 84/100 or higher worldwide.',
                                 'Previously Acme Compensation score: 84/100 worldwide.',
                                 'Some teams report Compensation score: 84/100 worldwide.'])
def test_qualified_metric_extracts_never_become_exact_current_aggregate_values(platform, quote):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        block = next(b for b in data['sources'] if b['source'] == 'comparably')
        block['observations'][0].update(text=quote, review_count=None)
        next(c['url_citation'] for c in envelope['choices'][0]['message']['annotations'] if c['url_citation']['url'] == PROFILES['comparably'])['content'] = quote
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] in {'complete', 'partial'}
        fact = store.db.execute('SELECT * FROM company_observations WHERE source_url=?', (PROFILES['comparably'],)).fetchone()
        assert fact is None or fact['text'] == quote and fact['value'] is None and fact['scale'] is None


def extract(source, quote, content, company='Acme', website=OFFICIAL, profile=None, title=None, **metadata):
    from types import SimpleNamespace
    from job_radar.platform.models import Settings
    url = profile or PROFILES[source]
    observation = {'field': 'compensation' if source == 'levels' else 'compensation_rating', 'text': quote,
                   'source_url': url, 'source_kind': 'public_reporting' if source == 'levels' else 'employee_reviews', **metadata}
    envelope = {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({'sources': [
        {'source': source, 'status': 'found', 'profile_url': url, 'observations': [observation]}]}),
        'annotations': [{'type': 'url_citation', 'url_citation': {'url': url,
            'title': title or ('Acme Salaries' if source == 'levels' else 'Acme Reviews'), 'content': content}}]}}]}
    evaluator = SimpleNamespace(settings=Settings(), request=lambda *args: envelope)
    return company_ratings.validate_ratings(evaluator, {'source_name': company, 'website': website}, [source], envelope)[source]


@pytest.mark.parametrize('long', [False, True])
def test_salary_cannot_drop_surrounding_role_location_pay_kind_or_equity(long):
    heading = 'Acme salaries: Senior Software Engineer L6, United States, annual TOTAL compensation including equity.'
    quote = 'Median salary is $260,000.'
    content = heading + '\n\n' + ('Additional pay methodology. ' * 25 if long else '') + '\n\n' + quote
    result = extract('levels', quote, content)
    assert result['status'] == 'found'
    item = result['observations'][0]
    assert all(token in item.text + item.source_context for token in ('L6', 'United States', 'TOTAL', 'equity'))
    assert item.value is None
    assert 'Acme Salaries' in item.source_context and content in item.source_context


def test_parent_company_profile_cannot_supply_subsidiary_rating():
    content = ('Acme Inc. at acme-parent.example.com is the US parent of Acme GmbH at acme-germany.example.com.\n\n'
               'Compensation score: 84/100 worldwide.')
    result = extract('comparably', 'Compensation score: 84/100 worldwide.', content,
                     company='Acme GmbH', website='https://acme-germany.example.com/', value=84, scale=100, scope='worldwide')
    assert result['status'] != 'found' and result['observations'] == []


@pytest.mark.parametrize('website,accepted', [('https://acme-germany.example.com/', True), ('https://parent.example.com/', False)])
def test_shortened_legal_name_requires_primary_website_binding(website, accepted):
    quote = 'Compensation score: 84/100, based on 250 ratings worldwide.'
    result = extract('comparably', quote, 'Employer: Acme GmbH\nWebsite: ' + website + '\n\n' + quote,
                     company='Acme GmbH', website='https://acme-germany.example.com/', value=84, scale=100, scope='worldwide')
    assert (result['status'] == 'found') == accepted


def test_shared_website_alone_does_not_bind_a_shortened_legal_employer_name():
    quote = 'Compensation score: 84/100, based on 250 ratings worldwide.'
    result = extract('comparably', quote, 'Website: ' + OFFICIAL + '\n\n' + quote,
                     company='Acme GmbH', value=84, scale=100, scope='worldwide')
    assert result['status'] != 'found'


@pytest.mark.parametrize('reviewer', ['Jane Doe (Engineer, Berlin)', 'Anonymous employee', 'Current employee, engineering'])
@pytest.mark.parametrize('value', [None, 1])
def test_individual_review_attribution_cannot_become_shared_aggregate_evidence(reviewer, value):
    quote = 'Pay and benefits rating: 1 out of 5.'
    result = extract('indeed', quote, reviewer + ': ' + quote, value=value, scale=5 if value else None)
    assert result['status'] != 'found' and result['observations'] == []


@pytest.mark.parametrize('failure', ['second_observation', 'second_lookup', 'official_lookup'])
def test_rollback_attempt_counts_and_source_outcomes_match_only_committed_facts(platform, failure):
    db, vault, alice, bob, company = setup(platform)
    triggers = {
        'second_observation': "BEFORE INSERT ON company_observations WHEN NEW.field='compensation_rating'",
        'second_lookup': "BEFORE INSERT ON company_source_checks WHEN NEW.source='comparably'",
        'official_lookup': "BEFORE INSERT ON company_source_checks WHEN NEW.source='official'",
    }
    with Store(db) as store:
        with store.db:
            store.db.execute('CREATE TRIGGER synthetic_failure ' + triggers[failure] + " BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
        assert run_research(store, vault, alice, company, router([]))[0] == 'failed'
        actual = store.db.execute('SELECT COUNT(*) FROM company_observations').fetchone()[0]
        attempt = dict(store.db.execute('SELECT * FROM company_research_attempts').fetchone())
        assert attempt['observations'] == actual == (0 if failure == 'official_lookup' else 2)
        assert json.loads(attempt['sources_json']) == ({} if failure == 'official_lookup' else {'official': {'status': 'found', 'observations': 2, 'products': 1}})


def test_duplicate_metric_versions_in_one_source_are_rejected_independently(platform):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        block = next(b for b in data['sources'] if b['source'] == 'indeed')
        block['observations'] *= 2
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'partial'
        assert store.db.execute("SELECT status FROM company_source_checks WHERE source='indeed'").fetchone()[0] == 'invalid'
        assert store.db.execute("SELECT COUNT(*) FROM company_observations WHERE source_url LIKE '%levels%'").fetchone()[0] == 1


def test_long_salary_context_is_persisted_supplied_to_evaluation_and_escaped_in_dashboard(platform):
    db, vault, alice, bob, company = setup(platform)
    context = 'Acme pay data for Staff Engineer L6, United States, annual total compensation including equity.\n\n'
    context += 'Additional compensation methodology. ' * 20
    context += '\n\n' + QUOTES['levels'] + '\n\n<script>untrusted_source()</script>'
    def mutate(data, envelope):
        next(c['url_citation'] for c in envelope['choices'][0]['message']['annotations'] if c['url_citation']['url'] == PROFILES['levels'])['content'] = context
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'complete'
        item = store.db.execute("SELECT * FROM company_observations WHERE field='compensation'").fetchone()
        assert context in item['source_context'] and 'Acme Salaries' in item['source_context']
        assert any(context in json.loads(s['text']).get('source_context', '') for s in store.company_sources(alice, 'Acme') if s['id'].endswith('_compensation'))
    with TestClient(create_app(db, platform[1])) as client:
        sign_in(client)
        page = client.get('/companies/1').text
        assert 'Source context' in page and 'Staff Engineer L6' in page
        assert '<script>untrusted_source()' not in page and '&lt;script&gt;untrusted_source()' in page


@pytest.mark.parametrize('separator', ['\n\n', '. ', '\n\nReview of Acme\n\n'])
@pytest.mark.parametrize('numeric', [False, True])
def test_individual_attribution_in_other_paragraphs_cannot_become_aggregate(separator, numeric):
    quote = 'Pay and benefits rating: 1 out of 5.'
    result = extract('indeed', quote, 'Jane Doe (Engineer, Berlin)' + separator + quote,
                     **({'value': 1, 'scale': 5} if numeric else {}))
    assert result['status'] != 'found' and result['observations'] == []


@pytest.mark.parametrize('quote', ['Pay and benefits rating: 1 out of 5, reviewed by Jane Doe (Engineer, Berlin).',
                                 'Pay and benefits rating: 1 out of 5\nJane Doe (Engineer, Berlin)'])
def test_aggregate_looking_metric_cannot_share_reviewer_identity(platform, quote):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        block = next(b for b in data['sources'] if b['source'] == 'indeed')
        block['observations'][0].update(field='compensation_rating', text=quote, value=None, scale=None, review_count=None, scope='')
        next(c['url_citation'] for c in envelope['choices'][0]['message']['annotations'] if c['url_citation']['url'] == PROFILES['indeed'])['content'] = quote
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'complete'
        assert not any('Jane Doe' in source['text'] for source in store.company_sources(bob, 'Acme'))

        assert store.db.execute("SELECT status FROM company_source_checks WHERE source='indeed'").fetchone()[0] == 'insufficient'
        assert run_research(store, vault, alice, company, lambda r: pytest.fail('attributed review must be negative-cached'))[0] == 'complete'

@pytest.mark.parametrize('source,url', [('indeed', 'https://www.indeed.com/cmp/Acme/reviews/review-by-jane-doe'),
                                      ('comparably', 'https://www.comparably.com/companies/acme/reviews/123456')])
def test_individual_review_urls_are_not_aggregate_profile_sources(source, url):
    with pytest.raises(ValueError):
        company_ratings.profile_url(url, source, 'Acme')


def test_table_escaping_cannot_remove_salary_qualifiers_from_actual_evaluation_passage(platform):
    from job_radar.platform.evaluation import context
    from job_radar.platform.models import Settings
    db, vault, alice, bob, company = setup(platform)
    scope = 'Senior Software Engineers in compensation survey cohorts across company engineering teams in the United States and Canada'
    quote = ('Median annual salary range is USD 180,000 to 300,000 for ' + scope
             + ', based on survey samples for levels L3, L4, L5, L6, L7 and L8 with separately reported components for base, bonus and stock and with pay data grouped into regions, engineering disciplines and management tracks according to the selected employer profile and survey year')
    ending = '\n\nAll amounts are TOTAL compensation including equity, United States only.'
    prefix = 'Acme salaries\n' + 'L3\nL4\nL5\nL6\n' * 200
    content = prefix[:2000-len(quote)-len(ending)-2] + '\n\n' + quote + ending
    assert len(content) == 2000
    item = extract('levels', quote, content, scope=scope)['observations'][0]
    with Store(db) as store:
        save_observation(store, company['id'], None, item)
        sources = store.company_sources(alice, 'Acme')
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        passage = next(v for k, v in context(job, Settings(), sources)['passages'].items() if k.endswith('_compensation'))
        assert 'All amounts are TOTAL compensation including equity, United States only.' in passage


@pytest.mark.parametrize('attribution', ['Individual review\nAuthor: Jane Doe', 'By Jane Doe — Software Engineer, Berlin',
                                       'Individual employee review\nJane Doe — Engineer, Berlin'])
def test_even_sampled_metrics_cannot_be_taken_from_individual_review_byline(attribution):
    quote = 'Compensation score: 20/100, based on 250 ratings.'
    result = extract('comparably', quote, attribution + '\n\n' + quote, value=20, scale=100)
    assert result['status'] != 'found' and result['observations'] == []


@pytest.mark.parametrize('conflict', ['Acme Inc. is the parent company of Acme GmbH. Ratings on this profile describe Acme Inc. only.',
                                    'This profile covers Acme Inc., not Acme GmbH.'])
@pytest.mark.parametrize('exact', [False, True])
def test_matching_website_cannot_override_explicit_entity_conflicts(conflict, exact):
    quote = 'Compensation score: 20/100, based on 250 ratings.'
    content = 'Website: ' + OFFICIAL + '\n\n' + conflict + '\n\n' + quote
    result = extract('comparably', quote, content, company='Acme GmbH', value=20, scale=100,
                     profile='https://www.comparably.com/companies/acme-gmbh' if exact else None,
                     title='Acme GmbH Reviews' if exact else None)
    assert result['status'] != 'found' and result['observations'] == []


@pytest.mark.parametrize('source', ['indeed', 'comparably'])
@pytest.mark.parametrize('sample', ['', ', based on 0 ratings'])
def test_unsampled_or_zero_sample_workplace_scores_are_not_aggregate_evidence(source, sample):
    quote = ('Pay and benefits rating: 1 out of 5' if source == 'indeed' else 'Compensation score: 20/100') + sample + '.'
    result = extract(source, quote, quote, value=1 if source == 'indeed' else 20, scale=5 if source == 'indeed' else 100)
    assert result['status'] != 'found'


@pytest.mark.parametrize('prose', [
    'Ratings apply to Acme Inc., not to Acme GmbH.',
    'Acme GmbH is an affiliate of Acme Inc. These ratings cover Acme Inc.',
    'Acme GmbH is part of the Acme Group. These ratings cover the group.',
    'Company name: Acme Inc.\nThe listed website is shared with Acme GmbH.',
    'Acme Inc. is the holding company for Acme GmbH. These ratings cover Acme Inc.',
    'Acme GmbH is a sister company of Acme Inc. These ratings cover Acme Inc.',
    'Employee review\nWritten by Jane Doe — Software Engineer, Berlin',
    'Employee review\nJane Doe — Software Engineer, Berlin',
    'Review written by Jane Doe\nSoftware Engineer, Berlin',
    'Author\nJane Doe\nSoftware Engineer, Berlin',
    'Historical data for another employer follows.',
    'The following score concerns a competitor.',
])
def test_unmodeled_citation_prose_cannot_qualify_a_shared_metric(prose):
    quote = 'Compensation score: 20/100, based on 250 ratings.'
    result = extract('comparably', quote, 'Website: ' + OFFICIAL + '\n\n' + prose + '\n\n' + quote,
                     company='Acme GmbH', profile='https://www.comparably.com/companies/acme-gmbh',
                     title='Acme GmbH Reviews', value=20, scale=100, review_count=250)
    assert result['status'] != 'found' and not result['observations']


def test_normal_uninterpretable_review_context_completes_as_no_usable_evidence(platform):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        for citation in envelope['choices'][0]['message']['annotations']:
            if 'levels.fyi' not in citation['url_citation']['url']:
                citation['url_citation']['content'] = 'Additional context cannot be interpreted safely.\n\n' + citation['url_citation']['content']
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'complete'
        assert store.db.execute("SELECT COUNT(*) FROM company_source_checks WHERE source IN ('indeed','comparably') AND status='insufficient'").fetchone()[0] == 2
        assert not any('ratings' in s['text'] or 'reviews' in s['text'] for s in store.company_sources(bob, 'Acme'))
        assert run_research(store, vault, alice, company, lambda r: pytest.fail('unusable context repeated before cache expiry'))[0] == 'complete'


def test_foreign_employer_scope_cannot_be_published_as_a_geographic_or_team_scope():
    quote = 'Compensation score: 20/100, based on 250 ratings for Acme Inc.'
    result = extract('comparably', quote, quote, value=20, scale=100, review_count=250, scope='Acme Inc')
    assert result['status'] != 'found'


@pytest.mark.parametrize('source', ['comparably', 'levels'])
def test_oversized_provider_excerpt_is_rejected_instead_of_losing_its_tail(source):
    quote = 'Compensation score: 20/100, based on 250 ratings.' if source == 'comparably' else 'Median salary is USD 100,000.'
    content = quote + '\n\n' + 'Acme\n' * 400 + 'This last qualifier changes the subject.'
    assert len(content) > 2000
    result = extract(source, quote, content, **({'value': 20, 'scale': 100} if source == 'comparably' else {}))
    assert result['status'] != 'found' and not result['observations']


@pytest.mark.parametrize('source', ['comparably', 'levels'])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('difference', ['body', 'title', 'oversized', 'missing_content'])
def test_differing_duplicate_citations_are_unusable_in_either_order(source, reverse, difference):
    from types import SimpleNamespace
    from job_radar.platform.models import Settings
    url, quote = PROFILES[source], QUOTES[source]
    citation = {'url': url, 'title': 'Acme Salaries' if source == 'levels' else 'Acme Reviews', 'content': quote}
    other = dict(citation)
    if difference == 'body':
        other['content'] += '\n\nThis figure is total compensation for another country and cohort.'
    elif difference == 'title':
        other['title'] += ' — United States Staff Engineer L6'
    elif difference == 'oversized':
        other['content'] += ' Qualifying context.' * 150
    else:
        other.pop('content')
    citations = [citation, other] if reverse else [other, citation]
    item = {'field': 'compensation' if source == 'levels' else 'compensation_rating', 'text': quote,
            'source_kind': 'public_reporting' if source == 'levels' else 'employee_reviews', 'source_url': url,
            'scope': 'Germany' if source == 'levels' else 'worldwide'}
    if source != 'levels':
        item.update(value=84, scale=100, review_count=250)
    envelope = {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({'sources': [
        {'source': source, 'status': 'found', 'profile_url': url, 'observations': [item]}]}),
        'annotations': [{'type': 'url_citation', 'url_citation': c} for c in citations]}}]}
    evaluator = SimpleNamespace(settings=Settings(), request=lambda *args: envelope)
    result = company_ratings.validate_ratings(evaluator, {'source_name': 'Acme', 'website': OFFICIAL}, [source], envelope)[source]
    assert result['status'] == 'insufficient' and not result['observations']


@pytest.mark.parametrize('duplicate_url', ['profile', 'observation'])
def test_duplicate_context_cannot_publish_but_identical_copies_are_accepted(platform, duplicate_url):
    db, vault, alice, bob, company = setup(platform)
    def mutate(data, envelope):
        block = next(b for b in data['sources'] if b['source'] == 'comparably')
        citations = envelope['choices'][0]['message']['annotations']
        original = next(c for c in citations if 'comparably' in c['url_citation']['url'])
        identical = deepcopy(original)
        citations.append(identical)
        if duplicate_url == 'observation':
            # Root profile identity can be separate from the cited metric URL.
            original['url_citation']['url'] += '/compensation'
            identical['url_citation']['url'] += '/compensation'
            block['observations'][0]['source_url'] = original['url_citation']['url']
            profile = deepcopy(original)
            profile['url_citation']['url'] = block['profile_url']
            citations.append(profile)
        conflicting = deepcopy(original)
        conflicting['url_citation']['content'] = 'Results for a different employer.\n\n' + conflicting['url_citation']['content']
        citations.insert(0, conflicting)
        # Repeated identical contexts for another source are harmless.
        citations.append(deepcopy(next(c for c in citations if 'indeed' in c['url_citation']['url'])))
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router([], mutate=mutate))[0] == 'partial'
        assert store.db.execute("SELECT status FROM company_source_checks WHERE source='comparably'").fetchone()[0] == 'invalid'
        assert not any('comparably' in s['source_url'] for s in store.company_sources(bob, 'Acme'))
        assert store.db.execute("SELECT COUNT(*) FROM company_source_checks WHERE source IN ('indeed','levels') AND status='found'").fetchone()[0] == 2
        from types import SimpleNamespace
        assert company_research.enrich(store, SimpleNamespace(user_id=alice, settings=store.settings(alice)), company) == 'deferred'
        assert store.spending(alice) == .018


@pytest.mark.parametrize('residual', ['\nBerlin', '\n\n[Other page](https://example.com/)',
                                     '\n\nReview by Jane Doe', '\n\nThis profile covers a parent company.'])
def test_unmodeled_context_completes_and_reuses_negative_cache(platform, residual):
    db, vault, alice, bob, company = prepare(platform, company_research_sources=['comparably'])
    calls = []
    def mutate(data, envelope):
        block = data['sources'][0]
        quote = QUOTES['comparably'].rstrip('.')
        block['observations'][0]['text'] = quote
        citation = next(c['url_citation'] for c in envelope['choices'][0]['message']['annotations'] if 'comparably' in c['url_citation']['url'])
        citation['content'] = quote + residual
    with Store(db) as store:
        assert run_research(store, vault, alice, company, router(calls, mutate=mutate, official_missing=True))[0] == 'complete'
        assert store.db.execute("SELECT status FROM company_source_checks WHERE source='comparably'").fetchone()[0] == 'insufficient'
        assert not store.db.execute('SELECT 1 FROM company_observations').fetchone()
        assert run_research(store, vault, alice, company, lambda r: pytest.fail('ordinary miss retried'))[0] == 'complete'
        assert len(calls) == 4 and store.spending(alice) == .018


def test_salary_title_qualifiers_are_preserved_alongside_the_complete_body():
    quote = 'Median salary is USD 260,000.'
    title = 'Acme Salaries — Staff Software Engineer L6, United States, Total compensation'
    result = extract('levels', quote, quote, title=title)
    assert result['status'] == 'found'
    assert title in result['observations'][0].source_context and quote in result['observations'][0].source_context


def test_unrecognized_review_title_qualifier_is_ordinary_unknown():
    quote = 'Compensation score: 84/100, based on 250 ratings.'
    result = extract('comparably', quote, quote, title='Acme Reviews — parent group results', value=84, scale=100)
    assert result['status'] == 'insufficient' and not result['observations']
