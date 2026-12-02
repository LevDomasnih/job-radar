"""Overview counts agree with their private decision and application lists."""
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from job_radar.platform import applications
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import destination
from test_application_tracker import state, change
from test_dashboard import platform, sign_in
from test_opportunity_workspaces import add_job, cards, evaluate


@pytest.fixture
def overview_pool(platform, row, monkeypatch):
    monkeypatch.setattr(applications, 'today', lambda *_args, **_kwargs: '2026-11-19')
    db, _, alice, bob = platform
    names = ['selected-position', 'review-position', 'saved-position', 'ignored-position',
             'old-match', 'stale-match', 'preliminary-match', 'applied-position',
             'screening-position', 'interview-position', 'open-offer', 'accepted-offer',
             'declined-offer', 'untracked-position', 'bob-private-position']
    with Store(db) as store:
        settings = store.settings(alice)
        settings.auto_reject = True
        store.save_settings(alice, settings)
        ids = {name: add_job(store, row, name) for name in names}
        for name in ['selected-position', 'saved-position', 'ignored-position', 'old-match', 'stale-match', 'applied-position']:
            evaluate(store, alice, ids[name])
        evaluate(store, alice, ids['review-position'], requirement='unknown')
        evaluate(store, alice, ids['preliminary-match'], stage='screened')
        with store.db:
            store.db.execute('UPDATE jobs SET content_hash=? WHERE id=?', ('changed', ids['stale-match']))
            store.db.execute('UPDATE jobs SET posted_at=? WHERE id=?', ('2020-01-01', ids['old-match']))
        state(store, alice, ids['saved-position'], 'want_to_apply')
        state(store, alice, ids['ignored-position'], 'ignore')
        for name, stage in [('applied-position', 'applied'), ('screening-position', 'screening'),
                            ('interview-position', 'interviewing'), ('open-offer', 'offer'),
                            ('accepted-offer', 'offer'), ('declined-offer', 'offer'),
                            ('untracked-position', 'applied')]:
            state(store, alice, ids[name])
            if stage != 'applied':
                change(store, alice, 'progress', ids[name], stage=stage)
        change(store, alice, 'details', ids['applied-position'], applied_on='', follow_up_on='2026-11-18')
        change(store, alice, 'details', ids['screening-position'], follow_up_on='2026-11-19')
        change(store, alice, 'details', ids['interview-position'], follow_up_on='2026-11-20')
        for name, outcome in [('accepted-offer', 'offer_accepted'), ('declined-offer', 'offer_declined')]:
            change(store, alice, 'details', ids[name], follow_up_on='2026-11-18')
            change(store, alice, 'close', ids[name], stage='offer', outcome=outcome, closed_on=applications.today())
        change(store, alice, 'details', ids['untracked-position'], follow_up_on='2026-11-18')
        state(store, alice, ids['untracked-position'], 'ignore')
        evaluate(store, bob, ids['bob-private-position'])
        state(store, bob, ids['bob-private-position'])
    return ids


def application_titles(response):
    return re.findall(r'class="application-title"[^>]*>([^<]+)</a>', response.text)


def test_decision_counts_match_lists_and_only_explicit_choices_clear_them(platform, overview_pool):
    db, key, alice, _ = platform
    selected = overview_pool['selected-position']
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        page = client.get('/overview')
        assert page.context['match_count'] == 3  # Includes older completed and posting-updated matches; stale results are preserved.
        assert page.context['review_count'] == 1 and page.context['shortlist_count'] == 1
        assert page.context['processing_now_count'] == 0 and page.context['processing_now_url'] == '/?view=pending'
        assert 'In processing now' in page.text and 'No evaluations running right now.' in page.text
        assert page.text.index('In processing now') < page.text.index('AI match') < page.text.index('Needs human review')
        pending_page = client.get('/?view=pending')
        assert '<h2 class="desktop-view-heading">Pending AI</h2>' in pending_page.text
        assert '<option value="/?view=pending" selected>Pending AI</option>' in pending_page.text
        with Store(db) as store:
            run_id = store.enqueue(alice, 'evaluate')
        queued_page = client.get('/overview')
        assert queued_page.context['processing_now_count'] == 2  # seed job + preliminary-match are pending; stale-match is not auto-requeued
        assert queued_page.context['processing_now_url'] == '/?view=pending'
        with Store(db) as store:
            store.claim()
            store.progress(run_id, {'pending': 1, 'evaluated': 1})
        running_page = client.get('/overview')
        assert running_page.context['processing_now_count'] == 1
        assert running_page.context['processing_now_url'] == '/?view=pending'
        assert 'Being evaluated in your active run.' in running_page.text
        with Store(db) as store, store.transaction():
            store.db.execute('DELETE FROM app_runs WHERE id=?', (run_id,))
        target = '/?view=match'
        assert set(cards(client.get(target))) == {'selected-position', 'old-match', 'stale-match'}
        assert set(cards(client.get('/?view=match&decision=waiting'))) == {'selected-position', 'old-match', 'stale-match'}
        assert cards(client.get('/?view=review')) == ['review-position']
        assert cards(client.get('/?view=review&decision=waiting')) == ['review-position']
        assert cards(client.get('/matches')) == ['saved-position']
        # Merely opening a position, including one already in Processed, makes no decision.
        client.get(f'/jobs/{selected}')
        assert client.get('/overview').context['match_count'] == 3
        assert client.get(target).context['decision']
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': '/?view=match&decision=waiting'}).status_code == 200
        assert parse_qs(urlsplit(str(client.get('/').url)).query)['decision'] == ['waiting']
        response = client.post(f'/jobs/{selected}/state', data={
            'csrf': csrf, 'state': 'want_to_apply', 'expected': 'new', 'return_to': target})
        assert response.status_code == 200 and set(cards(response)) == {'old-match', 'stale-match'}
        page = client.get('/overview')
        assert page.context['match_count'] == 2 and page.context['shortlist_count'] == 2
        # Default AI tabs exclude decided positions; decision=all opts into showing all decisions.
        assert 'selected-position' not in cards(client.get('/?view=match'))
        assert 'selected-position' in cards(client.get('/?view=match&decision=all'))
        assert destination(target) == target
        assert destination('/?view=match&decision=all') == '/?view=match&decision=all'
        assert destination('/?decision=invalid', '') == ''
        assert client.get('/?decision=invalid').status_code == 400
    with Store(db) as store:
        for table in ['app_runs', 'usage_ledger', 'deliveries', 'email_deliveries']:
            assert not store.db.execute('SELECT 1 FROM ' + table).fetchone()


def test_tracking_counts_use_current_open_stages_and_recorded_due_dates(platform, overview_pool):
    db, key, _, _ = platform
    with TestClient(create_app(db, key)) as client:
        sign_in(client)
        page = client.get('/overview')
        assert page.context['active_count'] == 4
        assert {stage['id']: stage['count'] for stage in page.context['application_stages_summary']} == {
            'applied': 1, 'screening': 1, 'interviewing': 1, 'offer': 1}
        assert page.context['followup_count'] == 2
        assert page.context['overdue_count'] == 1 and page.context['due_today_count'] == 1
        assert set(application_titles(client.get('/tracking?view=open'))) == {
            'applied-position', 'screening-position', 'interview-position', 'open-offer'}
        for stage, title in [('applied', 'applied-position'), ('screening', 'screening-position'),
                             ('interviewing', 'interview-position'), ('offer', 'open-offer')]:
            result = client.get('/tracking?view=open&stage=' + stage)
            assert application_titles(result) == [title]
        due = client.get('/tracking?view=followups')
        assert application_titles(due) == ['applied-position', 'screening-position']
        assert application_titles(client.get('/tracking?view=followups&q=screening')) == ['screening-position']
        # Existing Offer and closed history still retain accepted/declined offers.
        assert set(application_titles(client.get('/tracking?view=offer'))) == {'open-offer', 'accepted-offer', 'declined-offer'}
        assert set(application_titles(client.get('/tracking?view=closed'))) == {'accepted-offer', 'declined-offer'}
        sign_in(client, 'bob@example.test')
        page = client.get('/overview')
        assert page.context['match_count'] == page.context['review_count'] == page.context['shortlist_count'] == 0
        assert page.context['active_count'] == 1 and page.context['followup_count'] == 0
        assert application_titles(client.get('/tracking?view=open')) == ['bob-private-position']
        assert not application_titles(client.get('/tracking?view=followups'))
        assert not cards(client.get('/?view=review&decision=waiting'))
        with Store(db) as store:
            change(store, platform[3], 'close', overview_pool['bob-private-position'],
                   stage='applied', outcome='rejected', closed_on=applications.today())
        empty = client.get('/overview')
        assert empty.context['active_count'] == 0
        assert 'No applications yet.' not in empty.text
        assert application_titles(client.get('/tracking?view=closed')) == ['bob-private-position']


def test_new_destination_pagination_and_date_filters_preserve_open_scope(platform, row):
    db, key, alice, _ = platform
    with Store(db) as store:
        for index in range(26):
            job = add_job(store, row, 'open-' + str(index))
            state(store, alice, job)
            change(store, alice, 'details', job, applied_on=applications.today(), follow_up_on=applications.today())
    with TestClient(create_app(db, key)) as client:
        sign_in(client)
        for view in ['open', 'followups']:
            result = client.get('/tracking?view=' + view)
            assert result.context['filtered'] == 26 and len(application_titles(result)) == 24
            second = client.get('/tracking?view=' + view + '&page=2')
            assert second.context['filtered'] == 26 and len(application_titles(second)) == 2
            assert set(application_titles(result)).isdisjoint(application_titles(second))
            dated = client.get('/tracking?view=' + view + '&after=' + applications.today())
            assert dated.context['filtered'] == 26
