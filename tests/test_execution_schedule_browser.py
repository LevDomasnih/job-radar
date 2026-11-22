"""Native/enhanced execution choice, setup completion and first-run progress."""
import os
import time

import pytest

from browser_helpers import submit_native, reveal_navigation
from job_radar.platform import scheduling, sessions
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width,engine,javascript',[(320,'chromium',False),(375,'webkit',True),(1440,'chromium',True)])
def test_execution_choice_and_setup_ready_first_run(browser_factory, browser_artifacts, platform,width,engine,javascript):
    from playwright.sync_api import expect
    db,key,alice,_=platform
    with Store(db) as store:
        settings=store.settings(alice)
        settings.summaries=False
        settings.target_roles=''
        store.save_settings(alice,settings)
        with store.transaction():store.db.execute('UPDATE workspace_state SET setup_complete=0 WHERE user_id=?',(alice,))
        token=sessions.issue(store,alice)
    captures=browser_artifacts;captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin:
        browser=browser_factory(engine)
        context=browser.new_context(viewport={'width':width,'height':1000},java_script_enabled=javascript)
        context.add_cookies([{'name':'jr_session','value':token,'url':origin}])
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/overview')
        expect(page.locator('.configuration-missing [data-setup-part="schedule"]')).to_be_visible()
        expect(page.get_by_role('button',name='Run pipeline',exact=True)).to_have_count(0)
        page.locator('.configuration-missing [data-setup-part="schedule"] a').click()
        expect(page.get_by_label('Automatic',exact=True)).to_be_checked()
        expect(page.get_by_label('Run every',exact=True)).to_have_value('1')
        expect(page.get_by_role('combobox',name='Interval unit',exact=True)).to_have_value('days')
        with Store(db) as store:assert not store.db.execute('SELECT 1 FROM pipeline_schedules').fetchone()
        page.get_by_role('combobox',name='Interval unit',exact=True).select_option('hours')
        page.get_by_label('Run every',exact=True).fill('3')
        submit_native(page,page.get_by_role('button',name='Save schedule',exact=True))
        expect(page.get_by_text('Waiting for your confirmation on Overview to start the first run and activate the schedule.',exact=True)).to_be_visible()
        for scale in ['100%','200%']:
            page.evaluate('v=>document.documentElement.style.fontSize=v',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(captures/f'automatic-{width}.png'),full_page=True)
        stamp=time.time()
        with Store(db) as store:
            assert not scheduling.tick(store,stamp)
        page.goto(origin+'/preferences/target-role')
        page.get_by_label('Roles & work you want',exact=True).fill('Backend engineer')
        submit_native(page,page.get_by_role('button',name='Save profile',exact=True))
        with Store(db) as store:
            # Setup is complete, but the first run waits for explicit confirmation on Overview.
            assert not scheduling.tick(store,stamp+11)
            assert scheduling.get(store,alice)['first_run_pending']
        reveal_navigation(page,'/overview').click()
        expect(page.locator('.overview-configuration')).to_have_count(0)
        expect(page.get_by_role('heading',name='Ready to start your first pipeline',exact=True)).to_be_visible()
        submit_native(page,page.get_by_role('button',name='Start first pipeline & activate schedule',exact=True))
        expect(page).to_have_url(origin+'/overview')
        expect(page.get_by_role('button',name='Cancel run',exact=True)).to_be_visible()
        with Store(db) as store:
            run=store.db.execute("SELECT id FROM app_runs WHERE status='queued'").fetchone()[0]
            schedule=scheduling.get(store,alice)
            assert not schedule['first_run_pending']
            assert schedule['next_run_at'] is not None and schedule['next_run_at'] > time.time()+2.5*3600
        expect(page.locator('[data-pipeline-summary] [data-pipeline-state="running"]')).to_have_text('Run in progress')
        expect(page.locator(f'[data-pipeline-summary] a[href="/runs/{run}"]')).to_be_visible()
        with Store(db) as store:
            with store.transaction():store.db.execute("UPDATE app_runs SET status='complete' WHERE id=?",(run,))
        page.reload()
        # A ready user can still run manually while Automatic is selected.
        submit_native(page,page.get_by_role('button',name='Run pipeline',exact=True))
        expect(page).to_have_url(origin+'/overview')
        expect(page.get_by_role('button',name='Cancel run',exact=True)).to_be_visible()
        with Store(db) as store:
            manual=store.db.execute("SELECT id FROM app_runs WHERE status='queued'").fetchone()[0]
        reveal_navigation(page,'/connections').click()
        page.get_by_role('link',name='Schedule',exact=True).click()
        page.get_by_label('Manual only',exact=True).check()
        if javascript:expect(page.get_by_label('Run every',exact=True)).to_be_hidden()
        submit_native(page,page.get_by_role('button',name='Save schedule',exact=True))
        expect(page.get_by_label('Manual only',exact=True)).to_be_checked()
        for scale in ['100%','200%']:
            page.evaluate('v=>document.documentElement.style.fontSize=v',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(captures/f'manual-{width}.png'),full_page=True)
        with Store(db) as store:
            schedule=scheduling.get(store,alice)
            assert schedule['mode_selected'] and not schedule['enabled']
            assert schedule['interval_value']==3 and schedule['interval_unit']=='hours'
            assert store.db.execute('SELECT status FROM app_runs WHERE id=?',(manual,)).fetchone()[0]=='queued'
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not errors
