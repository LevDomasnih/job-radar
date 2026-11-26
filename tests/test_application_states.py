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
from job_radar.platform.run_execution import estimate_work
from job_radar.platform.inbox import inbox
from job_radar.platform.notifications import notify
from job_radar.platform.results import save_evaluation
from job_radar.platform.store import Store
from job_radar.storage import repository
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in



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
            assert 'aria-label="Status"' not in response.text
            assert 'data-manual-override-badge' in response.text
            exported = client.get('/export').json()[0]
            assert exported['state'] == state and exported['notes'] == 'Private application note'
            assert exported['labels'] == ['my-label'] and exported['overrides']['technical_fit'] == 0
            assert client.get('/?view=' + state).text.count('class="application-title"' if state=='applied' else 'class="job-card"') == 1
            assert client.get('/?view=all').text.count('class="job-card"') == 1
            assert client.get('/?view=pending').text.count('class="job-card"') == (state == 'new')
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


@pytest.mark.parametrize('state', ['want_to_apply', 'applied', 'ignore'])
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
        assessment = Assessment(findings=[Finding(criterion_id=c.id, value='met' if c.kind == 'requirement' else 9 if c.kind == 'rating' else c.options[0], confidence=.9) for c in settings.criteria])
        key_before = evaluation_key(job, settings)
        save_evaluation(store, alice, job, key_before, assessment, settings)
        assert inbox(store, alice, settings)[0]['ranking']['match'] == 9
        assert evaluation_key(job, settings) == key_before
        run_id = store.enqueue(alice, 'notify')
        store.save_secret(alice,'telegram','synthetic-token',Vault(key))
        with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'ok':True,'result':{'message_id':42}}))) as client:
            delivery=notify(store,Vault(key),alice,run_id,settings,{},'complete',client)
            saved=json.loads(delivery['payload_json'])
            assert not saved['jobs'] and 'No new matches' in saved['messages'][0]['text']
            assert not store.db.execute('SELECT 1 FROM notified_jobs').fetchone()
        assert store.db.execute('SELECT count(*) FROM deliveries').fetchone()[0]==1
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
