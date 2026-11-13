"""Offline rendered flows, in-place navigation, no-JS fallback and text enlargement."""
import os
from pathlib import Path

import pytest

from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform
from test_workspace_completion import seed_history


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[320,375,1440])
def test_personal_search_overview_history_and_recovery_flows(platform,width):
    from playwright.sync_api import sync_playwright,expect
    with Store(platform[0]) as store:identities=seed_history(store,platform[2],65)
    captures=Path('/tmp/job-radar-workspace-browser');captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin,sync_playwright() as pw:
        browser=(pw.webkit if width==375 else pw.chromium).launch()
        context=browser.new_context(viewport={'width':width,'height':900})
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/login')
        expect(page.get_by_role('link',name='Forgot password?')).to_be_visible()
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        page.get_by_role('button',name='Sign in',exact=True).click()
        page.goto(origin+'/overview')
        page.evaluate('window.__workspaceCompletionMarker=1')
        if page.locator('[data-menu]').is_visible():page.locator('[data-menu]').click()
        page.locator('#main-navigation').get_by_role('link',name='Discovery searches',exact=True).click()
        expect(page.get_by_role('heading',name='Discovery searches.',exact=True)).to_be_visible()
        assert page.evaluate('window.__workspaceCompletionMarker')==1
        page.get_by_label('Start with a preset').select_option('frontend')
        page.get_by_role('button',name='Preview preset').click()
        expect(page.get_by_text('Preview — save searches to use this plan.',exact=True)).to_be_visible()
        page.locator('[name="0_query"]').fill('junior frontend')
        page.locator('[name="0_name"]').fill('My frontend search')
        page.get_by_role('button',name='Save searches',exact=True).click()
        expect(page.get_by_text('Changes saved.',exact=True)).to_be_visible()
        with Store(platform[0]) as store:assert store.settings(platform[2]).searches[0].query=='junior frontend'
        for path,name in [('/overview','overview'),('/searches','searches'),('/runs?view=runs','runs'),('/runs?view=email','email'),('/runs?view=usage&page=4','usage'),('/account','account')]:
            page.goto(origin+path)
            for scale in ['100%','200%']:
                page.evaluate('(value)=>document.documentElement.style.fontSize=value',scale)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,name,scale,page.evaluate("[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+.5).map(e=>[e.tagName,e.className,e.textContent.slice(0,80)])"))
            page.evaluate('document.documentElement.style.fontSize="100%"')
            page.screenshot(path=str(captures/f'{name}-{width}.png'),full_page=True)
        expect(page.get_by_role('heading',name='Account & access.',exact=True)).to_be_visible()
        page.get_by_text('Delete my account and private data',exact=True).click()
        expect(page.get_by_label('Type your account email to confirm')).to_be_visible()
        page.evaluate('document.documentElement.style.fontSize="200%"')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,'deletion expanded')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.goto(origin+'/runs?view=usage&page=4')
        expect(page.get_by_text('65 records · Page 4 of 4',exact=True)).to_be_visible()
        page.evaluate('window.__historyMarker=1')
        page.get_by_role('link',name='Previous',exact=True).click()
        expect(page.get_by_text('65 records · Page 3 of 4',exact=True)).to_be_visible()
        assert page.evaluate('window.__historyMarker')==1
        if width==375:
            with Store(platform[0]) as store,store.db:store.db.execute("UPDATE email_deliveries SET status='queued' WHERE id=?",(identities[-1],))
            page.goto(origin+'/runs?view=email')
            expect(page.locator('[data-live="deliveries"] .tag').first).to_have_text('Queued')
            with Store(platform[0]) as store,store.db:store.db.execute("UPDATE email_deliveries SET status='sent' WHERE id=?",(identities[-1],))
            expect(page.locator('[data-live="deliveries"] .tag').first).to_have_text('Accepted',timeout=12000)
        # Native links, GET filters and mutation forms work without enhancement.
        plain_context=browser.new_context(java_script_enabled=False,viewport={'width':width,'height':900})
        plain_context.add_cookies(context.cookies())
        plain=plain_context.new_page();plain.goto(origin+'/runs?view=runs&page=4')
        expect(plain.get_by_text('65 records · Page 4 of 4',exact=True)).to_be_visible()
        plain.get_by_role('link',name='Previous',exact=True).click()
        expect(plain.get_by_text('65 records · Page 3 of 4',exact=True)).to_be_visible()
        plain.goto(origin+'/searches')
        expect(plain.locator('[name="0_query"]')).to_have_value('junior frontend')
        plain_context.close()
        page.goto(origin+'/forgot-password')
        page.get_by_label('Email address').fill('missing@example.test')
        page.get_by_role('button',name='Send reset link',exact=True).click()
        expect(page.get_by_role('heading',name='Check your email.',exact=True)).to_be_visible()
        assert not errors
        browser.close()
