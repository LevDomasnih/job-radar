"""Reusable help, login destinations and live, owner-private setup readiness."""
import re

from fastapi.testclient import TestClient

from job_radar.platform import cv
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import PASSWORD, empty_platform, platform, sign_in
from test_search_setup import checklist_row


def checked(html, ident):
    return 'checked' in re.search(r'<input[^>]*>', checklist_row(html, ident))[0]


def test_guide_is_revisitable_private_and_read_only_and_default_login_is_overview(empty_platform):
    db, key, alice, _ = empty_platform
    app = create_app(db, key)
    with TestClient(app) as client:
        for path in ('/setup', '/how-it-works'):
            assert client.get(path, follow_redirects=False).status_code == 303
        client.get('/login')
        response = client.post('/login', data={'csrf': client.cookies['jr_login_csrf'],
            'email': 'alice@example.test', 'password': PASSWORD})
        assert response.url.path == '/overview'
        with Store(db) as store:
            before = store.settings(alice).model_dump_json()
        for _ in range(2):
            legacy = client.get('/setup', follow_redirects=False)
            assert legacy.status_code == 303 and legacy.headers['location'] == '/how-it-works'
            page = client.get('/how-it-works')
            assert page.status_code == 200 and page.headers['cache-control'] == 'no-store'
            assert 'How it works.' in page.text and 'Go to Overview' in page.text
            assert 'name="cv_file"' not in page.text
            assert 'Search finds postings. Evaluation checks the fit.' in page.text and 'Ranking weights' in page.text
            notes = page.text.index('data-navigation-group="notes"')
            guide = page.text.index('guide-navigation')
            settings = page.text.index('data-navigation-group="settings"')
            assert notes < guide < settings
            assert '<svg' not in page.text[guide:settings]
            assert 'href="/how-it-works" class="selected" aria-current=page' in page.text
        with Store(db) as store:
            assert store.settings(alice).model_dump_json() == before
            assert not store.search_initialized(alice)
            for table in ('app_runs', 'usage_ledger', 'deliveries', 'email_deliveries'):
                assert not store.db.execute('SELECT 1 FROM '+table).fetchone()
        client.cookies.clear()
        client.get('/login?next=/preferences/target-role')
        response = client.post('/login', data={'csrf': client.cookies['jr_login_csrf'],
            'email': 'alice@example.test', 'password': PASSWORD, 'next': '/preferences/target-role'})
        assert response.url.path == '/preferences/target-role'


def test_checklist_follows_real_profile_search_key_and_budget_and_disappears(empty_platform):
    db, key, alice, bob = empty_platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        html = client.get('/overview').text
        for ident in ('cv', 'target-role', 'search-plan', 'openrouter', 'schedule'):
            assert not checked(html, ident)
        for ident in ('location', 'criteria', 'weights', 'notifications'):
            assert checked(html, ident)
        for check in re.findall(r'<input type="checkbox"[^>]*>', html):
            assert 'disabled' in check and 'name=' not in check
        assert 'Finish setting up your personal profile' not in html
        # Save through the real source sections; checklist itself has no mutation.
        client.post('/preferences/target-role', data={'csrf': csrf, 'target_roles': 'Backend engineer'})
        with Store(db) as store:
            cv.replace(store, Vault(key), alice, 'none', 'cv.pdf', b'private synthetic document', 'Python developer.')
            store.save_secret(alice, 'openrouter', 'synthetic-owner-key', Vault(key))
        assert client.post('/connections/schedule', data={'csrf': csrf, 'schedule_editor':'2', 'mode':'manual'}).status_code == 200
        client.post('/searches', data={'csrf': csrf, 'action': 'save', 'count': '1',
            '0_name': 'Backend', '0_query': 'backend'})
        assert 'overview-configuration-heading' not in client.get('/overview').text
        with Store(db) as store:
            settings = store.settings(alice)
            settings.run_budget = 0
            store.save_settings(alice, settings)
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        assert not checked(client.get('/overview').text, 'budget')
        with Store(db) as store:
            settings = store.settings(alice)
            settings.screening = 'rules'
            settings.summaries = False
            store.save_settings(alice, settings)
        assert 'overview-configuration-heading' not in client.get('/overview').text
        sign_in(client, 'bob@example.test')
        html = client.get('/overview').text
        assert not checked(html, 'cv') and not checked(html, 'openrouter')
        assert 'synthetic-owner-key' not in html and 'Python developer.' not in html


def test_only_enabled_integrations_need_configuration_and_paused_search_is_configured(platform):
    db, key, alice, _ = platform
    with Store(db) as store:
        settings = store.settings(alice)
        settings.summaries = False
        settings.searches = [s.model_copy(update={'enabled': False}) for s in settings.searches]
        settings.telegram_enabled = True
        settings.telegram_commands_enabled = True
        store.save_settings(alice, settings)
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        client.post('/connections/schedule', data={'csrf':csrf, 'schedule_editor':'2', 'mode':'manual'})
        html = client.get('/overview').text
        assert checked(html, 'search-plan') and 'Saved · paused' in html
        assert not checked(html, 'notifications') and not checked(html, 'telegram-commands')
        with Store(db) as store:
            store.save_secret(alice, 'telegram', 'synthetic-bot-token', Vault(key))
            settings = store.settings(alice)
            settings.telegram_chat = '-12345'
            settings.telegram_command_user = '12345'
            store.save_settings(alice, settings)
        assert 'overview-configuration-heading' not in client.get('/overview').text
        with Store(db) as store:
            settings = store.settings(alice)
            settings.email_enabled = True
            store.save_settings(alice, settings)
            with store.db: store.db.execute('UPDATE users SET email_verified_at=NULL WHERE id=?', (alice,))
        assert not checked(client.get('/overview').text, 'notifications')


def test_key_failures_are_revision_bound_and_budget_counts_held_reservations(platform):
    db, key, alice, _ = platform
    with Store(db) as store:
        store.save_secret(alice, 'openrouter', 'synthetic-first-key', Vault(key))
        revision = store.secret_status(alice)['openrouter']
        with store.db:
            store.db.execute("INSERT INTO connection_checks(user_id,kind,status,checked_at,secret_updated_at) VALUES (?,'openrouter','invalid','now',?)", (alice, revision))
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        client.post('/connections/schedule', data={'csrf':csrf, 'schedule_editor':'2', 'mode':'manual'})
        assert not checked(client.get('/overview').text, 'openrouter')
        with Store(db) as store:
            store.save_secret(alice, 'openrouter', 'synthetic-replacement-key', Vault(key))
            assert store.secret_status(alice)['openrouter'] != revision
        assert 'overview-configuration-heading' not in client.get('/overview').text
        with Store(db) as store:
            settings = store.settings(alice)
            settings.monthly_budget = settings.run_budget
            store.save_settings(alice, settings)
            run = store.enqueue(alice, 'evaluate')
            assert store.reserve(alice, run, 'text', settings.monthly_budget, settings)
        assert not checked(client.get('/overview').text, 'budget')
