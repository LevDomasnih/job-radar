"""Cache privacy and paint-time checks for navigation font flashes."""
from browser_helpers import reveal_navigation
import asyncio
import hashlib
from html.parser import HTMLParser
import os
from pathlib import PurePosixPath

from fastapi.responses import Response
from fastapi.testclient import TestClient
import pytest

from job_radar.platform import sessions
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_browser import dashboard_server
from test_dashboard import platform, sign_in


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == 'link':
            self.links.append(dict(attrs))


def test_only_versioned_public_fonts_are_cacheable(platform):
    db, key, *_ = platform
    with TestClient(create_app(db, key)) as client:
        login = client.get('/login')
        preloads = [link for link in Links(login.text).links if link.get('as') == 'font']
        assert len(preloads) == 2
        css = client.get('/static/theme.css')
        assert css.headers['cache-control'] == 'no-store'
        sign_in(client)
        for link in preloads:
            assert link['rel'] == 'preload' and link['type'] == 'font/woff2'
            assert 'crossorigin' in link
            path = link['href']
            assert PurePosixPath(path).name in css.text
            response = client.get(path)
            assert response.status_code == 200
            assert response.headers['content-type'] == 'font/woff2'
            assert response.headers['cache-control'] == 'public, max-age=31536000, immutable'
            assert 'set-cookie' not in response.headers
            assert hashlib.sha256(response.content).hexdigest()[:12] in path
            for method, headers, status in [
                ('HEAD', {}, 200),
                ('GET', {'If-None-Match': response.headers['etag']}, 304),
                ('GET', {'Range': 'bytes=0-7'}, 206),
            ]:
                cached = client.request(method, path, headers=headers)
                assert cached.status_code == status
                assert cached.headers['cache-control'] == response.headers['cache-control']
                assert 'set-cookie' not in cached.headers
            refused = client.post(path)
            assert refused.status_code == 405
            assert refused.headers['cache-control'] == 'no-store'
        # Neither private responses nor arbitrary files/errors inherit font caching.
        for path in ['/', '/account', '/export', '/static/app.js', '/static/fonts/OFL.txt',
                     '/static/fonts/missing.000000000000.woff2', '/missing']:
            assert client.get(path).headers['cache-control'] == 'no-store', path
        client.cookies.clear()
        assert client.get('/account', follow_redirects=False).headers['cache-control'] == 'no-store'
        assert client.get('/login').headers['cache-control'] == 'no-store'


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Opt-in paint-time browser check')
@pytest.mark.parametrize('mode', ['normal', 'slow', 'unavailable'])
def test_fonts_do_not_change_after_text_is_visible_or_refetch_on_navigation(platform, mode):
    from playwright.sync_api import sync_playwright

    db, key, alice, *_ = platform
    with Store(db) as store:
        token = sessions.issue(store, alice)
    app = create_app(db, key)
    hits = []

    @app.middleware('http')
    async def font_connection(request, call_next):
        if request.url.path.endswith('.woff2'):
            hits.append(request.url.path)
            if mode == 'slow':
                await asyncio.sleep(.6)
            if mode == 'unavailable':
                return Response(status_code=503)
        return await call_next(request)

    with dashboard_server(platform, app=app) as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        context.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
        page = context.new_page()
        cdp = context.new_cdp_session(page)
        cdp.send('DOM.enable')
        cdp.send('CSS.enable')

        def rendered_fonts():
            root = cdp.send('DOM.getDocument')['root']['nodeId']
            fonts = []
            for selector in ['.primary-navigation a[href="/"] > span', '.brand > span']:
                node = cdp.send('DOM.querySelector', {'nodeId': root, 'selector': selector})['nodeId']
                fonts.extend(cdp.send('CSS.getPlatformFontsForNode', {'nodeId': node})['fonts'])
            assert fonts and all(font['glyphCount'] > 0 for font in fonts)
            return [(font['postScriptName'], font['isCustomFont']) for font in fonts]

        for path in ['/', '/criteria', '/preferences', '/connections', '/account', '/runs']:
            count = len(hits)
            if path == '/':
                page.goto(origin, wait_until='domcontentloaded')
            else:
                reveal_navigation(page, path).click(no_wait_after=True)
                page.wait_for_url(origin + path, wait_until='domcontentloaded')
            # Inspect actual rendered glyphs before delayed fonts finish. Waiting for
            # document.fonts.ready here would hide the original bug.
            page.wait_for_timeout(160)
            early = rendered_fonts()
            assert page.locator('.primary-navigation a[href="/"] > span').is_visible()
            page.wait_for_timeout(700)
            assert rendered_fonts() == early, (mode, path, early, rendered_fonts())
            if mode != 'unavailable' and path != '/':
                assert len(hits) == count, (mode, path, hits)
            if mode == 'normal':
                assert all(custom for _, custom in early), (mode, path, early)
            if mode in {'unavailable', 'slow'}:
                assert all(not custom for _, custom in early), (mode, path, early)
        if mode != 'unavailable':
            # Enhanced links keep the first document's font choice stable. A new
            # document can use the now-cached custom fonts without requesting them.
            count = len(hits)
            page.goto(origin + '/criteria', wait_until='domcontentloaded')
            page.wait_for_timeout(160)
            assert all(custom for _, custom in rendered_fonts())
            assert len(hits) == count
        browser.close()
