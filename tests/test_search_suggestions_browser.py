"""Offline mobile/native and enhanced suggestion preview, editing and application."""
import os
import re
from pathlib import Path

import httpx
import pytest

from job_radar.platform import search_suggestions as suggestions
from job_radar.platform.security import Vault
from job_radar.platform.service import execute_run
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform
from test_search_suggestions import prepare, response, source_factory


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser check')
@pytest.mark.parametrize('width,engine,javascript', [(320, 'chromium', False), (375, 'webkit', True), (1440, 'chromium', True)])
def test_suggestion_generate_preview_edit_and_apply(platform, payload, monkeypatch, width, engine, javascript):
    from playwright.sync_api import expect, sync_playwright
    db, key, alice, _ = platform
    with Store(db) as store: prepare(store, key, alice)
    monkeypatch.setattr(suggestions, 'FreehireClient', source_factory(payload, []))
    captures = Path('/tmp/job-radar-search-suggestions-browser'); captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        context = browser.new_context(viewport={'width': width, 'height': 900}, java_script_enabled=javascript)
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page = context.new_page(); errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        page.get_by_role('button', name='Sign in', exact=True).click()
        page.goto(origin+'/preferences')
        page.get_by_role('link', name='Suggest searches →', exact=True).click()
        expect(page).to_have_url(origin+'/searches#search-suggestions')
        page.get_by_role('button', name='Suggest searches', exact=True).click()
        expect(page.get_by_text('Waiting for worker', exact=True)).to_be_visible()
        with Store(db) as store, httpx.Client(transport=httpx.MockTransport(lambda _: response())) as client:
            assert execute_run(store, Vault(key), store.claim(), client=client) == 'complete'
            assert store.settings(alice).searches is None
        if not javascript: page.reload()
        expect(page.get_by_role('button', name='Apply suggestions', exact=True)).to_be_visible(timeout=12000)
        expect(page.get_by_text('12+ source positions', exact=False).first).to_be_visible()
        for size in ['100%', '200%']:
            page.evaluate('v=>document.documentElement.style.fontSize=v', size)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), (width, size)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.locator('#search-suggestions').screenshot(path=str(captures/f'preview-{width}.png'))
        page.get_by_text('Search plan JSON', exact=True).click()
        expect(page.locator('#suggestion-json')).to_contain_text('backend engineer')
        if javascript:
            page.get_by_role('button', name='Copy JSON', exact=True).click()
            expect(page.locator('[data-copy-target="suggestion-json"]')).to_have_text(re.compile('Copied|Text selected'))
        if width == 375:
            page.once('dialog', lambda dialog: dialog.accept())
            page.get_by_role('button', name='Apply suggestions', exact=True).click()
            expect(page.get_by_text('Changes saved', exact=False)).to_be_visible()
            expect(page.get_by_role('button', name='Queries active', exact=True)).to_be_disabled()
            expect(page.get_by_text('These queries are your active setup.', exact=True)).to_be_visible()
        else:
            page.get_by_role('button', name='Edit queries', exact=True).click()
            expect(page.get_by_text('Preview — save setup to use these queries.', exact=True)).to_be_visible()
            page.get_by_label('Query', exact=True).first.fill('backend OR platform')
            page.get_by_role('button', name='Save setup', exact=True).click()
            expect(page.get_by_text('Changes saved', exact=False)).to_be_visible()
        with Store(db) as store:
            assert len(store.settings(alice).searches) == 2
            assert store.db.execute('SELECT count(*) FROM usage_ledger').fetchone()[0] == 1
            assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
        assert not errors
        browser.close()
