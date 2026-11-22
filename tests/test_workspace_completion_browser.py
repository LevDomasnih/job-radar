"""Offline rendered flows, in-place navigation, no-JS fallback and text enlargement."""
from browser_helpers import reveal_navigation, submit_native
import os
import re

import pytest

from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform
from test_workspace_completion import seed_history


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[320,375,1440])
def test_personal_search_overview_history_and_recovery_flows(browser_factory, browser_artifacts, platform,width):
    from playwright.sync_api import expect
    with Store(platform[0]) as store:identities=seed_history(store,platform[2],65)
    captures=browser_artifacts;captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin:
        browser=browser_factory("webkit" if width == 375 else "chromium")
        context=browser.new_context(viewport={'width':width,'height':900})
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/login')
        expect(page.get_by_role('link',name='Forgot password?')).to_be_visible()
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button',name='Sign in',exact=True))
        page.goto(origin+'/overview')
        page.evaluate('window.__workspaceCompletionMarker=1')
        reveal_navigation(page, '/searches').click()
        expect(page.get_by_role('heading',name='Search setup.',exact=True)).to_be_visible()
        assert page.evaluate('window.__workspaceCompletionMarker')==1
        expect(page.locator('form[data-search-plan]')).to_be_hidden()
        page.get_by_role('link',name='Browse presets',exact=False).click()
        page.get_by_role('checkbox',name='Frontend engineering',exact=False).check()
        submit_native(page,page.get_by_role('button',name='Preview selected presets'))
        submit_native(page,page.get_by_role('button',name='Adjust in Advanced'))
        expect(page.get_by_text('Preview — review this draft before using it.',exact=True)).to_be_visible()
        page.locator('[name="0_query"]').fill('junior frontend')
        page.locator('[name="0_name"]').fill('My frontend search')
        submit_native(page,page.get_by_role('button',name='Review search',exact=True))
        page.once('dialog',lambda dialog:dialog.accept())
        submit_native(page,page.get_by_role('button',name='Use this search',exact=True))
        expect(page.get_by_text('Changes saved.',exact=True)).to_be_visible()
        page.get_by_role('link',name='Edit queries',exact=True).click()
        with Store(platform[0]) as store:assert store.settings(platform[2]).searches[0].query=='junior frontend'
        page.get_by_text('Save a reusable search',exact=True).click()
        page.get_by_label('Preset name',exact=True).fill('Remote platform library')
        submit_native(page, page.get_by_role('button',name='Save as preset',exact=True))
        expect(page.get_by_text('Preset saved. Your active setup is unchanged.',exact=True)).to_be_visible()
        page.get_by_text(re.compile('^My presets ·')).click()
        row=page.locator('.preset-row').filter(has=page.get_by_text('Remote platform library',exact=True))
        submit_native(page, row.get_by_role('button',name='Duplicate',exact=True))
        expect(page.locator('.preset-row')).to_have_count(2)
        page.get_by_text(re.compile('^My presets ·')).click()
        row=page.locator('.preset-row').filter(has=page.get_by_text('Remote platform library',exact=True))
        row.get_by_text('Rename',exact=True).first.click()
        row.get_by_label('Preset name',exact=True).fill('Renamed private library')
        submit_native(page, row.get_by_role('button',name='Rename',exact=True))
        page.wait_for_load_state('load')
        page.get_by_text(re.compile('^My presets ·')).click()
        page.wait_for_function('() => document.documentElement.classList.contains("enhanced")')  # Edit after deferred listeners are ready.
        row=page.locator('.preset-row').filter(has=page.get_by_text('Renamed private library',exact=True))
        page.locator('[name="0_query"]').fill('unsaved query')
        assert page.locator('[name="0_query"]').evaluate('input => input.form !== null')
        row.get_by_role('button',name='Apply',exact=True).click()
        unsaved=page.locator('#unsaved-dialog')
        expect(unsaved).to_be_visible()
        unsaved.get_by_role('button',name='Stay',exact=True).click()
        expect(unsaved).to_be_hidden()
        expect(page.locator('[name="0_query"]')).to_have_value('unsaved query')
        row.get_by_role('button',name='Apply',exact=True).click()
        expect(unsaved).to_be_visible()
        submit_native(page, unsaved.get_by_role('button',name='Discard changes',exact=True))
        expect(page.locator('[name="0_query"]')).to_have_value('junior frontend')
        page.locator('[name="0_enabled"]').uncheck()
        submit_native(page,page.get_by_role('button',name='Review search',exact=True))
        page.once('dialog',lambda dialog:dialog.accept())
        submit_native(page,page.get_by_role('button',name='Use this search',exact=True))
        page.get_by_role('link',name='Edit queries',exact=True).click()
        expect(page.locator('[name="0_enabled"]')).not_to_be_checked()
        page.locator('[name="0_enabled"]').check()
        submit_native(page,page.get_by_role('button',name='Review search',exact=True))
        page.once('dialog',lambda dialog:dialog.accept())
        submit_native(page,page.get_by_role('button',name='Use this search',exact=True))
        page.get_by_role('link',name='Edit queries',exact=True).click()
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
        plain.goto(origin+'/searches/advanced')
        plain.get_by_text(re.compile('^My presets ·')).click()
        expect(plain.locator('[name="0_query"]')).to_have_value('junior frontend')
        library_row=plain.locator('.preset-row').filter(has=plain.get_by_text('Renamed private library',exact=True))
        library_row.get_by_role('button',name='Apply',exact=True).click()
        expect(plain.locator('[name="0_query"]')).to_have_value('junior frontend')
        plain_context.close()
        page.goto(origin+'/forgot-password')
        page.get_by_label('Email address').fill('missing@example.test')
        page.get_by_role('button',name='Send reset link',exact=True).click()
        expect(page.get_by_role('heading',name='Check your email.',exact=True)).to_be_visible()
        assert not errors

@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
def test_confirmed_ai_retry_and_coverage_on_phone(browser_factory, platform):
    import json
    import httpx
    from playwright.sync_api import expect
    from test_reliable_discovery import prepare,evaluate
    db,key,alice,bob=platform
    with Store(db) as store:
        prepare(store,key,alice)
        run,_=evaluate(store,key,alice,lambda _:httpx.Response(503))
        with store.db:
            store.db.execute("INSERT INTO ingestion_runs(id,batch_id,search_id,config_json,started_at,status,app_run_id,coverage_json) VALUES ('synthetic-coverage','batch','S01',?,'now','complete',?,?)",
                (json.dumps({'search':{'name':'Synthetic coverage'}}),run,json.dumps([{'query':1,'retrieved':5,'cap_reached':True,'next_offset':8,'query_bound_reached':False}])))
    with dashboard_server(platform) as origin:
        browser=browser_factory("webkit")
        context=browser.new_context(viewport={'width':375,'height':812})
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page()
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button',name='Sign in',exact=True))
        for path in ['/runs/'+run,'/jobs/1']:
            page.goto(origin+path)
            for scale in ['100%','200%']:
                page.evaluate('(value)=>document.documentElement.style.fontSize=value',scale)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(path,scale)
            page.evaluate('document.documentElement.style.fontSize="100%"')
            if path.startswith('/runs/'):
                expect(page.get_by_role('heading',name='Discovery coverage')).to_be_visible()
                expect(page.get_by_text('Query 1: 5 retrieved · run cap reached · backfill offset 8',exact=True)).to_be_visible()
        check=page.get_by_label('I accept another AI charge; earlier unconfirmed charges stay reserved.',exact=True)
        expect(check).not_to_be_checked()
        page.get_by_role('button',name='Retry evaluation',exact=True).click()
        with Store(db) as store:assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==1
        check.check()
        page.get_by_role('button',name='Retry evaluation',exact=True).click()
        expect(page).to_have_url(origin+'/jobs/1')
        expect(page.get_by_text('Evaluation in progress…',exact=True)).to_be_visible()
        with Store(db) as store:
            queued=store.db.execute("SELECT retry_ai,target_job_id FROM app_runs WHERE status='queued'").fetchone()
            assert queued['retry_ai']==1 and queued['target_job_id']==1
