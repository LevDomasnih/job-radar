"""Opt-in browser check: RUN_BROWSER=1 uv run pytest -q -m browser."""
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from job_radar.web.app import create_app
from test_dashboard import platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv("RUN_BROWSER") != "1", reason="Explicit browser smoke test")
def test_dashboard_browser_flow(platform):
    from playwright.sync_api import sync_playwright

    db, key, *_ = platform
    app = create_app(db, key)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(.025)
    assert server.started
    directory = Path("/tmp/job-radar-browser-check")
    directory.mkdir(exist_ok=True)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{port}/")
            page.get_by_label("Email address").fill("alice@example.test")
            page.get_by_label("Password", exact=True).fill("a-long-test-password-only")
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_load_state("networkidle")
            page.screenshot(path=str(directory / "after-login.png"), full_page=True)
            assert "Your opportunity inbox" in page.locator("h1").inner_text(), page.locator(".error-panel").inner_text() if page.locator(".error-panel").count() else page.locator("h1").inner_text()
            page.get_by_role("heading", name="Your opportunity inbox").wait_for()
            page.screenshot(path=str(directory / "inbox-desktop.png"), full_page=True)
            page.get_by_role("link", name="Preferences & weights").click()
            page.get_by_label("Product interests", exact=True).fill("Developer tools, infrastructure and databases")
            page.get_by_label("Weight for Technical fit").fill("3")
            page.get_by_role("button", name="Save preferences").click()
            page.wait_for_load_state("networkidle")
            assert not page.locator(".error-panel").count(), page.locator(".error-panel").inner_text()
            assert page.get_by_label("Product interests", exact=True).input_value() == "Developer tools, infrastructure and databases"
            page.get_by_role("link", name="Connections & budget").click()
            page.locator("section").filter(has=page.get_by_role("heading", name="Gemini", exact=True)).get_by_label("API key / bot token").fill("browser-test-not-a-real-key")
            page.locator("section").filter(has=page.get_by_role("heading", name="Gemini", exact=True)).get_by_role("button", name="Save securely").click()
            assert "browser-test-not-a-real-key" not in page.content()
            page.get_by_role("link", name="Opportunity inbox", exact=True).click()
            page.get_by_role("link", name="Senior Backend Engineer", exact=True).click()
            page.get_by_label("Private notes").fill("Ask about team ownership")
            page.get_by_label("Status", exact=True).select_option("saved")
            page.get_by_role("button", name="Save your notes").click()
            assert page.get_by_label("Private notes").input_value() == "Ask about team ownership"
            page.screenshot(path=str(directory / "job-desktop.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("link", name="Opportunity inbox", exact=True).click()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.screenshot(path=str(directory / "inbox-mobile.png"), full_page=True)
            assert not errors, errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
