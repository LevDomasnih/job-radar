"""Authentication actions fit a phone's usable viewport without shrinking controls."""
import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from job_radar.web.app import create_app
from test_dashboard import platform, PASSWORD
from test_email_verification import link_token


@pytest.fixture
def auth_server(platform,monkeypatch):
    sock=socket.socket();sock.bind(('127.0.0.1',0))
    origin='http://127.0.0.1:'+str(sock.getsockname()[1])
    monkeypatch.setenv('GOOGLE_CLIENT_ID','layout.apps.googleusercontent.com')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRET','synthetic-layout-secret')
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN',origin)
    app=create_app(*platform[:2])
    server=uvicorn.Server(uvicorn.Config(app,access_log=False,log_level='error'))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    try:
        for _ in range(200):
            if server.started:break
            time.sleep(.025)
        assert server.started
        yield origin
    finally:
        server.should_exit=True;thread.join(10);sock.close()


def capture(page,name,engine):
    directory=Path('/tmp/job-radar-auth-layout');directory.mkdir(exist_ok=True)
    measured=page.evaluate('''()=>({width:innerWidth,height:innerHeight,visualHeight:visualViewport.height,
        documentHeight:document.documentElement.scrollHeight,documentWidth:document.documentElement.scrollWidth,
        controls:[...document.querySelectorAll('main input:not([type=hidden]),main button,main a.button')].map(e=>({
            name:e.getAttribute('name')||e.innerText,top:e.getBoundingClientRect().top,bottom:e.getBoundingClientRect().bottom,
            height:e.getBoundingClientRect().height,font:getComputedStyle(e).fontSize}))})''')
    filename=f'{os.getenv("AUTH_LAYOUT_CAPTURE","after")}-{engine}-{name}-{measured["width"]}x{measured["height"]}'
    (directory/(filename+'.json')).write_text(json.dumps(measured,indent=2))
    page.screenshot(path=str(directory/(filename+'.png')),full_page=True)
    if name=='signin' and measured['width']==1440:
        page.locator('.auth-workspace').screenshot(path=str(directory/(filename+'-card.png')))
    return measured


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser layout check')
@pytest.mark.parametrize('engine',['chromium','webkit'])
@pytest.mark.parametrize('width,height',[(375,548),(390,664),(393,659),(430,744),(1440,900)])
def test_signin_actions_fit_usable_phone_viewport(auth_server,engine,width,height):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch()
        page=browser.new_page(viewport={'width':width,'height':height},is_mobile=width<600,has_touch=width<600)
        page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(auth_server+'/') else route.abort())
        page.goto(auth_server+'/login');page.wait_for_load_state('networkidle')
        measured=capture(page,'signin',engine)
        assert measured['documentHeight']<=height+1,measured
        assert measured['documentWidth']<=width
        for control in measured['controls']:
            assert control['bottom']<=height and control['top']>=0,control
            assert float(control['font'].removesuffix('px'))>=16
            if control['name']!='remember':assert control['height']>=48
        assert page.locator('label.checkbox').bounding_box()['height']>=44
        remember=page.get_by_label('Keep me signed in',exact=True)
        assert remember.get_attribute('aria-describedby')=='signin-session-scope'
        assert page.locator('#signin-session-scope').inner_text()=='Email & Google'
        assert not remember.is_checked()
        signup=page.get_by_role('link',name='Sign up',exact=True).bounding_box()
        google=page.get_by_role('button',name='Continue with Google',exact=True).bounding_box()
        assert signup['y']>google['y']+google['height'] and signup['height']>=44
        assert page.get_by_role('button',name='Sign in',exact=True).is_visible()
        assert page.get_by_role('link',name='Sign up',exact=True).is_visible()
        assert page.get_by_role('button',name='Continue with Google',exact=True).is_visible()
        browser.close()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser layout check')
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_auth_flow_compactness_and_scroll_fallback(auth_server,platform,engine):
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch()
        page=browser.new_page(viewport={'width':390,'height':664},is_mobile=True,has_touch=True)
        page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(auth_server+'/') else route.abort())
        page.goto(auth_server+'/register')
        for name in ['signup','check-email','password','waiting']:
            page.wait_for_load_state('networkidle')
            measured=capture(page,name,engine)
            assert measured['documentHeight']<=665 and measured['documentWidth']<=390,(name,measured)
            if name=='signup':
                page.get_by_label('Email address').fill('layout@example.test')
                page.get_by_role('button',name='Send verification link',exact=True).click()
                expect(page.get_by_role('heading',name='Check your email.',exact=True)).to_be_visible()
            elif name=='check-email':
                token=link_token(*platform[:2],'layout@example.test')
                page.goto(auth_server+'/verify-email?token='+token)
            elif name=='password':
                page.get_by_label('Password',exact=True).fill(PASSWORD)
                page.get_by_label('Confirm password',exact=True).fill(PASSWORD)
                page.get_by_role('button',name='Verify email & set password',exact=True).click()
                expect(page.get_by_role('heading',name='Waiting for approval',exact=True)).to_be_visible()
        page.goto(auth_server+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill('incorrect-password')
        page.get_by_role('button',name='Sign in',exact=True).click()
        expect(page.get_by_role('alert')).to_be_visible()
        for width,height,size in [(320,480,'100%'),(844,390,'100%'),(390,360,'100%'),(390,664,'200%')]:
            page.set_viewport_size({'width':width,'height':height})
            page.evaluate('(size)=>document.documentElement.style.fontSize=size',size)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            for control in [page.get_by_label('Email address'),page.get_by_label('Password',exact=True),page.get_by_role('button',name='Continue with Google',exact=True)]:
                control.scroll_into_view_if_needed()
                box=control.bounding_box()
                assert box['y']>=0 and box['y']+box['height']<=height+1,box
            assert page.evaluate('getComputedStyle(document.body).overflowY')!='hidden'
        browser.close()
