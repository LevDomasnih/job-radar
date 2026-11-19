import pytest

from job_radar.config import Search
from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.storage.repository import Repository


@pytest.fixture
def payload():
    return {"public_slug": "senior-backend-acme", "title": "Senior Backend Engineer",
            "company": "Acme", "url": "https://example.com/jobs/42", "location": "Remote Germany",
            "countries": ["de"], "regions": ["eu"], "work_mode": "remote",
            "description": "<p>Design and build distributed systems, APIs and backend services. Own architecture and write production code.</p>",
            "created_at": "2026-11-01T00:00:00Z", "posted_at": "2026-10-01T00:00:00Z",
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
