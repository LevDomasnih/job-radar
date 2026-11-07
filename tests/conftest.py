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
