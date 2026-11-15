"""Offline profile onboarding/editing on phones, desktop and the native form fallback."""
import os
from pathlib import Path

import pytest

from job_radar.platform.models import Settings
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser check')
@pytest.mark.parametrize('width,engine,javascript', [(320, 'chromium', False), (375, 'webkit', True), (1440, 'chromium', True)])
def test_separate_profile_onboarding_validation_editing_and_reflow(platform, width, engine, javascript):
    from playwright.sync_api import expect, sync_playwright
    db, _, alice, _ = platform
    with Store(db) as store:
        store.save_settings(alice, Settings(profile_version=2, background='', salary_min=0))
        with store.db:
            store.db.execute('INSERT OR REPLACE INTO workspace_state(user_id,setup_complete) VALUES (?,0)', (alice,))
    captures = Path('/tmp/job-radar-profile-browser'); captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        context = browser.new_context(viewport={'width': width, 'height': 812}, java_script_enabled=javascript)
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
        page = context.new_page(); errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin + '/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        page.get_by_role('button', name='Sign in', exact=True).click()
        expect(page).to_have_url(origin + '/setup')
        assert page.locator('select').count() == 0
        expect(page.get_by_label('Current title (optional)', exact=True)).to_have_value('')
        page.get_by_label('Experience & skills', exact=True).fill('Built distributed Java and Python services.')
        page.get_by_label('Roles & work you want', exact=True).fill('Own platform architecture; open to hands-on team leadership.')
        page.get_by_text('Additional context (optional)', exact=True).click()
        page.get_by_label('Additional context', exact=True).fill('Avoid customer-facing consulting.')
        # Exercise server validation and draft recovery, independent of browser constraints.
        page.locator('form[action="/setup"]').evaluate('form => form.noValidate = true')
        page.get_by_label('Minimum base salary target', exact=True).fill('-1')
        page.get_by_role('button', name='Save profile and continue', exact=True).click()
        expect(page.get_by_role('alert')).to_be_visible()
        expect(page.get_by_label('Roles & work you want', exact=True)).to_have_value('Own platform architecture; open to hands-on team leadership.')
        expect(page.get_by_label('Additional context', exact=True)).to_have_value('Avoid customer-facing consulting.')
        page.get_by_label('Minimum base salary target', exact=True).fill('100000')
        for scale in ('100%', '200%'):
            page.evaluate('(scale) => document.documentElement.style.fontSize = scale', scale)
            page.evaluate('document.fonts.ready')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), ('setup', width, scale,
                page.evaluate("[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+.5).map(e=>[e.tagName,e.className,e.getBoundingClientRect().width,e.textContent.slice(0,80)])"))
        page.evaluate('document.documentElement.style.fontSize = "100%"')
        if javascript:
            page.screenshot(path=str(captures / f'setup-{width}.png'), full_page=True)
        assert page.locator('form[action="/setup"]').evaluate('form => form.checkValidity()'), page.evaluate("[...document.querySelector('form[action=\"/setup\"]').elements].filter(e=>!e.validity.valid).map(e=>[e.name,e.value,e.validationMessage])")
        page.get_by_role('button', name='Save profile and continue', exact=True).click()
        expect(page).to_have_url(origin + '/connections?section=keys&saved=1')
        page.goto(origin + '/preferences')
        expect(page.get_by_label('Experience & skills', exact=True)).to_have_value('Built distributed Java and Python services.')
        expect(page.get_by_label('Current title (optional)', exact=True)).to_have_value('')
        page.get_by_label('Current title (optional)', exact=True).fill('Platform developer')
        page.get_by_text('Education (optional)', exact=True).click()
        page.get_by_label('Education & qualifications', exact=True).fill('MSc Computer Science')
        page.get_by_label('Schools & universities', exact=True).fill('Example university')
        page.get_by_label('Focus (optional)', exact=True).fill('Distributed systems')
        page.get_by_label('Interests (optional)', exact=True).fill('Programming language design')
        page.get_by_role('button', name='Save profile', exact=False).click()
        expect(page.get_by_text('Changes saved.', exact=True)).to_be_visible()
        expect(page.get_by_label('Current title (optional)', exact=True)).to_have_value('Platform developer')
        expect(page.get_by_label('Focus (optional)', exact=True)).to_have_value('Distributed systems')
        for scale in ('100%', '200%'):
            page.evaluate('(scale) => document.documentElement.style.fontSize = scale', scale)
            page.evaluate('document.fonts.ready')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), ('preferences', width, scale,
                page.evaluate("""[...document.querySelectorAll('body *')].flatMap(e=>[...e.childNodes].filter(n=>n.nodeType===3 && n.textContent.trim()).map(n=>{const r=document.createRange();r.selectNodeContents(n);return [e.tagName,e.className,n.textContent,r.getBoundingClientRect().right]})).filter(r=>r[3]>innerWidth+.5)"""))
        page.evaluate('document.documentElement.style.fontSize = "100%"')
        page.screenshot(path=str(captures / f'preferences-{width}.png'), full_page=True)
        # Every preference page uses native saves and enhanced navigation. The
        # shell survives switches; the mobile More menu exposes all five links.
        from browser_helpers import reveal_navigation
        if javascript:
            page.evaluate('window.preferenceSidebar = document.querySelector(".sidebar")')
        for path, title, field, value, button in [
            ('/preferences/location', 'Location preferences.', 'Location notes (optional)', 'Dublin or Berlin; no relocation.', 'Save preferences'),
            ('/preferences/compensation', 'Compensation.', 'Minimum base salary target', '130000', 'Save compensation'),
            ('/preferences/products', 'Product preferences.', 'Product interests', 'Developer tools and infrastructure', 'Save preferences'),
            ('/weights', 'Ranking weights.', 'Weight for Technical fit', '3.0', 'Save weights'),
        ]:
            reveal_navigation(page, path).click()
            expect(page.get_by_role('heading', name=title, exact=True)).to_be_visible()
            if javascript:
                assert page.evaluate('window.preferenceSidebar === document.querySelector(".sidebar")')
            page.get_by_label(field, exact=True).fill(value)
            page.get_by_role('button', name=button, exact=True).click()
            expect(page.get_by_text('Changes saved.', exact=True)).to_be_visible()
            expect(page.get_by_label(field, exact=True)).to_have_value(value)
            for scale in ('100%', '200%'):
                page.evaluate('scale => document.documentElement.style.fontSize = scale', scale)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (path, width, scale, page.evaluate("[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+.5).map(e=>[e.tagName,e.className,e.textContent.slice(0,70),e.getBoundingClientRect().right])"))
            page.evaluate('document.documentElement.style.fontSize = "100%"')
            if javascript:
                page.screenshot(path=str(captures / f'{path.rsplit("/",1)[-1]}-{width}.png'), full_page=True)
            if javascript:
                page.evaluate('window.preferenceSidebar = document.querySelector(".sidebar")')
        with Store(db) as store:
            settings = store.settings(alice)
            assert settings.current_title == 'Platform developer'
            assert settings.profile_notes == 'Avoid customer-facing consulting.'
            assert settings.education == 'MSc Computer Science'
            assert settings.education_focus == 'Distributed systems'
            assert settings.education_interests == 'Programming language design'
            assert settings.work_preferences == 'Dublin or Berlin; no relocation.'
            assert settings.salary_min == 130000
            assert settings.product_interests == 'Developer tools and infrastructure'
            assert next(c for c in settings.criteria if c.id=='technical_fit').weight == 3
            assert store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?', (alice,)).fetchone()[0] == 1
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not errors
        browser.close()
