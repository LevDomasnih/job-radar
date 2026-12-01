"""Offline notification preferences, background delivery state and email layout."""
from browser_helpers import submit_native, reveal_navigation
import os
import time
from pathlib import Path

import pytest
from job_radar.platform import email_digests,mail
from job_radar.platform.security import Vault
from job_radar.platform.run_execution import execute_run
from job_radar.platform.store import Store
from test_dashboard import platform,PASSWORD
from test_email_digests import enable
from test_browser import dashboard_server
from job_radar.platform import scheduling,unsubscribe


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[375,1440])
def test_channels_and_live_delivery_status_with_formatted_email(browser_factory, browser_artifacts, platform,width):
    from playwright.sync_api import expect
    db,key,alice,bob=platform
    output=browser_artifacts;output.mkdir(exist_ok=True)
    with Store(db) as store:
        enable(store,alice,email=False)
        with store.db:store.db.execute("INSERT INTO mail_state VALUES (1,'ready',?)",(time.time(),))
    with dashboard_server(platform) as origin:
        browser=browser_factory("chromium")
        page=browser.new_page(viewport={'width':width,'height':900})
        page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button',name='Sign in',exact=True))
        page.goto(origin+'/connections?section=notifications')
        for email,telegram in [(True,False),(True,True),(False,True),(False,False),(True,False)]:
            page.get_by_label('Email',exact=True).set_checked(email)
            page.get_by_label('Telegram',exact=True).set_checked(telegram)
            submit_native(page, page.get_by_role('button',name='Save notifications',exact=True))
            expect(page.get_by_role('heading',name='Delivery channels',exact=True)).to_be_visible()
            with Store(db) as store:
                assert (store.settings(alice).email_enabled,store.settings(alice).telegram_enabled)==(email,telegram)
                assert not store.settings(bob).email_enabled
        for scale in ['100%','200%']:
            page.evaluate('(scale)=>document.documentElement.style.fontSize=scale',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(output/f'notifications-{width}.png'),full_page=True)
        page.goto(origin+'/runs')
        submit_native(page, page.get_by_role('button',name='Send available digest',exact=True))
        expect(page).to_have_url(origin+'/runs')
        page.locator('a[href^="/runs/"]:visible').first.click()
        expect(page).to_have_url(__import__('re').compile('/runs/[0-9a-f-]{36}$'))
        with Store(db) as store:
            assert execute_run(store,Vault(key),store.claim())=='complete'
        delivery=page.locator('[data-live=run-summary] .delivery-row .tag')
        expect(delivery).to_have_text('Queued',timeout=10000)
        sent_payloads=[]
        with Store(db) as store:
            config=mail.Config('smtp.example.test',587,'user','synthetic-only','sender@example.test',origin)
            assert email_digests.process_one(store,config,lambda _cfg,row:(sent_payloads.append(row['payload']) or ('sent',None)))
        expect(delivery).to_have_text('Accepted',timeout=10000)
        page.screenshot(path=str(output/f'accepted-{width}.png'),full_page=True)
        with Store(db) as store:
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
            assert store.db.execute('SELECT count(*) FROM app_runs').fetchone()[0]==1
        email_page=browser.new_page(viewport={'width':width,'height':900})
        email_page.route('**/*',lambda route:route.abort())
        assert len(sent_payloads)==1 and sent_payloads[0]['jobs']
        _,_,html=email_digests.content(sent_payloads[0],origin)
        email_page.set_content(html)
        assert email_page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert email_page.get_by_role('heading',name=sent_payloads[0]['jobs'][0]['title'],exact=True).is_visible()
        assert email_page.get_by_role('link',name='Open Overview',exact=False).count()==1
        assert email_page.locator('script,iframe').count()==0
        img_srcs=email_page.locator('img').evaluate_all('els => els.map(e => e.getAttribute("src"))')
        assert img_srcs==[f'{origin}{mail.BRAND_ICON_STATIC_PATH}']
        email_page.screenshot(path=str(output/f'email-{width}.png'),full_page=True)

@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[375,1440])
def test_schedule_and_anonymous_unsubscribe(browser_factory, browser_artifacts, platform,width):
    from playwright.sync_api import expect
    db,key,alice,_=platform
    output=browser_artifacts;output.mkdir(exist_ok=True)
    with Store(db) as store:enable(store,alice)
    with dashboard_server(platform) as origin:
        browser=browser_factory("chromium")
        page=browser.new_page(viewport={'width':width,'height':900})
        page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button',name='Sign in',exact=True))
        reveal_navigation(page, '/schedule').click()
        page.get_by_label('Automatic',exact=True).check()
        page.get_by_label('Run every',exact=True).fill('3')
        submit_native(page,page.get_by_role('button',name='Save schedule',exact=True))
        expect(page.get_by_text('Waiting for your confirmation on Overview to start the first run and activate the schedule.',exact=True)).to_be_visible()
        with Store(db) as store:
            assert scheduling.get(store,alice)['interval_days']==3
            assert scheduling.get(store,alice)['enabled']
        for scale in ['100%','200%']:
            page.evaluate('(scale)=>document.documentElement.style.fontSize=scale',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(output/f'schedule-{width}.png'),full_page=True)
        page.get_by_label('Manual only',exact=True).check()
        submit_native(page,page.get_by_role('button',name='Save schedule',exact=True))
        with Store(db) as store:assert not scheduling.get(store,alice)['enabled']
        anon=browser.new_context(viewport={'width':width,'height':900})
        anon.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        optout=anon.new_page()
        optout.goto(unsubscribe.link(Vault(key),alice,'alice@example.test',origin))
        expect(optout).to_have_url(origin+'/email/unsubscribe')
        expect(optout.get_by_role('button',name='Unsubscribe',exact=True)).to_be_visible()
        with Store(db) as store:assert store.settings(alice).email_enabled
        optout.get_by_role('button',name='Unsubscribe',exact=True).click()
        expect(optout.get_by_role('heading',name='Email stopped.',exact=True)).to_be_visible()
        assert optout.evaluate('document.documentElement.scrollWidth<=innerWidth')
        optout.screenshot(path=str(output/f'unsubscribed-{width}.png'),full_page=True)
        with Store(db) as store:
            assert not store.settings(alice).email_enabled
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        assert not any(cookie['name']=='jr_session' for cookie in anon.cookies())
