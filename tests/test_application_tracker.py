"""Owner boundaries, durable manual progress and honest cumulative cohorts."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from job_radar.platform import applications as tracker
from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.models import Assessment, Finding
from job_radar.platform.queue import plan_queue
from job_radar.platform.security import Vault
from job_radar.platform.results import save_evaluation
from job_radar.platform.store import Store
from job_radar.storage.repository import now
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def state(store, owner, job=1, value='applied'):
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        store.db.execute('INSERT INTO user_jobs(user_id,job_id,state,updated_at) VALUES (?,?,?,?) ON CONFLICT(user_id,job_id) DO UPDATE SET state=excluded.state', (owner, job, value, now()))
        tracker.sync_state(store, owner, job, value)


def change(store, owner, action, job=1, revision=None, **fields):
    revision = tracker.get(store, owner, job)['revision'] if revision is None else revision
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        tracker.update(store, owner, job, revision, action, fields)
    return tracker.get(store, owner, job, history=True)


def past(days):
    return (date.fromisoformat(tracker.today()) - timedelta(days=days)).isoformat()




def test_web_progress_ghosting_reopen_private_export_and_no_pipeline_side_effects(platform):
    path, key, alice, bob = platform
    with TestClient(create_app(path, key)) as client:
        assert client.get('/applications', follow_redirects=False).headers['location'].startswith('/login?next=')
        csrf = sign_in(client)
        response = client.post('/jobs/1/state', data={'csrf': csrf, 'state': 'applied', 'expected': 'new', 'return_to': '/jobs/1'})
        assert response.status_code == 200 and 'Open application' in response.text
        assert client.get('/applications').status_code == 200
        with Store(path) as store:
            record = tracker.get(store, alice, 1)
        base = {'csrf': csrf, 'revision': record['revision'], 'action': 'progress', 'stage': 'interviewing', 'stage_on': tracker.today(), 'user_id': bob}
        assert client.post('/jobs/1/application', data=base | {'csrf': 'wrong'}).status_code == 403
        assert client.post('/jobs/1/application', data=base, headers={'origin': 'https://attacker.example'}).status_code == 403
        assert client.post('/jobs/1/application', data=base).status_code == 200
        assert client.post('/jobs/1/application', data=base).status_code == 409
        record = client.get('/export').json()[0]['application']
        assert record['stage'] == 'interviewing' and set(record['milestones']) == {'applied', 'interviewing'}
        response = client.post('/jobs/1/application', data={'csrf': csrf, 'revision': record['revision'], 'action': 'close', 'stage': 'interviewing', 'outcome': 'ghosted', 'closed_on': tracker.today(), 'reason': '<script>private silence note</script>'})
        assert response.status_code == 200 and '&lt;script&gt;private silence note&lt;/script&gt;' in response.text
        assert '<script>private silence note</script>' not in response.text
        assert 'Ghosted' in client.get('/applications?view=closed').text
        assert client.get('/applications?view=insights').status_code == 200
        record = client.get('/export').json()[0]['application']
        assert record['outcome'] == 'ghosted' and record['events'][0]['action'] == 'close'
        assert client.post('/jobs/1/application', data={'csrf': csrf, 'revision': record['revision'], 'action': 'reopen'}).status_code == 200
        own = client.get('/export').json()[0]['application']
        assert own['outcome'] is None and own['stage'] == 'interviewing'
        assert own['milestones'] == record['milestones']
        with Store(path) as store:
            assert plan_queue(store, alice, store.settings(alice)).pending == 0
            for table in ['usage_ledger', 'app_runs', 'deliveries', 'email_deliveries']:
                assert not store.db.execute('SELECT 1 FROM ' + table).fetchone()
            assert tracker.get(store, bob, 1) is None
        csrf = sign_in(client, 'bob@example.test')
        assert 'private silence note' not in client.get('/applications?view=closed').text
        assert client.get('/export').json()[0]['application'] is None
        assert client.post('/jobs/1/application', data={'csrf': csrf, 'revision': own['revision'], 'action': 'reopen', 'user_id': alice}).status_code == 404
        assert client.post('/jobs/1/state', data={'csrf': csrf, 'state': 'applied', 'expected': 'new'}).status_code == 200
        assert client.get('/export').json()[0]['application']['stage'] == 'applied'


def test_cohort_funnel_skipped_stages_pending_and_outcome_attribution(platform, row):
    path, _, alice, _ = platform
    with Store(path) as store:
        for index in range(2, 9):
            store.upsert(row | {'public_slug': f'cohort-{index}'}, 'S01')
        store.db.commit()
        for job in range(1, 9):
            state(store, alice, job)
            change(store, alice, 'details', job, applied_on=past(20) if job == 7 else '' if job == 8 else past(10))
        for job, stage, outcome in [(2, 'screening', 'rejected'), (3, 'interviewing', 'ghosted'), (4, 'offer', 'offer_accepted'), (5, 'interviewing', None), (6, 'applied', 'ghosted'), (7, 'offer', 'offer_declined')]:
            if stage != 'applied':
                change(store, alice, 'progress', job, stage=stage, stage_on=past(8))
            if outcome:
                change(store, alice, 'close', job, stage=stage, outcome=outcome, closed_on=past(5))
        items = tracker.records(store, alice)
        cohort = tracker.cohort(items, past(15), past(9))
        stats = tracker.insights(cohort)
        assert stats['total'] == 6 and stats['active'] == 2
        assert [r['count'] for r in stats['funnel']] == [6, 4, 3, 1]
        assert [r['conversion'] for r in stats['funnel']] == [100, 66.7, 75, 33.3]
        assert stats['closed'][0]['counts']['ghosted'] == 1
        assert stats['closed'][1]['counts']['rejected'] == 1
        assert stats['closed'][2]['counts']['ghosted'] == 1
        assert stats['closed'][3]['counts']['offer_accepted'] == 1
        assert stats['median_interview_days'] == 2 and stats['interview_date_count'] == 2
        assert 'screening' not in tracker.get(store, alice, 4)['milestones']
        assert [r['count'] for r in tracker.insights(items)['funnel']] == [8, 5, 4, 2]
        assert tracker.insights([])['funnel'][0]['percent'] is None
        change(store, alice, 'reopen', 3)
        assert tracker.insights(tracker.cohort(tracker.records(store, alice), past(15)))['active'] == 3
    with TestClient(create_app(path, platform[1])) as client:
        sign_in(client)
        response = client.get('/applications?view=insights&after=' + past(15))
        assert response.status_code == 200
        assert '1 application with unknown dates excluded' in response.text
        assert client.get('/applications?view=insights&after=' + tracker.today() + '&before=' + past(5)).status_code == 400


@pytest.mark.parametrize('fields', [
    {'stage': 'unknown', 'stage_on': ''}, {'stage': 'screening', 'stage_on': '2026-02-30'},
    {'stage': 'screening', 'stage_on': '2999-01-01'}, {'stage': 'screening', 'stage_on': '2020-01-01'},
])
def test_invalid_or_inconsistent_progress_rolls_back_every_write(platform, fields):
    path, _, alice, _ = platform
    with Store(path) as store:
        state(store, alice)
        before = tracker.get(store, alice, 1, history=True)
        with pytest.raises(tracker.TrackerError):
            change(store, alice, 'progress', **fields)
        assert tracker.get(store, alice, 1, history=True) == before


def test_corrections_dates_closure_and_restoration_preserve_history(platform):
    path, _, alice, _ = platform
    with Store(path) as store:
        state(store, alice)
        change(store, alice, 'details', applied_on=past(10), next_action='Send a follow-up', follow_up_on=past(1))
        change(store, alice, 'progress', stage='interviewing', stage_on=past(5))
        assert tracker.records(store, alice)[0]['overdue']
        before = tracker.get(store, alice, 1, history=True)
        for fields in [dict(stage='interviewing', outcome='offer_accepted', closed_on=tracker.today()), dict(stage='interviewing', outcome='rejected', closed_on=past(8)), dict(stage='offer', outcome='position_closed', closed_on=tracker.today())]:
            with pytest.raises(tracker.TrackerError):
                change(store, alice, 'close', **fields)
            assert tracker.get(store, alice, 1, history=True) == before
        # Correcting an accidental advance updates the funnel, not old events.
        changed = change(store, alice, 'progress', stage='screening', stage_on=past(6))
        assert set(changed['milestones']) == {'applied', 'screening'}
        assert any(e['stage'] == 'interviewing' for e in changed['events'])
        # Closing at an unrecorded interview never invents its date.
        changed = change(store, alice, 'close', stage='interviewing', outcome='rejected', closed_on=tracker.today(), reason='Hiring cancelled')
        assert changed['milestones']['interviewing'] is None
        assert tracker.insights(tracker.records(store, alice))['interview_date_count'] == 0
        state(store, alice, value='new')
        assert not tracker.records(store, alice)
        retained = tracker.get(store, alice, 1, history=True)
        assert not retained['tracked'] and retained['outcome'] == 'rejected'
        state(store, alice)
        restored = tracker.get(store, alice, 1, history=True)
        assert restored['tracked'] and restored['milestones'] == retained['milestones']
        assert restored['applied_on'] == past(10)
        assert len(restored['events']) == len(retained['events'])+1
        # Source closure never advances/closes/reopens an application.
        with store.db:store.db.execute("UPDATE jobs SET closed_at='2026-11-01' WHERE id=1")
        assert tracker.get(store, alice, 1, history=True) == restored


@pytest.mark.parametrize('difference', ['version', 'settings', 'posting', 'screened', 'owner'])
def test_apply_snapshot_reuses_only_owner_current_complete_assessments(platform, difference):
    path, _, alice, bob = platform
    with Store(path) as store:
        settings = store.settings(alice)
        settings.criteria = [c for c in settings.criteria if c.id == 'technical_fit']
        store.save_settings(alice, settings)
        job = dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        assessment = Assessment(stage='screened' if difference == 'screened' else 'complete',
                                findings=[Finding(criterion_id='technical_fit', value=8, confidence=.9)])
        save_evaluation(store, bob if difference == 'owner' else alice, job, 'prior-evaluator-version', assessment, settings)
        if difference == 'settings':
            settings.background = 'New candidate background'
            store.save_settings(alice, settings)
        elif difference == 'posting':
            with store.transaction():
                store.db.execute("UPDATE jobs SET content_hash='new-posting-version' WHERE id=1")
        state(store, alice)
        record = tracker.get(store, alice, 1)
        if difference == 'version':
            assert record['match_at_apply'] == 8 and record['evaluation_id']
            saved = store.db.execute('SELECT evaluation_key FROM evaluations WHERE id=?', (record['evaluation_id'],)).fetchone()
            assert saved[0] == 'prior-evaluator-version'
        else:
            assert record['match_at_apply'] is None and record['evaluation_id'] is None
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_snapshot_is_frozen_and_competing_updates_use_exact_revision(platform):
    path, _, alice, _ = platform
    with Store(path) as store:
        settings = store.settings(alice)
        settings.criteria = [c for c in settings.criteria if c.id == 'technical_fit']
        store.save_settings(alice, settings)
        job = dict(store.db.execute('SELECT * FROM jobs WHERE id=1').fetchone())
        assessment = Assessment(findings=[Finding(criterion_id='technical_fit', value=8, confidence=.9)])
        save_evaluation(store, alice, job, evaluation_key(job, settings), assessment, settings)
        state(store, alice)
        record = tracker.get(store, alice, 1)
        assert record['match_at_apply'] == 8 and record['evaluation_id']
        assessment.findings[0].value = 2.0
        save_evaluation(store, alice, job, evaluation_key(job, settings), assessment, settings)
        assert tracker.get(store, alice, 1)['match_at_apply'] == 8
    def competing(stage):
        with Store(path) as store:
            try:
                change(store, alice, 'progress', revision=record['revision'], stage=stage, stage_on=tracker.today())
                return 'updated'
            except tracker.TrackerError as exc:
                return exc.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(competing, ['screening', 'interviewing']), key=str) == [409, 'updated']


def test_history_is_bounded_on_page_but_complete_in_export(platform):
    path, key, alice, _ = platform
    with Store(path) as store:
        state(store, alice)
        for index in range(105):
            change(store, alice, 'note', note=f'Private event {index}', occurred_on=tracker.today())
        assert len(tracker.get(store, alice, 1, history=True)['events']) == 100
    with TestClient(create_app(path, key)) as client:
        sign_in(client)
        assert 'Most recent 100 events shown' in client.get('/tracking/1').text
        exported = client.get('/export').json()[0]['application']
        assert len(exported['events']) == 106 and exported['event_count'] == 106


def test_old_status_undo_cannot_hide_new_application_progress(platform):
    path, key, alice, _ = platform
    with TestClient(create_app(path, key)) as client:
        csrf = sign_in(client)
        response = client.post('/jobs/1/state', data={'csrf': csrf, 'expected': 'new', 'state': 'applied', 'application_revision': '0'}, follow_redirects=False)
        assert 'application_revision=1' in response.headers['location']
        with Store(path) as store:
            change(store, alice, 'progress', stage='interviewing', stage_on=tracker.today())
        assert client.post('/jobs/1/state', data={'csrf': csrf, 'expected': 'applied', 'state': 'new', 'application_revision': '1'}).status_code == 409
        assert client.post('/jobs/1', data={'csrf': csrf, 'expected': 'applied', 'state': 'new', 'application_revision': '1'}).status_code == 409
        with Store(path) as store:
            assert tracker.get(store, alice, 1)['tracked']
            assert tracker.get(store, alice, 1)['stage'] == 'interviewing'


def test_delete_application_removes_record_and_returns_to_inbox_or_ignored(platform):
    db, key, alice, bob = platform
    with Store(db) as store:
        state(store, alice, 1, 'applied')
        with store.transaction():
            store.db.execute("UPDATE user_jobs SET notes='Keep my position note' WHERE user_id=? AND job_id=1", (alice,))
        app_rec = tracker.get(store, alice, 1)
        manual_rec, _ = tracker.create_manual(store, alice, {'title': 'External Staff Role', 'company': 'Orbit', 'stage': 'applied'})
    with TestClient(create_app(db, key)) as web:
        csrf = sign_in(web)
        tracking_html = web.get('/tracking').text
        assert f'data-remove-action="/tracking/{app_rec["id"]}/delete"' in tracking_html
        assert f'data-remove-action="/tracking/{manual_rec["id"]}/delete"' in tracking_html
        assert 'id="remove-dialog"' in tracking_html

        # Validation & safety checks.
        assert web.post(f'/tracking/{app_rec["id"]}/delete', data={'revision': app_rec['revision'], 'target_state': 'new'}).status_code == 403
        assert web.post(f'/tracking/{app_rec["id"]}/delete', data={'csrf': csrf, 'revision': '999', 'target_state': 'new'}).status_code == 409
        assert web.post(f'/tracking/{app_rec["id"]}/delete', data={'csrf': csrf, 'revision': app_rec['revision']}).status_code == 400
        bob_csrf = sign_in(web, 'bob@example.test')
        assert web.post(f'/tracking/{app_rec["id"]}/delete', data={'csrf': bob_csrf, 'revision': app_rec['revision'], 'target_state': 'new'}).status_code == 404

        # Delete source-linked application & return to Inbox.
        csrf = sign_in(web)
        deleted_inbox = web.post(f'/tracking/{app_rec["id"]}/delete', data={'csrf': csrf, 'revision': app_rec['revision'], 'target_state': 'new', 'return_to': '/tracking'})
        assert deleted_inbox.status_code == 200
        with Store(db) as store:
            assert tracker.get(store, alice, 1) is None
            assert store.db.execute('SELECT state,notes FROM user_jobs WHERE user_id=? AND job_id=1', (alice,)).fetchone()[:] == ('new', 'Keep my position note')
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()

        # Re-apply, then delete & move to Ignored.
        with Store(db) as store:
            state(store, alice, 1, 'applied')
            app_rec2 = tracker.get(store, alice, 1)
        deleted_ignore = web.post(f'/tracking/{app_rec2["id"]}/delete', data={'csrf': csrf, 'revision': app_rec2['revision'], 'target_state': 'ignore', 'return_to': '/tracking'})
        assert deleted_ignore.status_code == 200
        with Store(db) as store:
            assert tracker.get(store, alice, 1) is None
            assert store.db.execute('SELECT state FROM user_jobs WHERE user_id=? AND job_id=1', (alice,)).fetchone()[0] == 'ignore'

        # Delete manually added external application from its detail page redirects cleanly to /tracking.
        del_manual = web.post(f'/tracking/{manual_rec["id"]}/delete', data={'csrf': csrf, 'revision': manual_rec['revision'], 'return_to': f'/tracking/{manual_rec["id"]}'}, follow_redirects=False)
        assert del_manual.status_code == 303 and del_manual.headers['location'] == '/tracking'
        with Store(db) as store:
            assert tracker.get_by_id(store, alice, manual_rec['id']) is None
            assert tracker.records(store, alice) == []
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()

