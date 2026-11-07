import json

import httpx

from job_radar.api.client import FreehireClient
from job_radar.config import Profile, SearchConfig, load_searches
from job_radar.ingestion.pipeline import ingest
from job_radar.reporting.quality import generate_report, sample_jobs, statistics_for


def config():
    original = load_searches("config/searches.yaml")
    return SearchConfig(searches=original.searches[:2], page_size=2, max_records_per_search=2, request_interval_seconds=0)


def test_end_to_end_twice_offline(repo, payload, tmp_path):
    def handler(request):
        return httpx.Response(200, json={"data": [payload], "meta": {"total": 1, "limit": 2, "offset": 0}})
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        first = ingest(repo, client, config(), Profile())
        second = ingest(repo, client, config(), Profile())
    assert sum(r["new"] for r in first) == 1
    assert sum(r["new"] for r in second) == 0
    assert sum(r["duplicate"] for r in second) == 2
    assert repo.db.execute("SELECT COUNT(*) FROM ingestion_pages").fetchone()[0] == 4
    assert repo.db.execute("SELECT COUNT(*) FROM job_search_matches").fetchone()[0] == 2
    assert len(repo.jobs()) == 1
    assert repo.jobs()[0]["source_created_at"] != repo.jobs()[0]["posted_at"]
    stats = statistics_for(repo)
    assert stats["unique_jobs"] == 1 and stats["multi_search_jobs"] == 1
    assert len(stats["batches"]) == 2
    assert sample_jobs(repo) == sample_jobs(repo)
    path = generate_report(repo, tmp_path / "reports" / "quality.md")
    assert "Unique vacancies: **1**" in path.read_text()
    assert "not yet reviewed" in path.read_text()


def test_fail_ignored_filter_preserves_run_error(repo, payload):
    def handler(request):
        return httpx.Response(200, json={"data": [payload], "meta": {"total": 1, "limit": 2, "offset": 0, "ignored_params": [{"param": "countries"}]}})
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        runs = ingest(repo, client, config(), Profile(), "S01")
    assert runs[0]["status"] == "failed" and runs[0]["api_requests"] == 1
    assert runs[0]["retrieved"] == 0
    assert "ignored_filter" in runs[0]["errors"][0]
    assert repo.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_disappearance_does_not_close(repo, payload):
    def handler(request):
        return httpx.Response(200, json={"data": [payload], "meta": {"total": 1, "limit": 2, "offset": 0}})
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        ingest(repo, client, config(), Profile(), "S01")
    def empty(request):
        return httpx.Response(200, json={"data": [], "meta": {"total": 0, "limit": 2, "offset": 0}})
    with FreehireClient(transport=httpx.MockTransport(empty), interval=0) as client:
        ingest(repo, client, config(), Profile(), "S01")
    assert repo.jobs()[0]["closed_at"] is None


def test_upstream_update_through_pipeline(repo, payload):
    def handler(request):
        return httpx.Response(200, json={"data": [payload], "meta": {"total": 1, "limit": 2, "offset": 0}})
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        ingest(repo, client, config(), Profile(), "S01")
        payload["description"] = "Build a different platform and own backend architecture."
        runs = ingest(repo, client, config(), Profile(), "S01")
    assert runs[0]["updated"] == 1 and runs[0]["new"] == 0
    assert json.loads(repo.jobs()[0]["raw_payload"])["description"] == payload["description"]


def test_page_transaction_rolls_back_on_processing_failure(repo, payload, monkeypatch):
    from job_radar.ingestion import pipeline
    def handler(request):
        return httpx.Response(200, json={"data": [payload], "meta": {"total": 1, "limit": 2, "offset": 0}})
    def fail(*args):
        raise RuntimeError("simulated processing failure")
    monkeypatch.setattr(pipeline, "classify", fail)
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        runs = ingest(repo, client, config(), Profile(), "S01")
    assert runs[0]["status"] == "failed" and runs[0]["retrieved"] == 0
    assert repo.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    assert repo.db.execute("SELECT COUNT(*) FROM ingestion_pages").fetchone()[0] == 0
