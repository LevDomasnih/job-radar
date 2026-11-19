"""Sectioned overview, exact count destinations and native/mobile interactions."""
import os
from pathlib import Path

import pytest

from browser_helpers import reveal_navigation, submit_native
from job_radar.platform import sessions
from job_radar.platform.store import Store
from test_application_tracker import state
from test_browser import dashboard_server
from test_dashboard import platform
from test_overview_sections import overview_pool


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser check')
@pytest.mark.parametrize('width,engine,javascript', [(320, 'chromium', False), (375, 'webkit', True), (1440, 'chromium', True)])
def test_overview_sections_counts_destinations_and_reflow(platform, overview_pool, width, engine, javascript):
    from playwright.sync_api import expect, sync_playwright

    db, _, alice, _ = platform
    with Store(db) as store:
        token = sessions.issue(store, alice)
    captures = Path('/tmp/job-radar-overview-sections')
    captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        context = browser.new_context(viewport={'width': width, 'height': 1000}, java_script_enabled=javascript)
        context.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin + '/overview')
        summary = page.locator('.overview-workspace')
        assert summary.locator('h2').all_text_contents() == ['Inbox', 'Want to Apply', 'Tracking']
        selected = summary.locator('a[href="/?view=match&decision=waiting"]')
        review = summary.locator('a[href="/?view=review&decision=waiting"]')
        expect(selected.locator('strong')).to_have_text('2')
        expect(review.locator('strong')).to_have_text('1')
        assert selected.locator('strong').evaluate('e => getComputedStyle(e).color') == 'rgb(151, 199, 123)'
        assert review.locator('strong').evaluate('e => getComputedStyle(e).color') == 'rgb(231, 156, 112)'
        for scale in ['100%', '200%']:
            page.evaluate('value => document.documentElement.style.fontSize = value', scale)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, scale)
        page.evaluate('document.documentElement.style.fontSize = "100%"')
        page.screenshot(path=str(captures / f'populated-{width}.png'), full_page=True)
        selected.click()
        expect(page.locator('.job-card')).to_have_count(2)
        expect(page.get_by_label('Awaiting my decision')).to_be_checked()
        # A native filter submit keeps the scope even when More remains collapsed.
        page.get_by_role('button', name='Filter', exact=True).click()
        page.wait_for_url(lambda url: 'sort=match' in url)
        expect(page.locator('.job-card')).to_have_count(2)
        card = page.locator('.job-card').filter(has=page.get_by_role('link', name='selected-position', exact=True))
        submit_native(page, card.get_by_role('button', name='Want to apply', exact=True))
        expect(page.locator('.job-card')).to_have_count(1)
        reveal_navigation(page, '/overview').click()
        expect(selected.locator('strong')).to_have_text('1')
        expect(summary.locator('a[href="/matches"] strong')).to_have_text('2')
        summary.locator('a[href="/tracking?view=open&stage=offer"]').click()
        expect(page.get_by_role('heading', name='Offer · 1', exact=True)).to_be_visible()
        assert page.locator('.application-title').all_text_contents() == ['open-offer']
        reveal_navigation(page, '/overview').click()
        summary.locator('a[href="/tracking?view=followups"]').click()
        expect(page.get_by_role('heading', name='Follow-ups due · 2', exact=True)).to_be_visible()
        assert page.locator('.application-title').all_text_contents() == ['applied-position', 'screening-position']
        page.locator('.application-title').first.click()
        expect(page.locator('.back-link')).to_have_attribute('href', '/tracking?view=followups')
        # Removing all remaining decisions mutes zeros; preliminary/stale jobs do not turn into selections.
        with Store(db) as store:
            for name in ['old-match', 'review-position']:
                state(store, alice, overview_pool[name], 'ignore')
        page.goto(origin + '/overview')
        expect(selected.locator('strong')).to_have_text('0')
        expect(review.locator('strong')).to_have_text('0')
        assert selected.locator('strong').evaluate('e => getComputedStyle(e).color') == 'rgb(153, 153, 153)'
        expect(summary.get_by_text('No selections or reviews waiting.', exact=True)).to_be_visible()
        page.screenshot(path=str(captures / f'empty-inbox-{width}.png'), full_page=True)
        assert not errors
        browser.close()
