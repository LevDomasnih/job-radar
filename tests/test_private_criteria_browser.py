"""Criterion explanations, phone geometry, direct controls and native forms."""
import os
import pytest

from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import platform
from test_workspace_navigation import browser_page


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline criterion UI check')
@pytest.mark.parametrize('width,javascript',[(375,True),(1440,True),(375,False)])
def test_private_criteria_controls_and_type_explanations(platform,width,javascript):
    from playwright.sync_api import expect,sync_playwright
    db,_,alice,_=platform
    with dashboard_server(platform) as origin,sync_playwright() as pw:
        browser,context,page=browser_page(pw,origin,platform,width=width,javascript=javascript,
            engine='webkit' if width==375 and javascript else 'chromium')
        page.goto(origin+'/criteria')
        expect(page.get_by_role('heading',name='Default criteria',exact=True)).to_be_visible()
        expect(page.get_by_role('heading',name='Your custom criteria',exact=True)).to_be_visible()
        assert page.locator('input[name="id"]').count()==0
        toggle=page.get_by_role('switch',name='Use Technical fit',exact=True)
        expect(toggle).to_be_checked()
        toggle.focus();toggle.press('Space')
        expect(toggle).not_to_be_checked()
        toggle.focus();toggle.press('Enter')
        expect(toggle).to_be_checked()
        assert page.locator('.criterion-title').get_by_text('Enabled',exact=True).count()==0
        assert page.locator('.criterion-toggle button').filter(has_text='Disable').count()==0
        assert toggle.bounding_box()['height']>=48
        assert page.locator('#criterion-technical_fit [name=enabled]').count()==1
        new=page.locator('form[action="/criteria/new"]')
        new.get_by_label('Type',exact=True).select_option('rating')
        expect(new.get_by_text('A score from 0–10.',exact=False)).to_be_visible()
        expect(new.get_by_label('Low-score evidence')).to_be_visible()
        if javascript:
            expect(new.locator('p[data-kind-fields="requirement"]')).to_be_hidden()
            expect(new.get_by_label('Possible labels (comma-separated)')).to_be_hidden()
        new.get_by_label('Type',exact=True).select_option('label')
        expect(new.get_by_text('Labels describe jobs without changing Match.',exact=False)).to_be_visible()
        new.get_by_label('Name',exact=True).fill('Private ownership model')
        new.get_by_label('What to evaluate',exact=True).fill('Identify the ownership model explicitly described in the posting.')
        new.get_by_label('Possible labels (comma-separated)').fill('individual, shared')
        new.get_by_role('button',name='Add criterion +',exact=True).click()
        expect(page.get_by_text('Private ownership model',exact=True)).to_be_visible()
        with Store(db) as store:
            criterion=next(c for c in store.settings(alice).criteria if c.name=='Private ownership model')
            assert criterion.kind=='label' and criterion.options==['individual','shared']
        card=page.locator('#criterion-'+criterion.id)
        card.get_by_text('Edit rules',exact=False).click()
        card.get_by_label('Name',exact=True).fill('Private decision ownership')
        card.get_by_role('button',name='Save rules',exact=True).click()
        expect(page.get_by_text('Private decision ownership',exact=True)).to_be_visible()
        # All controls retain the shared dimensions, including quick toggles.
        if javascript:
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert page.locator('main a.button[href="/weights"]').count()==0
            page.evaluate("document.documentElement.style.fontSize='200%'")
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.evaluate("document.documentElement.style.fontSize=''")
            page.screenshot(path=f'/tmp/job-radar-private-criteria-{width}.png',full_page=True)
        page.locator('main').screenshot(path=f'/tmp/job-radar-criterion-cards-{width}-{javascript}.png')
        browser.close()
