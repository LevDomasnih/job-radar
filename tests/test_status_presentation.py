"""Presentation preserves the distinction between choices, evidence and outcomes."""
from pathlib import Path
import os
import re

from fastapi.testclient import TestClient
from jinja2 import Environment, FileSystemLoader
import pytest

from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_application_tracker import change, state
from test_dashboard import platform, sign_in
from test_opportunity_workspaces import evaluated_pool


@pytest.fixture
def components():
    templates = Path(__file__).parents[1] / 'src/job_radar/web/templates'
    return Environment(loader=FileSystemLoader(templates), autoescape=True).get_template('_components.html').module


def test_waiting_and_disabled_choices_are_distinct_from_failures_and_review(components):
    for value in ('queued', 'running', 'sending', 'reserved', 'cancel_requested'):
        assert components.status_class(value) == 'tone-neutral'
    assert components.status_class('pending', 'account') == 'tone-review'
    assert components.status_class('pending') == 'tone-neutral'
    assert components.status_class('disabled', 'account') == 'tone-neutral'
    assert components.status_class('failed') == 'tone-negative'
    assert components.status_class('uncertain') == 'tone-review'
    assert components.status_class('unrecognized') == 'tone-neutral'


def test_stages_and_neutral_closures_do_not_inherit_positive_or_negative_outcomes(components):
    assert components.status_class('offer', 'application') == 'tone-neutral'
    assert components.status_class('interviewing', 'application') == 'tone-neutral'
    assert components.status_class('offer_accepted', 'application') == 'tone-positive'
    assert components.status_class('rejected', 'application') == 'tone-negative'
    assert components.status_class('ghosted', 'application') == 'tone-review'
    assert components.status_class('withdrawn', 'application') == 'tone-notice'
    assert components.status_class('offer_declined', 'application') == 'tone-notice'
    assert components.outcome_class('withdrawn') != components.outcome_class('offer_declined')


def test_unknown_zero_and_review_have_distinct_presentation(components):
    assert components.score_class(0) == 'score tone-negative'
    assert components.score_class(None) == 'score tone-neutral'
    assert components.score_class(True) == 'score tone-neutral'
    assert components.score_class(9) == 'score tone-positive'
    assert components.score_class(9, subdued=True) == 'score tone-neutral'
    assert components.finding_class('unknown', 'requirement') == 'signal-text tone-review'
    assert components.finding_class(None, 'requirement') == 'signal-text tone-review'
    assert components.finding_class('not_applicable', 'requirement') == 'signal-text tone-neutral'
    assert components.finding_class('met', 'label') == 'signal-text tone-neutral'


def test_high_score_never_overrides_review_or_stale_state(platform, evaluated_pool):
    db, key, alice, _ = platform
    with Store(db) as store:
        state(store, alice, evaluated_pool['mismatch-role'], 'new')
    with TestClient(create_app(db, key)) as client:
        sign_in(client)
        response = client.get('/?view=all')
        cards = re.findall(r'<article class="job-card">(.*?)</article>', response.text, re.S)
        review = next(card for card in cards if '>review-role</a>' in card)
        mismatch = next(card for card in cards if '>mismatch-role</a>' in card)
        stale = next(card for card in cards if '>stale-role</a>' in card)
        match = next(card for card in cards if '>approved-role</a>' in card)
        assert 'class="tag tone-review">Needs human review' in review
        assert 'class="tag tone-negative">AI mismatch' in mismatch
        assert 'match-number score tone-neutral">8.0' in review
        assert 'match-number score tone-neutral">8.0' in mismatch
        assert 'match-number score tone-neutral">' in stale
        assert 'match-number score tone-positive">8.0' in match
        detail = client.get(f'/jobs/{evaluated_pool["review-role"]}').text
        assert '<strong class="score tone-neutral">8.0</strong>' in detail
        mismatch_detail = client.get(f'/jobs/{evaluated_pool["mismatch-role"]}').text
        assert '<strong class="score tone-neutral">8.0</strong>' in mismatch_detail
        assert client.get('/export').status_code == 200
    with Store(db) as store:
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


def test_manual_outcome_has_one_tone_across_tracking_position_and_insights(platform):
    db, key, alice, _ = platform
    with Store(db) as store:
        state(store, alice)
        change(store, alice, 'close', stage='interviewing', outcome='ghosted')
    with TestClient(create_app(db, key)) as client:
        sign_in(client)
        badge = '<span class="tag tone-review">Ghosted</span>'
        assert badge in client.get('/tracking?view=ghosted').text
        assert client.get('/jobs/1').text.count(badge) == 1
        assert client.get('/tracking/1').text.count(badge) == 1
        assert 'outcome-swatch tone-review' in client.get('/tracking?view=insights').text
        assert 'class="tone-review" style="width:' in client.get('/tracking?view=insights').text


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Offline palette and accessibility check')
@pytest.mark.parametrize('engine', ['chromium', 'webkit'])
def test_rendered_accents_reflow_contrast_and_monochrome_switches(browser_factory, browser_artifacts, platform, evaluated_pool, engine):
    from playwright.sync_api import expect
    from test_browser import dashboard_server
    from test_workspace_navigation import browser_page

    db, _, alice, _ = platform
    with Store(db) as store:
        for name, outcome in [('approved-role', 'offer_accepted'), ('review-role', 'ghosted'),
                              ('stale-role', 'withdrawn'), ('mismatch-role', 'rejected')]:
            job = evaluated_pool[name]
            state(store, alice, job)
            change(store, alice, 'close', job, stage='offer' if outcome == 'offer_accepted' else 'applied', outcome=outcome)

    with dashboard_server(platform) as origin:
        browser, context, page = browser_page(browser_factory, origin, platform, engine=engine)
        output = browser_artifacts
        output.mkdir(exist_ok=True)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin + '/tracking?view=closed')
        for tone in ('positive', 'notice', 'review', 'negative'):
            tag = page.locator('.application-tags .tag.tone-' + tone).first
            expect(tag).to_be_visible()
            contrast = tag.evaluate('''element => {
              const context = document.createElement('canvas').getContext('2d');
              function rgb(value) {
                context.clearRect(0, 0, 1, 1); context.fillStyle = value; context.fillRect(0, 0, 1, 1);
                return [...context.getImageData(0, 0, 1, 1).data].slice(0, 3);
              }
              function luminance(value) {
                return rgb(value).map(x => x / 255).map(x => x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4)
                  .reduce((sum, x, i) => sum + x * [.2126, .7152, .0722][i], 0);
              }
              const style = getComputedStyle(element);
              const a = luminance(style.color), b = luminance(style.backgroundColor);
              return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
            }''')
            assert contrast >= 4.5, (tone, contrast)

        for width in (320, 1440):
            page.set_viewport_size({'width': width, 'height': 1000})
            for path in ('/?view=all', '/tracking?view=closed', '/tracking?view=insights',
                         f'/jobs/{evaluated_pool["review-role"]}', '/runs', '/criteria', '/connections'):
                page.goto(origin + path)
                for scale in ('100%', '200%'):
                    page.evaluate('scale => document.documentElement.style.fontSize = scale', scale)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (engine, width, path, scale)
                if path in ('/?view=all', '/tracking?view=closed', '/runs', '/criteria'):
                    page.evaluate('document.documentElement.style.fontSize = "100%"')
                    page.screenshot(path=str(output / f'{engine}-{width}-{path.split("?")[0].strip("/") or "inbox"}.png'), full_page=True)

        page.goto(origin + '/criteria')
        toggle = page.get_by_role('switch', name='Use Technical fit', exact=True)
        thumb = toggle.locator('.switch-thumb')
        assert thumb.evaluate('e => getComputedStyle(e).backgroundColor === getComputedStyle(document.querySelector("h1")).color')
        toggle.focus()
        toggle.press('Space')
        expect(toggle).not_to_be_checked()
        expect(toggle).to_be_focused()
        page.emulate_media(forced_colors='active')
        expect(toggle).not_to_be_checked()
        assert toggle.locator('.switch-track').evaluate('e => getComputedStyle(e).borderTopStyle') != 'none'
        page.goto(origin + '/tracking?view=closed')
        for label in ('Offer accepted', 'Rejected', 'Withdrawn', 'Ghosted'):
            expect(page.locator('.application-tags .tag').filter(has_text=re.compile('^' + label + '$'))).to_be_visible()
        assert not errors, errors
        context.close()
