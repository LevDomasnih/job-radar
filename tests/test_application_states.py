"""Application status is private, persistent and independent of AI fit."""
import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.config import Search
from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.job_states import JOB_STATES
from job_radar.platform.models import Assessment, Finding
from job_radar.platform.security import Vault
from job_radar.platform.service import estimate_work, inbox, notify, save_evaluation
from job_radar.platform.store import Store
from job_radar.storage import repository
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def test_schema_14_upgrade_maps_states_and_preserves_every_other_value(tmp_path, row):
    path = tmp_path / 'legacy.sqlite3'
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('CREATE TABLE schema_migrations (version TEXT PRIMARY KEY,applied_at TEXT NOT NULL)')
    for file in sorted((Path(repository.__file__).parent / 'migrations').glob('*.sql')):
        if file.name >= '015_':
            break
        db.executescript(file.read_text())
        db.execute('INSERT INTO schema_migrations VALUES (?,?)', (file.name, 'historical'))
    db.commit()
    old = Store.__new__(Store)
    old.db = db
    users = [old.create_user(name + '@example.test', 'synthetic-password-only') for name in ['alice', 'bob']]
    old.search(Search(id='S01', name='Legacy', geography='germany', seniority='senior', category=['backend'], queries=['title:senior']))
    for index, state in enumerate(['saved', 'dismissed', 'snoozed', 'new', 'applied'], 1):
        job = row | {'public_slug': 'legacy-' + str(index)}
        old.upsert(job, 'S01')
        for user in users:
            db.execute('INSERT INTO user_jobs VALUES (?,?,?,?,?,?,?,?)', (user, index, state,
                'Private note', '["personal"]', '{"technical_fit":0}', '2999-01-01', 'original timestamp'))
    db.execute("INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES ('legacy-run',?,'evaluate','complete','{}','before')", (users[0],))
    db.execute('INSERT INTO run_results VALUES (?,?,?)', ('legacy-run', 1, '{"state":"snoozed","queue":{"deferred":"snoozed","lane":"saved"}}'))
    db.commit()
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    before = {table: [dict(r) for r in db.execute('SELECT * FROM ' + table)] for table in tables}
    db.close()
    expected = {'saved': 'want_to_apply', 'dismissed': 'ignore', 'snoozed': 'new'}
    for _ in range(2):
        with Store(path) as store:
            for table, values in before.items():
                actual = [dict(r) for r in store.db.execute('SELECT * FROM ' + table)]
                if table == 'schema_migrations':
                    assert actual[:len(values)] == values
                    assert [r['version'] for r in actual[len(values):]] == ['015_application_states.sql','016_everyday_workflows.sql','017_google_accounts.sql','018_approval_email.sql','019_single_salary_target.sql','020_email_verification.sql','021_posting_based_ranking.sql','022_email_job_digests.sql','023_pipeline_schedules.sql','024_admin_operations.sql','025_application_tracker.sql','026_personal_searches_and_recovery.sql','027_reliable_discovery_and_presets.sql','028_simple_company_notes.sql','029_search_suggestions.sql','030_search_and_filtering_notes.sql','031_private_cv.sql','032_known_evidence_ranking.sql']
                elif table == 'user_jobs':
                    assert actual == [r | {'state': expected.get(r['state'], r['state'])} for r in values]
                elif table == 'users':
                    assert actual == [r | {'approval_status':'approved' if r['active'] else 'disabled','password_enabled':1,'email_verified_at':None} for r in values]
                elif table == 'app_runs':
                    assert actual == [r | {'retry_ai':0} for r in values]
                elif table == 'ingestion_runs':
                    assert actual == [r | {'app_run_id':None,'coverage_json':'[]'} for r in values]
                elif table == 'searches':
                    assert actual == [r | {'owner_id':None} for r in values]
                else:
                    assert actual == values, table
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert not store.db.execute('PRAGMA foreign_key_check').fetchall()


def test_status_form_transitions_filters_export_and_tenant_boundaries(platform):
    path, key, alice, bob = platform
    with TestClient(create_app(path, key)) as client:
        csrf = sign_in(client)
        assert client.post('/jobs/1', data={'state': 'applied'}).status_code == 403
        assert client.post('/jobs/1', data={'csrf': csrf, 'state': 'applied'}, headers={'origin': 'https://attacker.example'}).status_code == 403
        for state in JOB_STATES:
            response = client.post('/jobs/1', data={'csrf': csrf, 'state': state, 'notes': 'Private application note',
                'labels': 'my-label', 'override_technical_fit': '0', 'snoozed_until': 'not-a-date', 'user_id': bob})
            assert response.status_code == 200
            assert 'Snooze until' not in response.text and 'name="snoozed_until"' not in response.text
            assert all('value="' + value + '"' in response.text for value in JOB_STATES)
            exported = client.get('/export').json()[0]
            assert exported['state'] == state and exported['notes'] == 'Private application note'
            assert exported['labels'] == ['my-label'] and exported['overrides']['technical_fit'] == 0
            assert client.get('/?view=' + state).text.count('class="application-title"' if state=='applied' else 'class="job-card"') == 1
            assert client.get('/?view=all').text.count('class="job-card"') == 1
            assert client.get('/?view=pending').text.count('class="job-card"') == (state in {'new', 'want_to_apply'})
        for state in ['saved', 'dismissed', 'snoozed', 'invalid']:
            assert client.post('/jobs/1', data={'csrf': csrf, 'state': state}).status_code == 400
        assert client.get('/?view=dismissed').text.count('class="job-card"') == 1
        client.post('/logout', data={'csrf': csrf})
        sign_in(client, 'bob@example.test')
        exported = client.get('/export').json()[0]
        assert exported['state'] == 'new' and exported['notes'] == '' and exported['overrides'] == {}
        assert client.get('/?view=ignore').text.count('class="job-card"') == 0
    with Store(path) as store:
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        assert store.db.execute('SELECT snoozed_until FROM user_jobs WHERE user_id=?', (alice,)).fetchone()[0] is None


@pytest.mark.parametrize('state', ['applied', 'ignore'])
def test_handled_positions_have_no_automatic_work_or_digest_job_cards(platform, state):
    path, key, alice, _ = platform
    with Store(path) as store:
        settings = store.settings(alice)
        settings.telegram_enabled, settings.telegram_chat = True, '123456'
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        with store.db:
            store.db.execute('INSERT INTO user_jobs (user_id,job_id,state,updated_at) VALUES (?,1,?,?)', (alice, state, 'now'))
        assert estimate_work(store, alice, settings)['planned_jobs'] == 0
        assert estimate_work(store, alice, settings)['pending'] == 0
        assessment = Assessment(findings=[Finding(criterion_id=c.id, value='met' if c.kind == 'requirement' else 9 if c.kind == 'rating' else c.options[0]) for c in settings.criteria])
        key_before = evaluation_key(job, settings, [])
        save_evaluation(store, alice, job, key_before, assessment, settings)
        assert inbox(store, alice, settings)[0]['ranking']['match'] == 9
        assert evaluation_key(job, settings, []) == key_before
        run_id = store.enqueue(alice, 'notify')
        store.save_secret(alice,'telegram','synthetic-token',Vault(key))
        with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'ok':True,'result':{'message_id':42}}))) as client:
            delivery=notify(store,Vault(key),alice,run_id,settings,{},'complete',client)
            saved=json.loads(delivery['payload_json'])
            assert not saved['jobs'] and 'No new matches' in saved['messages'][0]['text']
            assert not store.db.execute('SELECT 1 FROM notified_jobs').fetchone()
        assert store.db.execute('SELECT count(*) FROM deliveries').fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
