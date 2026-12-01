from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
import pytest

from job_radar.config import Search
from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.platform import security
from job_radar.storage.repository import Repository

# Capture the untouched production Argon2id configuration before the test-only
# session fixture swaps in lower-cost real Argon2id parameters for suite speed.
PRODUCTION_PASSWORDS = security.PASSWORDS
TEST_PASSWORDS = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
TEST_DUMMY_HASH = TEST_PASSWORDS.hash("test-dummy-password-only")


@pytest.fixture(scope="session", autouse=True)
def fast_test_argon2():
    """Use real Argon2id with fast test-only cost; production security.py is unchanged."""
    from job_radar.web import login_routes

    original_passwords = security.PASSWORDS
    original_dummy = security.DUMMY_HASH
    original_login_dummy = login_routes.DUMMY_HASH
    security.PASSWORDS = TEST_PASSWORDS
    security.DUMMY_HASH = TEST_DUMMY_HASH
    login_routes.DUMMY_HASH = TEST_DUMMY_HASH
    try:
        yield
    finally:
        security.PASSWORDS = original_passwords
        security.DUMMY_HASH = original_dummy
        login_routes.DUMMY_HASH = original_login_dummy


@pytest.fixture
def payload():
    recent = datetime.now(UTC)
    created = (recent - timedelta(days=2)).strftime("%Y-%m-%dT00:00:00Z")
    posted = (recent - timedelta(days=5)).strftime("%Y-%m-%dT00:00:00Z")
    return {"public_slug": "senior-backend-acme", "title": "Senior Backend Engineer",
            "company": "Acme", "url": "https://example.com/jobs/42", "location": "Remote Germany",
            "countries": ["de"], "regions": ["eu"], "work_mode": "remote",
            "description": "<p>Design and build distributed systems, APIs and backend services. Own architecture and write production code.</p>",
            "created_at": created, "posted_at": posted,
            "enrichment": {"seniority": "senior", "category": "backend", "employment_type": "full_time"}}


@pytest.fixture
def row(payload):
    return normalize(WireJob.model_validate(payload), payload)


@pytest.fixture
def repo(tmp_path):
    with Repository(tmp_path / "test.sqlite3") as repository:
        for i in (1, 2):
            repository.search(Search(id=f"S0{i}", name="test", geography="germany", seniority="senior", category=["backend"], queries=['title:"senior backend"']))
        repository.db.commit()
        yield repository


@pytest.fixture(scope="session")
def browser_pool():
    """One lazily launched process per engine and pytest worker."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browsers = {}

        def launch(engine="chromium"):
            if engine not in browsers:
                browsers[engine] = getattr(playwright, engine).launch()
            return browsers[engine]

        yield launch, browsers
        for browser in browsers.values():
            browser.close()


@pytest.fixture
def browser_factory(browser_pool):
    """Reuse processes; close every test's pages, cookies and routes on failure too."""
    launch, browsers = browser_pool
    assert all(not browser.contexts for browser in browsers.values()), "Previous test leaked a browser context"
    yield launch
    for browser in browsers.values():
        for context in browser.contexts:
            context.close()


@pytest.fixture
def browser_artifacts(tmp_path, request):
    import hashlib
    import os
    from pathlib import Path

    root = Path(os.getenv("BROWSER_ARTIFACTS_DIR", str(tmp_path)))
    directory = root / hashlib.sha256(request.node.nodeid.encode()).hexdigest()[:16]
    directory.mkdir(parents=True, exist_ok=True)
    return directory
