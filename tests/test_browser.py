"""Opt-in browser check: RUN_BROWSER=1 uv run pytest -q -m browser."""
from browser_helpers import open_navigation_group, reveal_navigation
import os
from contextlib import contextmanager
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from job_radar.web.app import create_app
from test_dashboard import platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Opt-in local browser check')
@pytest.mark.parametrize('width', [375, 1440])
def test_product_context_is_visible_bounded_and_private_overlays_stay_private(platform, width):
    from playwright.sync_api import sync_playwright
    from job_radar.platform.companies import Product, save_product
    from job_radar.platform.store import Store
    qualifier = 'Available only to EU customers during the beta period.'
    with Store(platform[0]) as store:
        company = store.db.execute('SELECT id FROM companies').fetchone()[0]
        save_product(store, company, None, Product(name='Acme Cloud',description='Acme Cloud provides observability.',
            source_url='https://acme.example.com/product',source_context='X' * 400 + '\n\n' + qualifier))
        save_product(store, company, None, Product(name='Legacy product',description='An older public product extract.',source_url='https://acme.example.com/legacy'))
        save_product(store, company, platform[2], Product(name='Private product',description='A private roadmap product only.',
            source_url='https://acme.example.com/private',source_context='Private roadmap context'))
    with dashboard_server(platform) as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width':width,'height':900})
        page.goto(origin)
        page.get_by_label('Email address').fill('bob@example.test')
        page.get_by_label('Password',exact=True).fill('a-long-test-password-only')
        page.get_by_role('button',name='Sign in').click()
        page.goto(origin + '/companies/' + str(company))
        page.get_by_text('Source context',exact=True).click()
        assert page.get_by_text(qualifier,exact=False).is_visible()
        assert 'Private roadmap context' not in page.content() and 'Private product' not in page.content()
        assert 'Archived automatic products are excluded from new evaluations.' in page.content()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        Path('/tmp/job-radar-browser-check').mkdir(exist_ok=True)
        page.screenshot(path=f'/tmp/job-radar-browser-check/product-context-{width}.png',full_page=True)
        browser.close()


@contextmanager
def dashboard_server(platform, app=None):
    db, key, *_ = platform
    app = app if app is not None else create_app(db, key)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(.025)
        assert server.started
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv("RUN_BROWSER") != "1", reason="Explicit browser smoke test")
def test_dashboard_browser_flow(platform):
    from playwright.sync_api import expect, sync_playwright

    directory = Path("/tmp/job-radar-browser-check")
    directory.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(origin)
            page.get_by_label("Email address").fill("alice@example.test")
            page.get_by_label("Password", exact=True).fill("a-long-test-password-only")
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_load_state("networkidle")
            page.screenshot(path=str(directory / "after-login.png"), full_page=True)
            assert "Inbox" in page.locator("h1").inner_text(), page.locator(".error-panel").inner_text() if page.locator(".error-panel").count() else page.locator("h1").inner_text()
            page.get_by_role("heading", name="Inbox").wait_for()
            page.screenshot(path=str(directory / "inbox-desktop.png"), full_page=True)
            reveal_navigation(page, "/preferences").click()
            page.get_by_label("Roles & work you want", exact=True).fill("Build backend and platform services")
            page.get_by_label("Product interests", exact=True).fill("Developer tools, infrastructure and databases")
            page.get_by_label("Weight for Technical fit").fill("3")
            page.get_by_role("button", name="Save preferences").click()
            page.wait_for_load_state("networkidle")
            expect(page.get_by_text("Changes saved.", exact=True)).to_be_visible()
            assert not page.locator(".error-panel").count(), page.locator(".error-panel").inner_text()
            assert page.get_by_label("Product interests", exact=True).input_value() == "Developer tools, infrastructure and databases"
            reveal_navigation(page, "/connections").click()
            expect(page).to_have_url(origin + "/connections")
            expect(page.get_by_role("heading", name="OpenRouter", exact=True)).to_be_visible()
            page.locator("section").filter(has=page.get_by_role("heading", name="OpenRouter", exact=True)).get_by_label("API key", exact=True).fill("browser-openrouter-fake-key")
            page.locator("section").filter(has=page.get_by_role("heading", name="OpenRouter", exact=True)).get_by_role("button", name="Save securely").click()
            page.goto(origin + '/connections?section=ai')
            page.get_by_label("Text model", exact=True).select_option("deepseek/deepseek-v4-flash-0731")
            page.locator('select[name="screening"]').select_option("llm")
            page.get_by_role('button', name='Save AI & spending', exact=True).click()
            glm_option = page.locator('select[name="openrouter_model"] option[value="z-ai/glm-5.3-flash"]')
            expect(glm_option).to_have_attribute("disabled", "")
            assert page.get_by_label("Text model", exact=True).input_value() == "deepseek/deepseek-v4-flash-0731"
            page.goto(origin + '/connections?section=queue')
            page.get_by_label("Fresh posting window, days", exact=True).fill("7")
            page.get_by_label("Automatic age limit, days", exact=True).fill("90")
            page.get_by_label("Older / want-to-apply jobs share, %", exact=True).fill("30")
            page.get_by_role('button', name='Save queue priorities', exact=True).click()
            assert page.get_by_label("Automatic age limit, days", exact=True).input_value() == "90"
            page.goto(origin + '/connections?section=telegram')
            page.get_by_label("Enable /run, /links, /history and /help", exact=True).check()
            page.get_by_text('Advanced: group destination or manual IDs', exact=True).click()
            page.get_by_label("Private controller ID (optional)", exact=True).fill("123456")
            page.get_by_role('button', name='Save Telegram preferences', exact=True).click()
            assert page.get_by_label("Enable /run, /links, /history and /help", exact=True).is_checked()
            page.get_by_text('Advanced: group destination or manual IDs', exact=True).click()
            assert page.get_by_label("Private controller ID (optional)", exact=True).input_value() == "123456"
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.set_viewport_size({"width": 1440, "height": 1000})
            assert "browser-openrouter-fake-key" not in page.content()
            reveal_navigation(page, "/").click()
            page.get_by_role("link", name="Senior Backend Engineer", exact=True).click()
            page.get_by_label("Private notes").fill("Ask about team ownership")
            page.get_by_label("Status", exact=True).select_option("want_to_apply")
            page.get_by_role("button", name="Save your notes").click()
            assert page.get_by_label("Private notes").input_value() == "Ask about team ownership"
            page.screenshot(path=str(directory / "job-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            reveal_navigation(page, "/").click()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.screenshot(path=str(directory / "inbox-mobile.png"), full_page=True)
            assert not errors, errors
            browser.close()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Opt-in local browser check')
@pytest.mark.parametrize('width', [375, 1440])
def test_company_annotations_are_optional_and_do_not_rank_jobs(platform, width):
    from playwright.sync_api import sync_playwright
    with dashboard_server(platform) as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': width, 'height': 1000})
        page.goto(origin)
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill('a-long-test-password-only')
        page.get_by_role('button', name='Sign in').click()
        page.goto(origin + '/companies/1')
        page.get_by_label('Company labels', exact=True).fill('favourite, ' + 'x' * 60)
        page.get_by_label('Company notes', exact=True).fill('Personal company opinion without a source URL.')
        page.get_by_text('Optional personal company ratings',exact=True).click()
        page.get_by_label('Engineering quality · 0–10', exact=True).fill('0')
        page.get_by_label('Career value · 0–10', exact=True).fill('8.5')
        page.get_by_role('button', name='Save company marks', exact=False).click()
        page.wait_for_load_state('networkidle')
        assert page.get_by_label('Engineering quality · 0–10', exact=True).input_value() == '0.0'
        assert page.locator('#marks input[type=url]').count() == 0
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=f'/tmp/job-radar-browser-check/company-marks-{width}.png', full_page=True)
        page.goto(origin + '/jobs/1')
        assert page.get_by_text('Personal company opinion without a source URL.', exact=True).is_visible()
        page.get_by_text('Correct an assessment', exact=True).click()
        assert page.locator('[name=override_company_engineering]').count()==0
        page.locator('[name=override_technical_fit]').fill('10')
        page.get_by_role('button', name='Save your notes', exact=False).click()
        page.wait_for_load_state('networkidle')
        exported = page.request.get(origin + '/export').json()[0]
        assert exported['effective_overrides']['technical_fit'] == 10
        assert 'company_engineering' not in exported['effective_overrides']
        assert exported['company_marks']['ratings']['company_engineering'] == 0
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        open_navigation_group(page, 'settings')
        page.get_by_role('button', name='Sign out', exact=True).click()
        page.get_by_label('Email address').fill('bob@example.test')
        page.get_by_label('Password', exact=True).fill('a-long-test-password-only')
        page.get_by_role('button', name='Sign in').click()
        page.goto(origin + '/companies/1')
        assert page.get_by_label('Company labels', exact=True).input_value() == ''
        assert page.get_by_label('Company notes', exact=True).input_value() == ''
        page.goto(origin + '/jobs/1')
        assert 'Personal company opinion without a source URL.' not in page.content()
        assert page.request.get(origin + '/export').json()[0]['effective_overrides'] == {}
        browser.close()

@pytest.mark.browser
@pytest.mark.skipif(os.getenv("RUN_BROWSER") != "1", reason="Explicit browser smoke test")
@pytest.mark.parametrize("width", [375, 768, 1440])
def test_dashboard_responsive_surfaces(platform, payload, width):
    """Exercise real pages with mixed evidence states, local assets and mobile access."""
    from copy import deepcopy
    from playwright.sync_api import expect, sync_playwright
    from job_radar.ingestion.normalize import normalize
    from job_radar.models import WireJob
    from job_radar.platform.evaluation import evaluation_key
    from job_radar.platform.models import Assessment, Finding
    from job_radar.platform.service import record_result, save_evaluation
    from job_radar.platform.store import Store

    db, _, alice, _ = platform
    with Store(db) as store:
        for index, (company, title) in enumerate([
            ("Northstar", "Staff Platform Engineer"),
            ("Atlas", "Senior Distributed Systems Engineer"),
            ("Orbit", "Senior Product Engineer"),
            ("Fieldwork", "Tech Lead, Data Infrastructure"),
            ("Example Company With A Deliberately Long Name", "Senior Software Engineer, Reliability and Distributed Database Infrastructure"),
        ], start=1):
            raw = deepcopy(payload)
            raw.update(public_slug=f"browser-fixture-{index}", title=title, company=company)
            store.upsert(normalize(WireJob.model_validate(raw), raw), "S01")
        store.db.commit()
        settings = store.settings(alice)
        for index, raw in enumerate(store.db.execute("SELECT * FROM jobs ORDER BY id").fetchall()):
            if index == 0:
                continue  # Keep an unevaluated job alongside numeric ratings.
            job = dict(raw)
            rating = [9.1, 6.3, 3.8, None, 8.4][index - 1]
            findings = [Finding(criterion_id=c.id, value=("met" if c.kind == "requirement" else rating if c.kind == "rating" else c.options[0]), confidence=.9, reason="Synthetic browser fixture.") for c in settings.criteria]
            assessment = Assessment(provider="browser fixture", model="synthetic", findings=findings,
                                    summary="Own backend services and platform reliability. Review scope, growth opportunities and the supporting evidence.")
            save_evaluation(store, alice, job, evaluation_key(job, settings, []), assessment, settings)
        run_id = store.enqueue(alice, "evaluate")
        for raw in store.db.execute("SELECT * FROM jobs").fetchall():
            job = dict(raw)
            result = Assessment(findings=[Finding(criterion_id=c.id, value="met" if c.kind == "requirement" else 8 if c.kind == "rating" else c.options[0]) for c in settings.criteria],
                                summary="Own backend services and distributed systems.\n\nThis complete summary remains readable in the run snapshot, alongside ratings and source evidence.")
            record_result(store, alice, run_id, job, result, settings)
        with store.db:
            store.db.execute("UPDATE app_runs SET status='complete' WHERE id=?", (run_id,))
            ledger = store.db.execute("INSERT INTO usage_ledger (user_id,run_id,provider,reserved_usd,charged_usd,status,created_at) VALUES (?,?,'company:openrouter:synthetic',.04,.009,'complete','2026-11-10')", (alice,run_id)).lastrowid
        store.provider_diagnostic(alice,run_id,ledger,{'scope':'official','code':'answer_json','http_status':200,
            'response_id':'gen-12345-'+'A'*100,'finish':'stop','content_chars':47,'citation_count':3,'citation_content_count':0,
            'search_count':1})

    directory = Path("/tmp/job-radar-browser-check")
    directory.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 1000})
        errors, external = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: external.append(request.url) if not request.url.startswith(origin) else None)
        page.goto(origin)
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.fonts.check('13px \"JetBrains Mono\"')")
        page.screenshot(path=str(directory / f"login-{width}.png"), full_page=True)
        page.get_by_label("Email address").fill("alice@example.test")
        page.get_by_label("Password", exact=True).fill("a-long-test-password-only")
        page.get_by_role("button", name="Sign in").click()
        page.wait_for_load_state("networkidle")
        assert page.locator(".job-card").count() == 6
        for color in ("score-green", "score-yellow", "score-red", "score-neutral"):
            assert page.locator(f".match-number.{color}").count() > 0
        assert page.locator(".icon").first.evaluate("e => getComputedStyle(e).stroke") != "none"
        page.screenshot(path=str(directory / f"populated-inbox-{width}.png"), full_page=True)
        for path in ("/", "/jobs/1", "/preferences", "/criteria", "/connections", "/runs", f"/runs/{run_id}", "/account"):
            response = page.goto(origin + path, wait_until="networkidle")
            assert response.status == 200
            overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
            if overflow:
                page.screenshot(path=str(directory / f"overflow-{width}.png"), full_page=True)
            assert not overflow, (width, path, page.evaluate("Array.from(document.querySelectorAll('main *')).filter(e => e.getBoundingClientRect().right > innerWidth + 1).map(e => ({tag:e.tagName, cls:e.className, width:e.getBoundingClientRect().width})).slice(0,20)"))
            open_navigation_group(page, 'settings')
            assert page.get_by_role("button", name="Sign out", exact=True).is_visible()
            assert page.locator(".window-bar table").count() == 0
            if path == "/runs":
                assert page.get_by_role("heading", name="AI usage history", exact=True).count() == 1
            if path in ("/jobs/1", "/connections", "/runs"):
                page.screenshot(path=str(directory / f"{path.strip('/').replace('/', '-')}-{width}.png"), full_page=True)
            if path == f"/runs/{run_id}":
                assert page.locator('.run-result').count() == 6
                page.get_by_text('Official website · Answer was not a JSON object', exact=True).click()
                assert page.get_by_text('Provider reference:', exact=False).is_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                assert "This complete summary remains readable" in page.locator('.run-summary').first.inner_text()
                page.screenshot(path=str(directory / f"run-results-{width}.png"), full_page=True)
        # Account navigation and logout must work even on a narrow screen and error page.
        reveal_navigation(page, "/account").click()
        expect(page).to_have_url(origin + "/account")
        page.goto(origin + "/jobs/999999")
        assert page.locator(".error-panel").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        open_navigation_group(page, 'settings')
        page.get_by_role("button", name="Sign out", exact=True).click()
        assert page.url.endswith("/login")
        page.goto(origin + "/register")
        assert page.get_by_role("button", name="Send verification link").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.goto(origin)
        page.keyboard.press("Tab")
        assert page.get_by_role("link", name="Skip to content").evaluate("e => e === document.activeElement")
        assert not errors, errors
        assert not external, external
        browser.close()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Opt-in local browser check')
@pytest.mark.parametrize('width', [375, 1440])
def test_application_status_tracking_and_private_feedback(platform, width):
    from playwright.sync_api import sync_playwright
    with dashboard_server(platform) as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': width, 'height': 1000})
        page.goto(origin)
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill('a-long-test-password-only')
        page.get_by_role('button', name='Sign in').click()
        page.goto(origin + '/jobs/1')
        assert page.get_by_label('Status', exact=True).locator('option').all_text_contents() == ['New', 'Want to apply', 'Applied', 'Ignore']
        assert page.get_by_label('Snooze until', exact=True).count() == 0
        page.get_by_label('Private notes', exact=True).fill('My private application tracking note.')
        for state, label in [('want_to_apply', 'Want to apply'), ('applied', 'Applied'), ('ignore', 'Ignore')]:
            page.get_by_label('Status', exact=True).select_option(state)
            page.get_by_role('button', name='Save your notes', exact=False).click()
            page.wait_for_load_state('networkidle')
            assert page.get_by_label('Status', exact=True).input_value() == state
            assert page.get_by_label('Private notes', exact=True).input_value() == 'My private application tracking note.'
            page.goto(origin + '/?view=' + state)
            assert page.locator('.job-card').count() == 1
            assert page.locator('.job-card .job-tags').get_by_text('Ignored' if label=='Ignore' else label, exact=True).is_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.goto(origin + '/jobs/1')
        page.screenshot(path=f'/tmp/job-radar-browser-check/application-status-{width}.png', full_page=True)
        page.goto(origin + '/?view=all')
        assert page.locator('.job-card').count() == 1
        reveal_navigation(page, '/matches').click()
        if width<800:
            page.get_by_label('Matches view',exact=True).select_option(label='Ignored')
        else:
            page.locator('nav[aria-label="Matches views"]').get_by_role('link', name='Ignored', exact=True).click()
        page.wait_for_url('**/matches?view=ignore')
        assert page.locator('.job-card').count() == 1
        open_navigation_group(page, 'settings')
        page.get_by_role('button', name='Sign out', exact=True).click()
        page.get_by_label('Email address').fill('bob@example.test')
        page.get_by_label('Password', exact=True).fill('a-long-test-password-only')
        page.get_by_role('button', name='Sign in').click()
        page.goto(origin + '/jobs/1')
        assert page.get_by_label('Status', exact=True).input_value() == 'new'
        assert page.get_by_label('Private notes', exact=True).input_value() == ''
        browser.close()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Opt-in local browser check')
def test_company_library_private_forms_and_mobile_layout(platform):
    from playwright.sync_api import sync_playwright
    from job_radar.platform.store import Store
    with Store(platform[0]) as store, store.db:
        company = dict(store.db.execute('SELECT * FROM companies').fetchone())
    with dashboard_server(platform) as origin:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            page.goto(origin)
            page.get_by_label('Email address').fill('alice@example.test')
            page.get_by_label('Password', exact=True).fill('a-long-test-password-only')
            page.get_by_role('button', name='Sign in').click()
            reveal_navigation(page, '/companies').click()
            page.get_by_role('link', name='Open notes').click()
            assert page.get_by_role('heading', name='Research sources', exact=True).count() == 0
            assert page.get_by_role('link', name='Source profile ↗', exact=True).count() == 0
            page.get_by_text('Add a sourced observation', exact=True).click()
            page.get_by_label('Evidence field', exact=True).select_option('career_rating')
            page.get_by_label('Brief observation', exact=True).fill('Engineering reviewers describe strong learning opportunities.')
            page.get_by_label('Source URL', exact=True).fill('https://www.kununu.com/de/acme')
            page.get_by_label('Source type', exact=True).select_option('employee_reviews')
            page.get_by_label('Numeric value (optional)', exact=True).fill('4.1')
            page.get_by_label('Original scale (optional)', exact=True).fill('5')
            page.get_by_label('Review count', exact=True).fill('123')
            page.get_by_label('Scope', exact=True).fill('Germany engineering')
            page.get_by_role('button', name='Save private observation').click()
            assert 'Engineering reviewers describe strong learning' in page.content()
            page.get_by_text('Add a sourced product', exact=True).click()
            page.get_by_label('Product name', exact=True).fill('Acme Cloud')
            page.get_by_label('Brief product description', exact=True).fill('Infrastructure observability for engineering teams.')
            page.get_by_label('Product labels', exact=True).fill('developer-tools, infrastructure, B2B')
            page.get_by_label('Product source URL', exact=True).fill('https://acme.example.com/product')
            page.get_by_role('button', name='Save private product').click()
            page.get_by_role('link', name='Senior Backend Engineer').click()
            page.get_by_text('Change company or product association', exact=True).click()
            page.get_by_label('Product for this vacancy', exact=True).select_option(label='Acme · Acme Cloud')
            page.get_by_role('button', name='Save company association', exact=True).click()
            page.get_by_text('Change company or product association', exact=True).click()
            assert page.get_by_label('Product for this vacancy', exact=True).input_value() != ''
            page.get_by_role('link', name='Acme · Company notes').click()
            page.wait_for_load_state('networkidle')
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            page.screenshot(path='/tmp/job-radar-browser-check/company-sources-mobile.png', full_page=True)
            reveal_navigation(page, '/connections').click()
            assert page.locator('[name=company_research_enabled]').count() == 0
            assert page.get_by_role('heading', name='Company research', exact=True).count() == 0
            page.goto(origin + '/connections?section=queue')
            page.get_by_role('button', name='Save queue priorities', exact=True).click()
            page.wait_for_load_state('networkidle')
            assert page.locator('[name=company_research_sources]').count() == 0
            assert page.get_by_label('Levels.fyi · compensation context', exact=True).count() == 0
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            open_navigation_group(page, 'settings')
            page.get_by_role('button', name='Sign out').click()
            page.get_by_label('Email address').fill('bob@example.test')
            page.get_by_label('Password', exact=True).fill('a-long-test-password-only')
            page.get_by_role('button', name='Sign in').click()
            page.goto(origin+'/companies/1')
            assert 'Engineering reviewers describe strong learning' not in page.content()
            assert 'Acme Cloud' not in page.content()
            assert page.get_by_role('heading', name='Confirm shared identity').count() == 0
            browser.close()
