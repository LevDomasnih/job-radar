from browser_helpers import submit_native
"""Offline administrator flows, live updates and responsive layouts."""
import os
import time

import pytest

from job_radar.platform import scheduling
from job_radar.platform.store import Store
from test_dashboard import platform,PASSWORD
from test_browser import dashboard_server
from test_admin_operations import run


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[375,1440])
def test_admin_statistics_pause_cancel_and_revoke_access(browser_factory, browser_artifacts, platform,width):
    from playwright.sync_api import expect
    db,key,alice,bob=platform
    output=browser_artifacts;output.mkdir(exist_ok=True)
    with Store(db) as store:
        with store.db:
            store.db.execute("UPDATE users SET email_verified_at='verified' WHERE id=?",(bob,))
            run(store,bob,evaluated=4)
        scheduling.save(store,bob,True,2)
        identity=store.enqueue(bob,'pipeline')
    with dashboard_server(platform) as origin:
        browser=browser_factory("chromium")
        context=browser.new_context(viewport={'width':width,'height':1000})
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page()
        page.on('dialog',lambda dialog:dialog.accept())
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button',name='Sign in',exact=True))
        page.goto(origin+'/admin')
        page.evaluate('window.__operationsMarker=1')
        page.get_by_role('link',name='System health',exact=True).click()
        expect(page.get_by_role('heading',name='System health.',exact=True)).to_be_visible()
        assert page.evaluate('window.__operationsMarker')==1
        for scale in ['100%','200%']:
            page.evaluate('(scale)=>document.documentElement.style.fontSize=scale',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.get_by_role('link',name='Operations',exact=True).click()
        expect(page.get_by_role('heading',name='Operations.',exact=True)).to_be_visible()
        assert page.evaluate('window.__operationsMarker')==1
        page.get_by_label('Find an email',exact=True).fill('bob')
        page.get_by_label('Period',exact=True).select_option('all')
        page.get_by_role('button',name='Filter',exact=True).click()
        card=page.locator(f'[data-account="{bob}"]')
        expect(card.get_by_text('bob@example.test',exact=True)).to_be_visible()
        expect(page.locator('[data-account]')).to_have_count(1)
        assert 'never-show-this-source' not in page.locator('body').inner_text()
        for scale in ['100%','200%']:
            page.evaluate('(scale)=>document.documentElement.style.fontSize=scale',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(output/f'operations-{width}.png'),full_page=True)
        card.get_by_role('button',name='Pause schedule',exact=True).click()
        card=page.locator(f'[data-account="{bob}"]')
        expect(card.get_by_text('Paused by administrator',exact=True)).to_be_visible()
        with Store(db) as store:
            assert scheduling.get(store,bob)['admin_paused']
            assert store.claim()['id']==identity
        expect(card.get_by_text('running',exact=True)).to_be_visible(timeout=10000)
        card.get_by_role('button',name='Cancel run',exact=True).click()
        card=page.locator(f'[data-account="{bob}"]')
        expect(card.get_by_text('cancel requested',exact=True)).to_be_visible()
        with Store(db) as store:
            with store.db:store.db.execute("UPDATE app_runs SET status='cancelled' WHERE id=?",(identity,))
        expect(card.get_by_text('No active run',exact=True)).to_be_visible(timeout=10000)
        submit_native(page, card.get_by_role('button',name='Release schedule pause',exact=True))
        with Store(db) as store:assert scheduling.get(store,bob)['next_run_at']>time.time()+2*86400-15
        card=page.locator(f'[data-account="{bob}"]')
        submit_native(page, card.get_by_role('button',name='Pause schedule',exact=True))
        user_context=browser.new_context(viewport={'width':width,'height':1000})
        user_context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        user=user_context.new_page();user.goto(origin+'/login')
        user.get_by_label('Email address').fill('bob@example.test')
        user.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(user, user.get_by_role('button',name='Sign in',exact=True))
        user.goto(origin+'/connections?section=schedule')
        expect(user.get_by_text('Scheduled runs are paused by an administrator.',exact=False)).to_be_visible()
        user.get_by_label('Run every',exact=True).fill('1')
        submit_native(user, user.get_by_role('button',name='Save schedule',exact=True))
        with Store(db) as store:assert scheduling.get(store,bob)['admin_paused']
        submit_native(page, page.locator(f'[data-account="{bob}"]').get_by_role('button',name='Disable account',exact=True))
        with Store(db) as store:
            assert not store.db.execute('SELECT active FROM users WHERE id=?',(bob,)).fetchone()[0]
            assert scheduling.get(store,bob)['admin_paused']
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        user.goto(origin+'/runs')
        expect(user.get_by_role('button',name='Sign in',exact=True)).to_be_visible()
