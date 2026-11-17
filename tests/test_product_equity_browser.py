"""Offline native/enhanced preference editing and visible review evidence."""
import os
from pathlib import Path

import pytest

from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.models import Assessment, BenefitFlag, Finding
from job_radar.platform.results import save_evaluation, record_result
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform
from test_product_equity_preferences import settings_for_test
from browser_helpers import reveal_navigation


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width,engine,javascript',[(320,'chromium',False),(375,'webkit',True),(1440,'chromium',True)])
def test_product_review_equity_preferences_and_search_setup(platform,width,engine,javascript):
    from playwright.sync_api import expect,sync_playwright
    db,key,alice,_=platform
    with Store(db) as store:
        current=store.settings(alice)
        store.save_settings(alice,settings_for_test(cv_context=current.cv_context,target_roles=current.target_roles))
    captures=Path('/tmp/job-radar-product-equity-browser');captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin,sync_playwright() as pw:
        browser=getattr(pw,engine).launch()
        context=browser.new_context(viewport={'width':width,'height':900},java_script_enabled=javascript)
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        page.get_by_role('button',name='Sign in',exact=True).click()
        reveal_navigation(page,'/preferences/products').click()
        page.get_by_label('Product anti-interests',exact=True).fill('Adtech')
        page.get_by_role('button',name='Save preferences',exact=True).click()
        expect(page.get_by_label('Product anti-interests',exact=True)).to_have_value('Adtech')
        assert 'without automatic exclusion' in page.content()
        reveal_navigation(page,'/preferences/compensation').click()
        page.get_by_label('Equity expected',exact=True).check()
        page.get_by_role('button',name='Save compensation',exact=True).click()
        expect(page.get_by_label('Equity expected',exact=True)).to_be_checked()
        reveal_navigation(page,'/weights').click()
        page.get_by_label('Weight for Equity availability',exact=True).fill('2')
        page.get_by_role('button',name='Save weights',exact=True).click()
        expect(page.get_by_label('Weight for Equity availability',exact=True)).to_have_value('2.0')
        with Store(db) as store:
            settings=store.settings(alice)
            job=dict(store.db.execute('SELECT * FROM jobs').fetchone())
            result=Assessment(findings=[Finding(criterion_id='technical_fit',value=8,confidence=.9,evidence=['[p1] Build backend systems.'])],
                equity=BenefitFlag(value='no',confidence=.9,evidence=['[p1] No employee equity awards.']),
                product_caution=BenefitFlag(value='yes',confidence=.9,evidence=['[p1] Build advertising software.'],reason='Advertising overlaps your anti-interests.'))
            save_evaluation(store,alice,job,evaluation_key(job,settings),result,settings)
            run=store.enqueue(alice,'evaluate');record_result(store,alice,run,job,result,settings)
            with store.db:store.db.execute("UPDATE app_runs SET status='complete' WHERE id=?",(run,))
        for path in ['/?view=review','/jobs/1','/runs/'+run,'/searches']:
            page.goto(origin+path)
            if path=='/?view=review':expect(page.get_by_text('Product review',exact=True)).to_be_visible()
            elif path=='/jobs/1':
                expect(page.get_by_role('heading',name='Product review',exact=True)).to_be_visible()
                expect(page.get_by_role('heading',name='Equity preference',exact=True)).to_be_visible()
                expect(page.get_by_text('0/10 · weight 2.0',exact=True)).to_be_visible()
                assert page.locator('.detail-match').inner_text().startswith('2.7')
            elif path.startswith('/runs/'):
                expect(page.get_by_text('Product overlaps your anti-interests.',exact=True)).to_be_visible()
            else:
                expect(page.get_by_role('heading',name='Search setup.',exact=True)).to_be_visible()
                expect(page.get_by_role('heading', name='Current search', exact=True)).to_be_visible()
                assert not page.locator('#search-advanced').evaluate('e=>e.open')
            for scale in ['100%','200%']:
                page.evaluate('value=>document.documentElement.style.fontSize=value',scale)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(path,width,scale)
            page.evaluate('document.documentElement.style.fontSize="100%"')
            if javascript:page.screenshot(path=str(captures/((path.split('?')[0].rsplit('/',1)[-1] or 'inbox')+f'-{width}.png')),full_page=True)
        reveal_navigation(page,'/preferences/compensation').click()
        page.get_by_label('Equity expected',exact=True).uncheck()
        page.get_by_role('button',name='Save compensation',exact=True).click()
        expect(page.get_by_label('Equity expected',exact=True)).not_to_be_checked()
        reveal_navigation(page,'/weights').click()
        assert page.get_by_label('Weight for Equity availability',exact=True).count()==0
        with Store(db) as store:
            assert not store.settings(alice).equity_expected and store.settings(alice).equity_weight==2
            assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==1
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not errors
        browser.close()
