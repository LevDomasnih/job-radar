"""Criterion explanations, phone geometry, direct controls and native forms."""
import os
import pytest
from browser_helpers import submit_native

from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import platform
from test_workspace_navigation import browser_page


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline criterion UI check')
@pytest.mark.parametrize('width,javascript',[(375,True),(1440,True),(375,False)])
def test_private_criteria_controls_and_type_explanations(browser_factory, browser_artifacts, platform,width,javascript):
    from playwright.sync_api import expect
    db,_,alice,_=platform
    with dashboard_server(platform) as origin:
        browser,context,page=browser_page(browser_factory,origin,platform,width=width,javascript=javascript,
            engine='webkit' if width==375 and javascript else 'chromium')
        page.goto(origin+'/criteria')
        expect(page.get_by_role('heading',name='Default criteria',exact=True)).to_be_visible()
        expect(page.get_by_role('heading',name='Your custom criteria',exact=True)).to_be_visible()
        assert page.locator('input[name="id"]').count()==0
        toggle=page.get_by_role('switch',name='Use Technical fit',exact=True)
        expect(toggle).to_be_checked()
        toggle.focus()
        if javascript:toggle.press('Space')
        else:submit_native(page, toggle, key='Space')
        expect(toggle).not_to_be_checked()
        toggle.focus()
        if javascript:toggle.press('Enter')
        else:submit_native(page, toggle, key='Enter')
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
        submit_native(page, new.get_by_role('button',name='Add criterion +',exact=True))
        expect(page.get_by_text('Private ownership model',exact=True)).to_be_visible()
        with Store(db) as store:
            criterion=next(c for c in store.settings(alice).criteria if c.name=='Private ownership model')
            assert criterion.kind=='label' and criterion.options==['individual','shared']
        card=page.locator('#criterion-'+criterion.id)
        card.locator('summary').filter(has_text='Edit').click()
        card.get_by_label('Name',exact=True).fill('Private decision ownership')
        submit_native(page, card.get_by_role('button',name='Save rules',exact=True))
        expect(page.get_by_text('Private decision ownership',exact=True)).to_be_visible()
        # All controls retain the shared dimensions, including quick toggles.
        if javascript:
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert page.locator('main a.button[href="/weights"]').count()==0
            page.evaluate("document.documentElement.style.fontSize='200%'")
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.evaluate("document.documentElement.style.fontSize=''")
            page.screenshot(path=str(browser_artifacts / f'private-criteria-{width}.png'),full_page=True)
        page.locator('main').screenshot(path=str(browser_artifacts / f'criterion-cards-{width}-{javascript}.png'))

@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline criterion save check')
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_switch_saves_without_navigation_and_keeps_drafts_focus_and_pending_reads(browser_factory, platform,engine):
    from playwright.sync_api import expect
    with dashboard_server(platform) as origin:
        browser,context,page=browser_page(browser_factory,origin,platform,engine=engine)
        page.goto(origin+'/criteria')
        errors=[];documents=[];dialogs=[];held=[];reads=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('request',lambda request:documents.append(request.url) if request.is_navigation_request() else reads.append(request.url))
        page.on('dialog',lambda dialog:(dialogs.append(dialog.message),dialog.dismiss()))
        page.evaluate('window.switchMarker=document.querySelector("main");window.scrollTo(0,300)')
        card=page.locator('#criterion-technical_fit')
        card.locator('summary').click()
        field=card.locator('textarea[name="instructions"]')
        field.fill('Keep this private draft while switching the criterion.')
        toggle=card.get_by_role('switch')
        page.route('**/criteria/technical_fit/toggle',lambda route:held.append(route))
        toggle.click()
        expect(toggle).to_have_attribute('aria-disabled','true')
        scroll=page.evaluate('scrollY')
        expect(toggle).to_be_focused()
        # Repeated activation while pending must not submit again.
        toggle.press('Enter')
        assert len(held)==1
        held.pop().continue_()
        expect(toggle).not_to_be_checked()
        expect(toggle).to_be_focused()
        expect(field).to_have_value('Keep this private draft while switching the criterion.')
        assert page.evaluate('window.switchMarker===document.querySelector("main") && scrollY=== '+str(scroll))
        assert not documents and not dialogs
        assert all(url.endswith('/criteria/technical_fit/toggle') for url in reads)
        # Saving the editor cannot undo the separate switch, and its guard stays live.
        page.locator('.sidebar a[href="/preferences"]').click()
        dialog=page.locator('#unsaved-dialog')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button',name='Stay',exact=True).click()
        expect(dialog).to_be_hidden()
        assert not dialogs
        expect(field).to_have_value('Keep this private draft while switching the criterion.')
        submit_native(page, card.get_by_role('button',name='Save rules',exact=True))
        expect(page.get_by_role('switch',name='Use Technical fit',exact=True)).not_to_be_checked()
        # A navigation clicked during a save waits for its committed state.
        held.clear();reads.clear()
        page.get_by_role('switch',name='Use Technical fit',exact=True).click()
        expect(page.get_by_role('switch',name='Use Technical fit',exact=True)).to_have_attribute('aria-disabled','true')
        page.locator('.sidebar a[href="/preferences"]').click()
        assert not any('/preferences' in url for url in reads)
        held.pop().continue_()
        expect(page).to_have_url(origin+'/preferences')
        page.locator('.sidebar a[href="/criteria"]').click()
        expect(page.get_by_role('switch',name='Use Technical fit',exact=True)).to_be_checked()
        # If Back is still loading, acting on the visible view cancels it and
        # restores its URL as well as preserving the current DOM.
        page.unroute('**/criteria/technical_fit/toggle')
        page.route('**/preferences',lambda route:None)
        page.evaluate('history.back()')
        expect(page).to_have_url(origin+'/preferences')
        expect(page.locator('main')).to_have_attribute('aria-busy','true')
        page.get_by_role('switch',name='Use Technical fit',exact=True).click()
        expect(page).to_have_url(origin+'/criteria')
        expect(page.get_by_role('switch',name='Use Technical fit',exact=True)).not_to_be_checked()
        assert not errors

@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline uncertain save check')
@pytest.mark.parametrize('failure',['lost_response','wrong_workspace','forbidden'])
def test_switch_unconfirmed_response_never_claims_success_or_replays(browser_factory, platform,failure):
    from playwright.sync_api import expect
    with dashboard_server(platform) as origin:
        browser,context,page=browser_page(browser_factory,origin,platform)
        page.goto(origin+'/criteria')
        card=page.locator('#criterion-technical_fit');toggle=card.get_by_role('switch')
        calls=[];documents=[]
        page.on('request',lambda request:documents.append(request.url) if request.is_navigation_request() else None)
        def fail(route):
            calls.append(route.request.url)
            if failure=='forbidden':route.fulfill(status=403,content_type='text/html',body='Form expired')
            else:
                response=route.fetch()
                if failure=='lost_response':route.abort('connectionreset')
                else:route.fulfill(response=response,json=response.json()|{'owner':'different-owner'})
        page.route('**/criteria/technical_fit/toggle',fail)
        toggle.click()
        expect(card.get_by_role('link',name='Reload to check')).to_be_visible()
        expect(toggle).to_be_checked()  # Last confirmed state, never a false success.
        toggle.press('Enter')
        assert len(calls)==1 and not documents
        with Store(platform[0]) as store:
            assert next(c for c in store.settings(platform[2]).criteria if c.id=='technical_fit').enabled==(failure=='forbidden')
        card.get_by_role('link',name='Reload to check').click()
        expect(page.get_by_role('switch',name='Use Technical fit',exact=True)).to_have_attribute('aria-checked',str(failure=='forbidden').lower())
        assert page.get_by_role('switch',name='Use Technical fit',exact=True).get_attribute('aria-disabled') is None
