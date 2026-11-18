"""A collection plan exists only after an explicit owner choice."""
import re
import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import accounts, discovery, scheduling, search_presets
from job_radar.platform.models import Settings
from job_radar.platform.run_execution import execute_run
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import empty_platform, platform, sign_in
from test_search_setup import summary


def test_accounts_have_no_assigned_queries_and_get_never_chooses(empty_platform):
    db, key, alice, bob = empty_platform
    assert Settings().searches == []
    with Store(db) as store, store.transaction():
        signup = accounts.create(store, 'new-choice@example.test')
        for owner in (alice, bob, signup):
            assert store.settings(owner).searches == []
            assert not store.search_initialized(owner)
        before = store.settings(alice).model_dump_json()
    with TestClient(create_app(db, key)) as web:
        sign_in(web)
        for path in ('/searches', '/searches?advanced=1', '/overview'):
            page = web.get(path)
            assert page.status_code == 200
        current = summary(web.get('/searches').text)
        assert 'Not selected' in current and 'No search selected' in current
        assert 'Backend engineering' not in current and 'Default queries' not in current
    with Store(db) as store:
        assert store.settings(alice).model_dump_json() == before
        assert not store.search_initialized(alice)
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


def test_multi_preset_preview_and_use_are_separate_owner_actions_without_ai(empty_platform):
    db, key, alice, bob = empty_platform
    with Store(db) as store:
        original = store.settings(alice)
        version = search_presets.plan_version(original)
    with TestClient(create_app(db, key)) as web:
        csrf = sign_in(web)
        fields = {'csrf': csrf, 'action': 'starter', 'starter': ['backend', 'design']}
        assert web.post('/searches', data=fields | {'csrf': 'wrong'}).status_code == 403
        assert web.post('/searches', data=fields, headers={'origin': 'https://elsewhere.test'}).status_code == 403
        preview = web.post('/searches', data=fields)
        assert preview.status_code == 200 and 'Preview your search' in preview.text
        assert 'backend engineer' in preview.text and 'UX designer' in preview.text
        assert 'Not selected' in summary(web.get('/searches').text)
        with Store(db) as store:
            assert store.settings(alice).searches == [] and not store.search_initialized(alice)
        edited = web.post('/searches', data=fields | {'action': 'edit_starters'})
        assert edited.status_code == 200 and 'Preview — review this draft' in edited.text
        assert 'data-search-view="advanced"' in edited.text
        applied = web.post('/searches', data=fields | {'action': 'use_starters', 'plan_version': version,
            'starter_version': search_presets.starter_version(['backend', 'design'])})
        assert applied.status_code == 200 and '>Active</span>' in summary(applied.text)
    with Store(db) as store:
        saved = store.settings(alice)
        assert saved.searches == discovery.starter_searches(['backend', 'design'])
        assert saved.model_dump(exclude={'searches'}) == original.model_dump(exclude={'searches'})
        assert store.search_initialized(alice) and not store.search_initialized(bob)
        assert not store.settings(bob).searches
        for table in ('app_runs', 'usage_ledger', 'deliveries', 'email_deliveries', 'search_suggestions'):
            assert not store.db.execute('SELECT 1 FROM '+table).fetchone()


@pytest.mark.parametrize('selected', [[], ['unknown'], ['backend', 'backend'], list(discovery.STARTERS)+['unknown']])
def test_invalid_starter_selection_never_activates(empty_platform, selected):
    db, key, alice, _ = empty_platform
    with TestClient(create_app(db, key)) as web:
        csrf = sign_in(web)
        fields = {'csrf': csrf, 'starter': selected}
        assert web.post('/searches', data=fields | {'action': 'starter'}).status_code == 400
        assert web.post('/searches', data=fields | {'action': 'use_starters'}).status_code == 409
    with Store(db) as store:
        assert not store.settings(alice).searches and not store.search_initialized(alice)


def test_stale_preview_cannot_replace_a_newer_choice(empty_platform):
    db, key, alice, _ = empty_platform
    with Store(db) as store:
        version = search_presets.plan_version(store.settings(alice))
    with TestClient(create_app(db, key)) as web:
        csrf = sign_in(web)
        fields = {'csrf': csrf, 'action': 'use_starters', 'starter': ['clinical'], 'plan_version': version,
            'starter_version': search_presets.starter_version(['clinical'])}
        assert web.post('/searches', data=fields).status_code == 200
        assert web.post('/searches', data=fields | {'starter': ['data'],
            'starter_version': search_presets.starter_version(['data'])}).status_code == 409
    with Store(db) as store:
        assert store.settings(alice).searches == discovery.preset('clinical')


def test_changed_catalog_cannot_apply_unreviewed_terms(empty_platform, monkeypatch):
    db, key, alice, _ = empty_platform
    with Store(db) as store:
        version = search_presets.plan_version(store.settings(alice))
    with TestClient(create_app(db, key)) as web:
        csrf = sign_in(web)
        previous = search_presets.starter_version(['backend'])
        monkeypatch.setitem(discovery.STARTERS, 'backend', ('Backend engineering', 'Changed catalog.', ('backend architect',)))
        result = web.post('/searches', data={'csrf': csrf, 'action': 'use_starters', 'starter': ['backend'],
            'plan_version': version, 'starter_version': previous})
        assert result.status_code == 409 and 'Starter presets changed' in result.text
    with Store(db) as store:
        assert not store.settings(alice).searches and not store.search_initialized(alice)


def test_all_starters_are_bounded_role_only_queries_and_empty_private_plans_are_rejected(empty_platform):
    db, _, alice, _ = empty_platform
    searches = discovery.starter_searches(list(discovery.STARTERS))
    assert len(searches) == 10
    assert all(search.fields == 'title' and not search.seniority and not search.categories for search in searches)
    assert all(1 <= len(search.query.split(' OR ')) <= 5 for search in searches)
    with Store(db) as store, pytest.raises(ValueError, match='between 1 and 10'):
        search_presets.insert(store, alice, 'Empty plan', [])


@pytest.mark.parametrize('mode', ['collect', 'pipeline'])
def test_unselected_search_blocks_manual_and_already_queued_collection(platform, monkeypatch, mode):
    db, key, alice, _ = platform
    with Store(db) as store:
        ident = store.enqueue(alice, mode)
        run = store.claim()
        with store.transaction():
            store.db.execute('UPDATE workspace_state SET search_initialized=0 WHERE user_id=?', (alice,))
        with pytest.raises(ValueError, match='Choose a search'):
            store.enqueue(alice, mode)
        def no_source(**kwargs):
            raise AssertionError('An unselected account must not open a source client')
        monkeypatch.setattr('job_radar.platform.run_execution.FreehireClient', no_source)
        with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail('No paid request allowed'))) as client:
            assert execute_run(store, Vault(key), run, client=client) == 'partial'
        row = store.db.execute('SELECT error FROM app_runs WHERE id=?', (ident,)).fetchone()
        assert row['error'] == discovery.SEARCH_REQUIRED
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
    with TestClient(create_app(db, key)) as web:
        csrf = sign_in(web)
        page = web.get('/runs').text
        assert 'disabled' in re.search(r'<button[^>]*>Collect positions</button>', page)[0]
        assert 'disabled' not in re.search(r'<button[^>]*>Evaluate stored jobs</button>', page)[0]
        result = web.post('/runs', data={'csrf': csrf, 'mode': mode}, follow_redirects=False)
        assert result.status_code == 303 and result.headers['location'] == '/searches#search-start'


def test_schedule_cannot_collect_until_a_search_is_chosen(platform):
    db, _, alice, _ = platform
    with Store(db) as store:
        settings = store.settings(alice).model_copy(update={'screening': 'rules', 'summaries': False})
        store.save_settings(alice, settings)
        with store.transaction():
            store.db.execute('UPDATE workspace_state SET search_initialized=0 WHERE user_id=?', (alice,))
        scheduling.save(store, alice, True, 1, clock=100)
        assert scheduling.tick(store, clock=86501) is None
        assert scheduling.get(store, alice)['blocked_reason'] == 'search'
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        with store.transaction():
            store.initialize_search(alice)
        assert scheduling.tick(store, clock=86802)
