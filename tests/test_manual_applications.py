"""Private external applications share tracking without becoming source facts."""
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from job_radar.platform import account_deletion, applications
from job_radar.platform.inbox import inbox
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import application_url, destination
from test_application_tracker import state, past
from test_dashboard import platform, sign_in


def fields(**updates):
    return {'title': 'Platform Engineer', 'company': 'Private external company',
            'url': 'https://careers.example.test/role/7', 'applied_on': past(10), 'stage': 'interviewing',
            'note': 'Introduced by a colleague'} | updates


def test_manual_creation_shares_cohorts_and_keeps_all_source_and_paid_state_untouched(platform):
    path, _, alice, bob = platform
    with Store(path) as store:
        before = {table: store.db.execute('SELECT count(*) FROM '+table).fetchone()[0]
                  for table in ('jobs', 'companies', 'user_jobs', 'evaluations', 'app_runs', 'usage_ledger', 'deliveries', 'email_deliveries')}
        record, created = applications.create_manual(store, alice, fields())
        assert created and record['job_id'] is None and record['match_at_apply'] is None
        assert record['milestones'] == {'applied': past(10), 'interviewing': None}
        assert applications.get_by_id(store, bob, record['id'], history=True) is None
        assert applications.summaries(store, alice) == {}
        assert len(inbox(store, alice)) == 1
        assert not applications.records(store, bob)
        assert applications.insights(applications.records(store, alice))['interview_date_count'] == 0
        assert [r['count'] for r in applications.insights(applications.records(store, alice))['funnel']] == [1, 1, 1, 0]
        for table, count in before.items():
            assert store.db.execute('SELECT count(*) FROM '+table).fetchone()[0] == count
        assert not store.db.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('changes', [
    {'title': ''}, {'company': ' '}, {'title': 'x'*301}, {'company': 'x'*301}, {'title': 'role\nother'},
    {'url': 'javascript:alert(1)'}, {'url': 'https://user:password@example.test/role'},
    {'url': 'https://example.test:bad/role'}, {'url': 'https://example.test/\nrole'},
    {'url': 'https://example.test/\\role'}, {'url': 'https://example.test/'+'a'*2048},
    {'stage': 'unknown'}, {'applied_on': '2999-01-01'}, {'note': 'x'*2001},
])
def test_invalid_manual_position_leaves_no_partial_application(platform, changes):
    with Store(platform[0]) as store:
        with pytest.raises(applications.TrackerError):
            applications.create_manual(store, platform[2], fields(**changes))
        for table in ('applications', 'application_milestones', 'application_events'):
            assert not store.db.execute('SELECT 1 FROM '+table).fetchone()


def test_duplicate_creation_is_owner_scoped_atomic_and_never_rewrites_progress(platform):
    path, _, alice, bob = platform
    def create(_):
        with Store(path) as store:
            return applications.create_manual(store, alice, fields(), creation_key='a'*32)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(create, range(3)))
    assert sum(created for _, created in results) == 1
    ident = results[0][0]['id']
    with Store(path) as store:
        with store.transaction():
            applications.update_by_id(store, alice, ident, 1, 'close', {'stage': 'interviewing', 'outcome': 'ghosted', 'closed_on': past(1)})
        duplicate, created = applications.create_manual(store, alice, fields(url='https://CAREERS.EXAMPLE.TEST/role/7#application', title='Changed input'))
        assert not created and duplicate['id'] == ident and duplicate['outcome'] == 'ghosted'
        assert duplicate['title'] == 'Platform Engineer'
        assert applications.create_manual(store, bob, fields())[1]
        no_link, _ = applications.create_manual(store, alice, fields(url='', date_unknown='on'), creation_key='b'*32)
        assert no_link['applied_on'] is None
        assert not applications.create_manual(store, alice, fields(url=''), creation_key='b'*32)[1]
        assert applications.create_manual(store, alice, fields(url=''), creation_key='c'*32)[1]


def test_known_source_links_offer_existing_position_without_changing_it(platform):
    path, _, alice, bob = platform
    with Store(path) as store:
        with pytest.raises(applications.SourcePositionExists) as exc:
            applications.create_manual(store, alice, fields(url='https://example.com/jobs/42#apply'))
        assert exc.value.job_id == 1
        assert not applications.records(store, alice)
        state(store, alice)
        original = applications.get(store, alice, 1, history=True)
        existing, created = applications.create_manual(store, alice, fields(url='https://example.com/jobs/42'))
        assert not created and existing['id'] == original['id']
        assert applications.get(store, alice, 1, history=True) == original
        with store.transaction():
            store.db.execute('DELETE FROM user_discoveries WHERE user_id=?', (bob,))
        # The shared source table must not leak a position unknown to this owner.
        assert applications.create_manual(store, bob, fields(url='https://example.com/jobs/42'))[1]


def test_web_create_edit_progress_errors_exports_and_owner_isolation(platform):
    path, key, alice, bob = platform
    with TestClient(create_app(path, key)) as client:
        assert client.get('/tracking/new', follow_redirects=False).status_code == 303
        csrf = sign_in(client)
        page = client.get('/tracking/new')
        token = re.search(r'name="creation_key" value="([a-f0-9]+)"', page.text)[1]
        form = fields(title='<script>Private position</script>') | {'csrf': csrf, 'creation_key': token, 'user_id': bob}
        assert client.post('/tracking/new', data=form | {'csrf': 'wrong'}).status_code == 403
        assert client.post('/tracking/new', data=form, headers={'origin': 'https://attacker.example'}).status_code == 403
        response = client.post('/tracking/new', data=form | {'company': ''})
        assert response.status_code == 400 and token in response.text
        assert '&lt;script&gt;Private position&lt;/script&gt;' in response.text
        response = client.post('/tracking/new', data=form, follow_redirects=False)
        target = response.headers['location']
        assert re.fullmatch(r'/tracking/\d+', target)
        assert destination(target) == target
        assert client.get(target).status_code == 200
        assert '<script>Private position</script>' not in client.get(target).text
        assert 'already recorded' in client.post('/tracking/new', data=form).text
        assert 'Manually added' in client.get('/tracking').text
        assert 'href="/tracking" class="selected"' in client.get(target).text
        assert client.get('/tracking/'+str(2**80)).status_code == 404
        assert client.post('/tracking/'+str(2**80), data={'csrf': csrf, 'action': 'reopen'}).status_code == 404
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': target}).status_code == 200
        exported = client.get('/exports/jobs').json()
        manual = next(row for row in exported if row.get('source') == 'manual')
        assert manual['id'] is None and manual['assessment'] is None and manual['ranking'] is None
        record = manual['application']
        assert record['events'][0]['note'] == 'Introduced by a colleague'
        return_to = application_url(record, '/tracking?view=active&q=Platform')
        update = {'csrf': csrf, 'revision': record['revision'], 'action': 'position', 'title': 'Corrected title', 'company': 'Corrected company', 'url': '', 'return_to': return_to}
        updated = client.post(target, data=update)
        assert updated.status_code == 200
        assert 'href="/tracking?view=active&amp;q=Platform"' in updated.text
        assert client.post(target, data=update).status_code == 409
        with Store(path) as store:
            current = applications.get_by_id(store, alice, record['id'])
        assert client.post(target, data={'csrf': csrf, 'revision': current['revision'], 'action': 'close', 'stage': 'interviewing', 'outcome': 'ghosted', 'closed_on': past(1)}).status_code == 200
        assert 'Corrected title' in client.get('/tracking?view=ghosted').text
        assert 'Corrected title' in client.get('/export').text
        assert client.get('/overview').status_code == 200
        csrf = sign_in(client, 'bob@example.test')
        assert client.get(target).status_code == 404
        assert client.post(target, data=update | {'csrf': csrf}).status_code == 404
        assert 'Corrected title' not in client.get('/exports/jobs').text


def test_account_erasure_removes_manual_metadata_and_history(platform):
    path, _, alice, bob = platform
    with Store(path) as store:
        own, _ = applications.create_manual(store, alice, fields())
        other, _ = applications.create_manual(store, bob, fields())
        account_deletion.request(store, bob)
        assert account_deletion.purge_one(store)
        assert applications.get_by_id(store, alice, own['id'])
        assert not store.db.execute('SELECT 1 FROM applications WHERE id=?', (other['id'],)).fetchone()
        assert not store.db.execute('SELECT 1 FROM application_events WHERE user_id=?', (bob,)).fetchone()
        assert not store.db.execute('PRAGMA foreign_key_check').fetchall()


def test_upgrade_preserves_source_tracking_dates_history_scores_and_old_urls(tmp_path, row, monkeypatch):
    original_glob = Path.glob
    def old_migrations(path, pattern):
        return (p for p in original_glob(path, pattern) if p.name != '006_manual_applications.sql')
    with monkeypatch.context() as before_upgrade:
        before_upgrade.setattr(Path, 'glob', old_migrations)
        from test_dashboard import create_platform
        path, key, alice, bob = create_platform(tmp_path, row)
        with Store(path) as store, store.transaction():
            # Seed the previous release's schema without invoking new writers.
            for owner in (alice, bob):
                store.db.execute("INSERT INTO user_jobs(user_id,job_id,state,updated_at) VALUES (?,1,'applied','before')", (owner,))
                store.db.execute('''INSERT INTO applications(user_id,job_id,stage,applied_on,outcome,closed_on,next_action,follow_up_on,match_at_apply,revision,created_at,updated_at)
                    VALUES (?,1,'interviewing',?,'ghosted',?,'Call recruiter',?,0,7,'original','before')''', (owner, past(10), past(1), past(1)))
                for stage, day in [('applied', past(10)), ('interviewing', past(5))]:
                    store.db.execute('INSERT INTO application_milestones VALUES (?,1,?,?)', (owner, stage, day))
                store.db.execute("INSERT INTO application_events(user_id,job_id,action,stage,outcome,occurred_on,note,recorded_at) VALUES (?,1,'close','interviewing','ghosted',?,'Private history','before')", (owner, past(1)))
            before = {table: [dict(r) for r in store.db.execute('SELECT * FROM '+table)]
                      for table in ('applications', 'application_milestones', 'application_events')}
    with Store(path) as store:
        for old in before['applications']:
            current = applications.get(store, old['user_id'], old['job_id'], history=True)
            assert all(current[k] == v for k, v in old.items())
            expected = [e for e in before['application_events'] if e['user_id'] == old['user_id']]
            assert len(expected) == current['event_count']
            for event in current['events']:
                original = next(e for e in expected if e['id'] == event['id'])
                assert all(event[k] == v for k, v in original.items())
            assert current['milestones'] == {m['stage']: m['occurred_on'] for m in before['application_milestones'] if m['user_id'] == old['user_id']}
        assert not store.db.execute('PRAGMA foreign_key_check').fetchall()
        assert store.db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    with TestClient(create_app(path, key)) as client:
        sign_in(client)
        assert 'Ghosted' in client.get('/jobs/1').text
        assert 'Ghosted' in client.get('/applications?view=ghosted').text


def test_upgrade_fails_atomically_on_orphaned_history_instead_of_losing_it(tmp_path, row, monkeypatch):
    original_glob = Path.glob
    with monkeypatch.context() as before_upgrade:
        before_upgrade.setattr(Path, 'glob', lambda path, pattern: (p for p in original_glob(path, pattern) if p.name != '006_manual_applications.sql'))
        from test_dashboard import create_platform
        path, _, alice, _ = create_platform(tmp_path, row)
    with sqlite3.connect(path) as db:
        # Simulate corruption written by a previous tool with foreign keys off.
        db.execute("INSERT INTO application_events(user_id,job_id,action,stage,note,recorded_at) VALUES (?,1,'note','applied','Preserve this history','before')", (alice,))
    with pytest.raises(sqlite3.IntegrityError):
        Store(path)
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT note FROM application_events').fetchone()[0] == 'Preserve this history'
        assert 'job_id' in {r[1] for r in db.execute('PRAGMA table_info(application_events)')}
        assert not db.execute("SELECT 1 FROM schema_migrations WHERE version='006_manual_applications.sql'").fetchone()
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='applications_new'").fetchone()


def test_children_cannot_reference_another_owners_application(platform):
    path, _, alice, bob = platform
    with Store(path) as store:
        record, _ = applications.create_manual(store, alice, fields())
        with pytest.raises(sqlite3.IntegrityError), store.transaction():
            store.db.execute("INSERT INTO application_milestones VALUES (?,?,'offer',NULL)", (bob, record['id']))
