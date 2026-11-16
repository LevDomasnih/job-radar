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
        page.goto(origin+'/preferences/location')
        page.locator('[name="loc_0_area"]').select_option('cities')
        page.locator('[name="loc_0_cities"]').fill('Berlin')
        page.locator('[name="loc_0_work_mode"][value="hybrid"]').check()
        page.get_by_role('button', name='Add location', exact=True).click()
        page.locator('[name="loc_1_area"]').select_option('region')
        page.locator('[name="loc_1_region"]').select_option('eu')
        page.locator('[name="loc_1_work_mode"][value="remote"]').check()
        page.get_by_label('Visa sponsorship', exact=True).select_option('required')
        for size in ['100%', '200%']:
            page.evaluate('v=>document.documentElement.style.fontSize=v', size)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), ('locations', width, size)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.get_by_role('button', name='Save preferences', exact=True).click()
        expect(page.get_by_text('Changes saved.', exact=True)).to_be_visible()
        page.goto(origin+'/preferences/search')
        page.get_by_label('Full-time', exact=True).check()
        page.get_by_label('Posting languages', exact=True).select_option(['en','de'])
        page.get_by_label('Working languages (optional)', exact=True).fill('English fluent, German B2')
        page.get_by_label('Search breadth', exact=True).select_option('exploratory')
        page.get_by_label('Search notes (optional)', exact=True).fill('Include infrastructure titles.')
        for size in ['100%', '200%']:
            page.evaluate('v=>document.documentElement.style.fontSize=v', size)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), ('search', width, size)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.get_by_role('button', name='Save preferences', exact=True).click()
        expect(page.get_by_text('Changes saved.', exact=True)).to_be_visible()
        with Store(db) as store:
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        search_link=page.locator('.sidebar a[href="/searches"]')
        if not search_link.is_visible():page.get_by_role('button',name='More',exact=True).click()
        search_link.click()
        expect(page).to_have_url(origin+'/searches')
        page.get_by_role('button', name='Suggest searches', exact=True).click()
        expect(page.get_by_text('Waiting for worker', exact=True)).to_be_visible()
        with Store(db) as store, httpx.Client(transport=httpx.MockTransport(lambda _: response())) as client:
            assert execute_run(store, Vault(key), store.claim(), client=client) == 'complete'
            assert store.settings(alice).searches is None
        if not javascript: page.reload()
        expect(page.get_by_role('button', name='Apply suggestions', exact=True)).to_be_visible(timeout=12000)
        expect(page.get_by_text('12+ source positions', exact=False).first).to_be_visible()
        expect(page.get_by_text('1 distinct positions across the samples.', exact=False)).to_be_visible()
        assert page.get_by_text('seen in earlier samples', exact=False).count()==4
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
            settings=store.settings(alice)
            assert len(settings.searches) == 4
            assert settings.searches[0].cities==['Berlin']
            assert settings.searches[1].work_mode==['remote']
            assert all(s.posting_languages==['en','de'] and s.employment_types==['full_time'] for s in settings.searches)
            assert settings.search_notes=='Include infrastructure titles.'
            assert store.db.execute('SELECT count(*) FROM usage_ledger').fetchone()[0] == 1
            assert not store.db.execute('SELECT 1 FROM deliveries').fetchone()
        assert not errors
        browser.close()
