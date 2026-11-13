"""Personal company judgments stay private, local and separate from evidence."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.platform import companies
from job_radar.platform.companies import CompanyMarks
from job_radar.platform.evaluation import evaluation_key, screening_key
from job_radar.platform.models import Assessment, Finding
from job_radar.platform.queue import plan_queue
from job_radar.platform.security import Vault
from job_radar.platform.service import inbox, notify, record_result, save_evaluation
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def assessed(store, user):
    settings = store.settings(user)
    settings.criteria = [c for c in settings.criteria if c.id in {'technical_fit', 'company_engineering'}]
    store.save_settings(user, settings)
    assessment = Assessment(findings=[Finding(criterion_id='technical_fit', value=6),
                                      Finding(criterion_id='company_engineering', value=2)])
    for row in store.db.execute('SELECT * FROM jobs').fetchall():
        job = dict(row)
        save_evaluation(store, user, job, evaluation_key(job, settings, []), assessment, settings)
    return settings, assessment


@pytest.mark.parametrize('ratings', [
    {'location': 10}, {'company_engineering': True}, {'company_engineering': '8'},
    {'company_engineering': None}, {'company_engineering': -1}, {'company_engineering': 11},
    {'company_engineering': float('nan')}, {'company_engineering': float('inf')},
])
def test_invalid_company_ratings_rejected(ratings):
    with pytest.raises(ValidationError):
        CompanyMarks(ratings=ratings)


def test_marks_keep_zero_unknown_and_bounded_labels():
    item = CompanyMarks(labels=[' B2B ', 'b2b', 'Startup'], ratings={'company_engineering': 0, 'company_prestige': 'unknown'})
    assert item.labels == ['b2b', 'startup']
    assert item.ratings == {'company_engineering': 0, 'company_prestige': 'unknown'}
    for labels in [['x' * 61], [' '], [str(i) for i in range(21)]]:
        with pytest.raises(ValidationError):
            CompanyMarks(labels=labels)


def test_personal_ratings_are_not_effective_overrides(platform):
    path, _, alice, _ = platform
    with Store(path) as store:
        settings, assessment = assessed(store, alice)
        companies.save_marks(store, alice, 1, CompanyMarks(ratings={'company_engineering': 0}))
        current=inbox(store,alice)[0]
        assert current['ranking']['match']==6 and current['company_tier'] is None
        assert not current['effective_overrides']
        assert not plan_queue(store,alice,settings).selected


def test_marks_annotate_all_employer_jobs_without_changing_rank_or_ai_cache(platform, payload):
    path, _, alice, bob = platform
    with Store(path) as store:
        raw = payload | {'public_slug': 'second-employer-role'}
        store.upsert(normalize(WireJob.model_validate(raw), raw), 'S01')
        store.db.commit()
        settings, _ = assessed(store, alice)
        assessed(store, bob)
        jobs = [dict(r) for r in store.db.execute('SELECT * FROM jobs')]
        keys = [(evaluation_key(j, settings, []), screening_key(j, settings, [])) for j in jobs]
        companies.save_marks(store, alice, 1, CompanyMarks(labels=['favourite'], notes='Personal judgment, no URL.', ratings={'company_engineering': 10}))
        mine, theirs = inbox(store, alice), inbox(store, bob)
        assert len(mine) == 2
        assert all(j['ranking']['match'] == 6 and j['company_tier'] is None for j in mine)
        assert all(j['ranking']['match'] == 6 and j['company_marks']['labels'] == [] for j in theirs)
        assert all(not j['pending'] and not j['stale'] for j in mine)
        assert not plan_queue(store, alice, settings).selected
        assert not store.db.execute('SELECT 1 FROM user_jobs').fetchone()
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        for job, key in zip(jobs, keys):
            sources = store.company_sources(alice, job['company'], job['id'])
            assert sources == []
            assert (evaluation_key(job, settings, sources), screening_key(job, settings, sources)) == key


def test_old_company_and_vacancy_ratings_cannot_change_match_or_queue(platform):
    path, _, alice, _ = platform
    with Store(path) as store:
        settings, assessment = assessed(store, alice)
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        for company_value, expected, tier in [(0, 6, None), ('unknown', 6, None), (10, 6, None)]:
            companies.save_marks(store, alice, 1, CompanyMarks(ratings={'company_engineering': company_value}))
            current = inbox(store, alice)[0]
            assert current['ranking']['match'] == expected
            assert current['company_tier'] == tier
            plan = plan_queue(store, alice, settings)
            assert plan.items[0].priority == pytest.approx(expected * 2 ** (-(plan.items[0].queue['age_days'] or 0) / 30))
        with store.db:
            store.db.execute("INSERT INTO user_jobs VALUES (?,1,'new','','[]',?,NULL,'2026-11-12')", (alice, json.dumps({'company_engineering': 0})))
        assert inbox(store, alice)[0]['company_tier'] is None
        with store.db:
            store.db.execute("UPDATE user_jobs SET overrides_json=? WHERE user_id=?", (json.dumps({'company_engineering': 'unknown'}), alice))
        assert inbox(store, alice)[0]['company_tier'] is None
        with store.db:
            store.db.execute("UPDATE user_jobs SET overrides_json='{}' WHERE user_id=?", (alice,))
        companies.save_marks(store, alice, 1, CompanyMarks())
        assert inbox(store, alice)[0]['company_tier'] is None


def test_private_association_and_alias_choose_marks_without_parent_inheritance(platform):
    path, _, alice, bob = platform
    with Store(path) as store:
        with store.db:
            other = store.db.execute("INSERT INTO companies (source_name,updated_at) VALUES ('Other employer','2026-11-12')").lastrowid
            store.db.execute('UPDATE companies SET parent_id=? WHERE id=1', (other,))
        companies.save_marks(store, alice, other, CompanyMarks(labels=['parent'], ratings={'company_engineering': 9}))
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        assert companies.job_marks(store, alice, job)['ratings'] == {}
        companies.link_job(store, alice, job['id'], other)
        assert companies.job_marks(store, alice, job)['labels'] == ['parent']
        assert companies.job_marks(store, bob, job)['ratings'] == {}
        with store.db:
            store.db.execute('DELETE FROM company_job_links WHERE user_id=?', (alice,))
            store.db.execute('INSERT INTO company_aliases VALUES (?,?)', (job['company'], other))
        assert companies.job_marks(store, alice, job)['ratings'] == {'company_engineering': 9}
        assert companies.job_marks(store, bob, job)['ratings'] == {}


def test_company_form_private_validation_search_export_and_no_work(platform):
    path, key, alice, bob = platform
    with TestClient(create_app(path, key)) as client:
        assert client.post('/companies/1/marks', data={}).status_code == 200  # Redirects to login.
        csrf = sign_in(client)
        data = {'csrf': csrf, 'labels': 'favourite, B2B', 'notes': '<script>private employer opinion</script>',
                'rating_company_engineering': '8.5', 'rating_company_prestige': 'unknown', 'rating_location': '10', 'user_id': bob}
        assert client.post('/companies/1/marks', data=data | {'csrf': ''}).status_code == 403
        assert client.post('/companies/1/marks', data=data, headers={'origin': 'https://attacker.example'}).status_code == 403
        for value in ['nan', 'inf', '-1', '10.1', 'bad']:
            assert client.post('/companies/1/marks', data=data | {'rating_company_engineering': value}).status_code == 400
        assert client.post('/companies/99999/marks', data=data).status_code == 404
        assert client.post('/companies/1/marks', data=data).status_code == 200
        page = client.get('/companies/1').text
        assert '&lt;script&gt;private employer opinion&lt;/script&gt;' in page
        assert '<script>private employer opinion' not in page
        assert 'Acme' in client.get('/companies?q=favourite').text
        assert client.get('/?label=favourite').text.count('class="job-card"') == 1
        export = client.get('/export').json()[0]
        assert export['company_marks']['ratings'] == {'company_engineering': 8.5, 'company_prestige': 'unknown'}
        assert 'company_engineering' not in export['effective_overrides']
        assert export['overrides'] == {}
        client.post('/logout', data={'csrf': csrf})
        sign_in(client, 'bob@example.test')
        assert 'private employer opinion' not in client.get('/companies/1').text
        assert 'favourite' not in client.get('/companies').text
        assert client.get('/?label=favourite').text.count('class="job-card"') == 0
        assert client.get('/companies?q=favourite').text.count('class="job-card"') == 0
        assert client.get('/export').json()[0]['company_marks']['ratings'] == {}
    with Store(path) as store:
        assert companies.marks(store, alice, 1)['labels'] == ['favourite', 'b2b']
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


def test_runs_and_telegram_keep_annotations_immutable_without_affecting_ranking(platform):
    path, key, alice, _ = platform
    with Store(path) as store:
        settings, assessment = assessed(store, alice)
        settings.telegram_enabled, settings.telegram_chat, settings.notification_min = True, '123456', 5.5
        vault = Vault(key)
        store.save_secret(alice, 'telegram', 'fake-bot-token', vault)
        companies.save_marks(store, alice, 1, CompanyMarks(labels=['favourite'], ratings={'company_engineering': 10}))
        run_id = store.enqueue(alice, 'notify')
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        record_result(store, alice, run_id, job, assessment, settings)
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={'ok': True, 'result': {'message_id': 1}}))) as client:
            delivery = notify(store, vault, alice, run_id, settings, {}, 'complete', client)
        assert delivery['status'] == 'sent'
        payload = json.loads(delivery['payload_json'])
        assert payload['jobs'][0]['match'] == 6
        assert payload['jobs'][0]['company_marks']['ratings'] == {'company_engineering': 10}
        before = store.run_results(alice, run_id)
        companies.save_marks(store, alice, 1, CompanyMarks(ratings={'company_engineering': 0}))
        assert inbox(store, alice)[0]['ranking']['match'] == 6
        assert store.run_results(alice, run_id) == before
        assert before[0]['match'] == 6
        assert json.loads(store.db.execute('SELECT payload_json FROM deliveries').fetchone()[0]) == payload
    with TestClient(create_app(path, key)) as client:
        sign_in(client)
        page = client.get('/runs/' + run_id)
        assert page.status_code == 200
        assert '(company rating)' not in page.text
        assert 'unverified posting claims' in page.text
