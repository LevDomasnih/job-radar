"""Structured expectations, legacy preservation and both paid-stage interfaces (offline)."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import accounts
from job_radar.platform.evaluation import Evaluator, context, evaluation_key, rule_assessment, screening_key
from job_radar.platform.models import Assessment, Settings, default_criteria
from job_radar.platform.profile import update_profile
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def profile_data(**updates):
    return {'profile_version': '2', 'current_title': 'Software developer',
            'background': 'Built event-driven services in Python, Java and PostgreSQL.',
            'target_roles': 'Own backend systems; open to hands-on leadership, no people management.',
            'work_preferences': 'Remote from Germany, no relocation.',
            'filtering_notes': 'Prefer time to focus over frequent meetings.',
            'country': 'DE', 'currency': 'EUR', 'salary_min': '100000',
            'product_interests': 'Developer tools', **updates}


def test_old_settings_and_custom_criteria_are_preserved_until_explicit_edit():
    original = Settings().model_dump(exclude={'profile_version', 'current_title', 'target_roles', 'work_preferences', 'filtering_notes'})
    original['background'] = 'Old combined profile; remote only, seek systems ownership.'
    raw = json.dumps(original)
    legacy = Settings.model_validate_json(raw)
    assert legacy.profile_version == 1 and legacy.background == original['background']
    assert legacy.target_roles == '' and legacy.current_title == ''
    assert 'target_roles' not in legacy.evaluation_config()
    # Reading and upgrading do not mutate supplied rubric objects/snapshots.
    supplied = default_criteria()
    before = [c.model_dump() for c in supplied]
    modern = Settings(profile_version=2, criteria=supplied)
    assert [c.model_dump() for c in supplied] == before
    assert modern.criteria[1].name == 'Role fit'
    customized = legacy.model_dump()
    customized['criteria'][1].update(instructions='Only roles owning a compiler toolchain.', weight=3.25, enabled=False)
    converted = update_profile(customized, profile_data())
    assert converted.criteria[1].model_dump() == customized['criteria'][1]
    assert json.loads(raw) == original


def test_new_public_accounts_have_blank_profiles_and_no_hidden_career_tag_filters(tmp_path):
    with Store(tmp_path / 'new.db') as store, store.db:
        uid = accounts.create(store, 'new@example.test')
        settings = store.settings(uid)
        assert settings.profile_version == 3 and settings.cv_context is None
        assert not settings.background and not settings.target_roles and not settings.current_title
        assert settings.criteria[1].name == 'Role fit'
        assert all(not search.seniority for search in settings.searches)
        assert store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?', (uid,)).fetchone()[0] == 0
        assert store.db.execute('SELECT active,approval_status FROM users WHERE id=?', (uid,)).fetchone()[:] == (0, 'pending')


def test_profile_save_is_private_preserves_unrelated_settings_and_frozen_runs(platform):
    db, key, alice, bob = platform
    with Store(db) as store:
        before = store.settings(alice).model_dump()
        bob_before = store.settings(bob).model_dump_json()
        run = store.enqueue(alice, 'evaluate')
        frozen = store.db.execute('SELECT settings_json FROM app_runs WHERE id=?', (run,)).fetchone()[0]
        store.save_secret(alice, 'openrouter', 'fake-profile-key', Vault(key))
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        data = profile_data(csrf=csrf, user_id=bob, filtering_notes='<script>private profile context</script>')
        assert client.post('/preferences', data=data | {'csrf': 'invalid'}).status_code == 403
        assert client.post('/preferences', data=data, headers={'Origin': 'https://attacker.example'}).status_code == 403
        response = client.post('/preferences', data=data)
        assert response.status_code == 200 and 'Changes saved.' in response.text
        assert '&lt;script&gt;private profile context&lt;/script&gt;' in client.get('/preferences/filtering').text
        assert '<script>private profile context</script>' not in response.text
        with Store(db) as store:
            after = store.settings(alice)
            assert after.profile_version == 2 and after.target_roles == data['target_roles']
            assert after.current_title == data['current_title'] and after.filtering_notes == data['filtering_notes']
            changed = set(profile_data()) | {'criteria'}
            assert after.model_dump(exclude=changed) == {k: v for k, v in before.items() if k not in changed}
            assert store.settings(bob).model_dump_json() == bob_before
            assert store.db.execute('SELECT settings_json FROM app_runs WHERE id=?', (run,)).fetchone()[0] == frozen
            assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0] == 1
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
            assert store.secret(alice, 'openrouter', Vault(key)) == 'fake-profile-key'
        sign_in(client, 'bob@example.test')
        assert 'private profile context' not in client.get('/preferences').text


@pytest.mark.parametrize('field,value', [('target_roles', '  '),
    ('current_title', 'x' * 201), ('background', 'x' * 6001), ('target_roles', 'x' * 2001),
    ('filtering_notes', 'x' * 2001)])
def test_invalid_profile_preserves_drafts_and_does_not_partially_save(platform, field, value):
    db, key, alice, _ = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        with Store(db) as store: before = store.settings(alice).model_dump_json()
        path='/preferences/'+{'background':'experience','current_title':'experience','target_roles':'target-role','filtering_notes':'filtering'}[field]
        submitted={'csrf':csrf,'profile_version':'3',field:value}
        if field=='background':submitted['current_title']='Software developer'
        response = client.post(path, data=submitted)
        assert response.status_code == 400
        if field == 'background':
            assert 'Software developer' in response.text
        with Store(db) as store:
            assert store.settings(alice).model_dump_json() == before
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


def test_setup_requires_expectations_and_optional_fields_can_stay_empty(platform):
    db, key, alice, _ = platform
    with Store(db) as store, store.db:
        store.db.execute('INSERT OR REPLACE INTO workspace_state(user_id,setup_complete) VALUES (?,0)', (alice,))
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        bad = client.post('/setup', data=profile_data(csrf=csrf, target_roles=''))
        assert bad.status_code == 400 and 'Describe the roles or work you want next.' in bad.text
        with Store(db) as store:
            assert store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?', (alice,)).fetchone()[0] == 0
        data = profile_data(csrf=csrf, current_title='', work_preferences='', filtering_notes='')
        assert client.post('/setup', data=data).url.path == '/connections'
        with Store(db) as store:
            saved = store.settings(alice)
            assert saved.profile_version == 2 and not saved.current_title and not saved.work_preferences
            assert store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?', (alice,)).fetchone()[0] == 1
        # Removing the form marker cannot downgrade or bypass the new contract.
        bad = client.post('/preferences', data={'csrf': csrf, 'profile_version': '1', 'target_roles': ''})
        assert bad.status_code == 400
        with Store(db) as store: assert store.settings(alice).model_dump_json() == saved.model_dump_json()


@pytest.mark.parametrize('field', ['current_title', 'background', 'target_roles', 'work_preferences', 'filtering_notes'])
def test_profile_changes_invalidate_both_stages_but_weight_changes_do_not(row, field):
    settings = update_profile(Settings().model_dump(), profile_data())
    changed = settings.model_copy(update={field: getattr(settings, field) + ' New information.'})
    assert screening_key(row, changed, []) != screening_key(row, settings, [])
    assert evaluation_key(row, changed, []) != evaluation_key(row, settings, [])
    weighted = settings.model_copy(deep=True)
    weighted.criteria[2].weight = 19
    assert screening_key(row, weighted, []) == screening_key(row, settings, [])
    assert evaluation_key(row, weighted, []) == evaluation_key(row, settings, [])


def test_rule_fallback_cannot_apply_legacy_role_or_location_gates_to_new_expectations(row):
    settings = update_profile(Settings().model_dump(), profile_data(target_roles='Principal systems architect or engineering manager.'))
    job = row | {'title': 'Principal Engineer', 'description': 'Principal Engineer working on distributed systems in Germany.'}
    result = rule_assessment(job, settings)
    findings = {f.criterion_id: f.value for f in result.findings}
    assert findings['engineering_role'] == 'unknown' and findings['location'] == 'unknown'
    assert 'Outside the target' not in result.summary and not any('outside the target' in c for c in result.concerns)


def test_both_ai_stages_receive_profile_fields_without_title_based_career_gates(platform):
    db, key, alice, _ = platform
    settings = update_profile(Settings().model_dump(), profile_data())
    captured = {}
    def request(stage, payload):
        captured[stage] = payload
        if stage == 'jev':
            return {'answers': {cid: {'score': 1.4, 'confidence': .8} if q['type'] == 'score' else
                {'choice': 'p1' if cid.endswith('__evidence') else 'unknown', 'confidence': .8}
                for cid, q in payload['questions'].items()}}
        return {'choices': [{'finish_reason': 'stop', 'message': {'content': Assessment(summary='The posting describes backend services.').model_dump_json()}}]}
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('No external calls'))) as client:
        run = store.enqueue(alice, 'evaluate')
        evaluator = Evaluator(store, Vault(key), alice, run, settings, client=client)
        evaluator.request = request
        job = dict(store.db.execute('SELECT * FROM jobs').fetchone())
        state = context(job, settings, [])
        evaluator.jev(state)
        evaluator.text(state)
        text = json.loads(captured['text']['messages'][0]['content'])
        for stage_state in [captured['jev']['state'], text['state']]:
            for field in ('current_title', 'background', 'target_roles', 'work_preferences', 'filtering_notes'):
                assert stage_state['candidate'][field] == getattr(settings, field)
            assert 'Do not require years of experience' in stage_state['instructions']
        role = captured['jev']['questions']['engineering_role']['instructions']
        assert 'Senior, Staff' not in role and 'not a required next title' in role
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
