from browser_helpers import open_navigation_group, reveal_navigation
import json
import os
import socket
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs,urlsplit

import httpx
import jwt
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa

from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import PASSWORD,platform
from test_email_verification import link_token


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[390,1440])
def test_public_signup_admin_approval_and_google_on_mobile_and_desktop(platform,monkeypatch,width):
    from playwright.sync_api import expect, sync_playwright
    sock=socket.socket();sock.bind(('127.0.0.1',0))
    origin='http://127.0.0.1:'+str(sock.getsockname()[1])
    monkeypatch.setenv('GOOGLE_CLIENT_ID','browser-test.apps.googleusercontent.com')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRET','fake-browser-secret')
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN',origin)
    app=create_app(*platform[:2])
    private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    jwk=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))|{'kid':'browser-key','use':'sig','alg':'RS256'}
    flow={}
    with Store(platform[0]) as store,store.db:
        store.db.execute('UPDATE users SET email=?,email_verified_at=? WHERE id=?',('password-user@gmail.com','original-proof',platform[3]))
    def provider(request):
        if request.url.path=='/token':
            stamp=int(time.time())
            token=jwt.encode({'iss':'https://accounts.google.com','aud':'browser-test.apps.googleusercontent.com','sub':flow.get('sub','browser-user'),'email':flow.get('email','new-user@gmail.com'),'email_verified':True,'iat':stamp,'exp':stamp+3600,'nonce':flow['nonce']},private,algorithm='RS256',headers={'kid':'browser-key'})
            return httpx.Response(200,json={'id_token':token})
        assert request.url.host=='www.googleapis.com'
        return httpx.Response(200,json={'keys':[jwk]})
    app.state.google.transport=httpx.MockTransport(provider)
    @app.middleware('http')
    async def offline_google_redirect(request,call_next):
        response=await call_next(request)
        if request.url.path=='/auth/google/start' and response.status_code==303:
            parameters=parse_qs(urlsplit(response.headers['location']).query)
            flow['nonce']=parameters['nonce'][0]
            response.headers['location']=origin+'/auth/google/callback?state='+parameters['state'][0]+'&code=fake-browser-code'
        return response
    server=uvicorn.Server(uvicorn.Config(app,access_log=False,log_level='error'))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    try:
        for _ in range(200):
            if server.started:break
            time.sleep(.025)
        assert server.started
        with sync_playwright() as playwright:
            browser=(playwright.webkit if width==390 else playwright.chromium).launch()
            page=browser.new_page(viewport={'width':width,'height':900})
            page.set_default_timeout(7000)
            output=Path('/tmp/job-radar-registration-browser');output.mkdir(exist_ok=True)
            def layout(name):
                for size in ['100%','200%']:
                    page.evaluate('(size)=>document.documentElement.style.fontSize=size',size)
                    if not page.evaluate('document.documentElement.scrollWidth<=innerWidth'):
                        (output/f'overflow-{name}-{width}.json').write_text(json.dumps(page.locator('body *').evaluate_all("els=>els.map(e=>({tag:e.tagName,cls:e.className,w:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right,text:e.innerText?.slice(0,80)})).filter(e=>e.right>innerWidth)")))
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),name+' '+size
                page.evaluate("document.documentElement.style.fontSize=''")
                page.screenshot(path=str(output/f'{name}-{width}.png'),full_page=True)
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            console=[];page.on('console',lambda message:console.append(message.text) if message.type=='error' else None)
            def offline_route(route):
                if route.request.url=='http://mail.example.test/':
                    route.fulfill(status=200,content_type='text/html',body='<a href="'+origin+'/verify-email?token='+flow['verification_token']+'">Verify email</a>')
                elif route.request.url.startswith(origin+'/'):
                    route.continue_()
                else:
                    route.abort()
            # Mock the provider redirect at the server boundary; both browsers
            # exercise real local redirects/cookies and make no external requests.
            page.route('**/*',offline_route)
            page.goto(origin+'/login')
            buttons=[page.get_by_role('button',name='Sign in',exact=True),page.get_by_role('button',name='Continue with Google',exact=True),page.get_by_role('link',name='Sign up',exact=True)]
            assert [item.bounding_box()['y'] for item in buttons]==sorted(item.bounding_box()['y'] for item in buttons)
            page.get_by_role('link',name='Sign up',exact=True).click()
            expect(page.get_by_role('button',name='Send verification link',exact=True)).to_be_visible()
            page.get_by_label('Email address').fill('pending@example.test')
            page.get_by_role('button',name='Send verification link',exact=True).click()
            expect(page.get_by_role('heading',name='Check your email.',exact=True)).to_be_visible()
            layout('check-email')
            token=link_token(*platform[:2],'pending@example.test')
            flow['verification_token']=token
            page.goto('http://mail.example.test/')
            page.get_by_role('link',name='Verify email',exact=True).click()
            assert page.url==origin+'/register/complete'
            expect(page.get_by_role('heading',name='Choose your password.',exact=True)).to_be_visible()
            layout('password')
            page.get_by_label('Password',exact=True).fill(PASSWORD)
            page.get_by_label('Confirm password',exact=True).fill(PASSWORD)
            page.get_by_role('button',name='Verify email & set password',exact=True).click()
            expect(page.get_by_role('heading',name='Waiting for approval',exact=True)).to_be_visible()
            page.get_by_role('link',name='Back to sign in',exact=False).click()
            page.get_by_label('Email address').fill('alice@example.test')
            page.get_by_label('Password',exact=True).fill(PASSWORD)
            page.get_by_role('button',name='Sign in',exact=True).click()
            page.wait_for_load_state('networkidle')
            reveal_navigation(page, '/admin').click()
            expect(page.get_by_text('pending@example.test',exact=True)).to_be_visible()
            page.once('dialog',lambda dialog:dialog.accept())
            page.get_by_role('button',name='Approve & email',exact=True).click()
            page.get_by_role('link',name='Active accounts',exact=False).click()
            expect(page.get_by_text('pending@example.test',exact=True)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            layout('admin')
            assert page.get_by_text('Approval email: queued',exact=True).is_visible()
            assert page.get_by_role('link',name='Invitations',exact=True).count()==0
            open_navigation_group(page, 'settings')
            page.get_by_role('button',name='Sign out',exact=True).click()
            page.get_by_role('button',name='Continue with Google',exact=True).click()
            expect(page.get_by_role('heading',name='Waiting for approval',exact=True)).to_be_visible()
            page.get_by_role('link',name='Back to sign in',exact=False).click()
            page.get_by_label('Email address').fill('alice@example.test')
            page.get_by_label('Password',exact=True).fill(PASSWORD)
            page.get_by_role('button',name='Sign in',exact=True).click()
            expect(page.locator('#main-navigation')).to_be_visible()
            page.goto(origin+'/admin')
            assert page.get_by_text('new-user@gmail.com',exact=True).is_visible()
            page.once('dialog',lambda dialog:dialog.accept())
            page.get_by_role('button',name='Approve & email',exact=True).click()
            open_navigation_group(page, 'settings')
            page.get_by_role('button',name='Sign out',exact=True).click()
            page.get_by_label('Keep me signed in',exact=True).check()
            page.get_by_role('button',name='Continue with Google',exact=True).click()
            try:
                page.wait_for_url('**/setup',timeout=7000)
            except Exception:
                (output/f'flow-error-{width}.json').write_text(json.dumps({'url':page.url,'console':console,'text':page.locator('body').inner_text()}))
                raise
            assert page.get_by_role('heading',name='Set up your profile.',exact=True).is_visible()
            cookie=next(cookie for cookie in page.context.cookies() if cookie['name']=='jr_session')
            assert cookie['expires']>time.time()+29*86400
            page.goto(origin+'/account')
            assert page.get_by_role('heading',name='Add a password',exact=True).is_visible()
            assert page.get_by_text('Your Google account is connected to this workspace.',exact=True).is_visible()
            assert page.get_by_role('link',name='Administration',exact=True).count()==0
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth') and not errors
            page.screenshot(path=str(output/f'google-account-{width}.png'),full_page=True)
            open_navigation_group(page, 'settings')
            page.get_by_role('button',name='Sign out',exact=True).click()
            flow.update(email='password-user@gmail.com',sub='existing-password-user')
            page.get_by_role('button',name='Continue with Google',exact=True).click()
            page.wait_for_url(origin+'/',timeout=7000)
            page.goto(origin+'/account')
            expect(page.get_by_role('heading',name='Change password',exact=True)).to_be_visible()
            expect(page.get_by_text('Your Google account is connected to this workspace.',exact=True)).to_be_visible()
            expect(page.locator('.page-heading').get_by_text('password-user@gmail.com',exact=True)).to_be_visible()
            assert page.get_by_role('link',name='Administration',exact=True).count()==0
            with Store(platform[0]) as store:
                assert store.db.execute('SELECT user_id FROM google_identities WHERE subject=?',('existing-password-user',)).fetchone()[0]==platform[3]
                assert store.db.execute('SELECT password_enabled FROM users WHERE id=?',(platform[3],)).fetchone()[0]==1
            layout('existing-password-google-account')
            assert not errors
            browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=10);sock.close()
