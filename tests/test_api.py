from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from job_radar.api.client import APIError, FreehireClient, retry_after


def response(request, payload, **meta):
    params = request.url.params
    return httpx.Response(200, json={"data": [payload], "meta": {
        "total": 1, "limit": int(params.get("limit", 1)), "offset": int(params.get("offset", 0)), **meta}})


def test_live_shape_parsing(payload):
    with FreehireClient(transport=httpx.MockTransport(lambda r: response(r, payload)), interval=0) as client:
        page, raw = client.page({"limit": 1, "offset": 0})
    assert page.data[0].company == "Acme"
    assert raw["data"][0]["description"].startswith("<p>")


def test_long_configured_pacing_checkpoints_without_a_heartbeat_thread(payload):
    clock, checkpoints = [0.0], []
    with FreehireClient(transport=httpx.MockTransport(lambda r: response(r, payload)), interval=240,
                       clock=lambda:clock[0], sleep=lambda seconds:clock.__setitem__(0,clock[0]+seconds),
                       checkpoint=lambda:checkpoints.append(clock[0])) as client:
        client.page({'limit':1, 'offset':0})
        client.page({'limit':1, 'offset':0})
    assert clock[0] == 240
    assert len(checkpoints) >= 9
    assert max(b-a for a,b in zip(checkpoints, checkpoints[1:])) <= 30


@pytest.mark.parametrize("invalid", [{"title": None}, {"created_at": "not-a-date"}, {"countries": "DE"}, {"company": ""}])
def test_invalid_record_is_rejected_without_invalidating_page_envelope(payload, invalid):
    payload.update(invalid)
    with FreehireClient(transport=httpx.MockTransport(lambda r: response(r, payload)), interval=0) as client:
        page, raw = client.page({"limit": 1, "offset": 0})
        assert page.data == raw['data'] == []
        assert page.source_count == 1 and page.rejected_records == [0]


@pytest.mark.parametrize("warning", [{"ignored_params": [{"param": "country", "did_you_mean": "countries"}]},
                                     {"ignored_params": ["category"]},
                                     {"ignored_values": [{"param": "seniority", "value": "bogus"}]},
                                     {"ignored_values": {"category": ["definitely_not_a_real_cat"]}}])
def test_ignored_filters_fail_visibly(payload, warning):
    with FreehireClient(transport=httpx.MockTransport(lambda r: response(r, payload, **warning)), interval=0) as client:
        with pytest.raises(APIError, match="ignored_filter"):
            list(client.pages({"countries": "DE"}, max_records=1))


def test_empty_ignored_values_dict_and_user_agent(payload):
    seen = []
    def handler(request):
        seen.append(request.headers.get("User-Agent", ""))
        return response(request, payload, ignored_values={})
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        page, _ = client.page({"limit": 1, "offset": 0})
    assert len(page.data) == 1
    assert seen[0].startswith("ValeriiZhyla/job-radar/") and "github.com/ValeriiZhyla/job-radar" in seen[0]


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_retry_status_and_retry_after(payload, status):
    calls, waits = [], []
    def handler(request):
        calls.append(request)
        return httpx.Response(status, headers={"Retry-After": "2"}) if len(calls) == 1 else response(request, payload)
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0, sleep=waits.append) as client:
        client.page({"limit": 1, "offset": 0})
        assert client.requests == 2
    assert 2 in waits


def test_exponential_backoff_and_failure():
    waits = []
    with FreehireClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)), interval=0, retries=2, sleep=waits.append) as client:
        with pytest.raises(APIError, match="HTTP 503"):
            client.page({"limit": 1, "offset": 0})
        assert client.requests == 3
    assert 1 <= waits[0] < 1.3
    assert any(2 <= w < 2.3 for w in waits)


def test_transport_timeout_retry():
    def handler(request):
        raise httpx.ReadTimeout("mock", request=request)
    with FreehireClient(transport=httpx.MockTransport(handler), retries=1, interval=0, sleep=lambda _: None) as client:
        with pytest.raises(APIError, match="transport_error"):
            client.page({"limit": 1, "offset": 0})
        assert client.requests == 2


def test_non_retryable_error():
    with FreehireClient(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "bad request"})), interval=0) as client:
        with pytest.raises(APIError, match="HTTP 400"):
            client.page({"limit": 1, "offset": 0})
        assert client.requests == 1


def test_retry_after_dates():
    assert retry_after("-1") == 0
    assert retry_after("nonsense") is None
    assert retry_after(None) is None
    assert 1 <= retry_after(format_datetime(datetime.now(UTC) + timedelta(seconds=3))) <= 3


def test_pagination_and_exact_endpoint(payload):
    offsets = []
    def handler(request):
        assert request.url.path == "/api/v1/agent/jobs/search"
        limit, offset = int(request.url.params["limit"]), int(request.url.params["offset"])
        offsets.append((limit, offset))
        return httpx.Response(200, json={"data": [dict(payload, public_slug=f"job-{i}") for i in range(offset, offset + limit)],
                                       "meta": {"total": 12, "limit": limit, "offset": offset}})
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        pages = list(client.pages({"countries": "DE"}, page_size=2, max_records=5))
    assert offsets == [(2, 0), (2, 2), (1, 4)]
    assert sum(len(p.data) for p, _, _ in pages) == 5


def test_short_page_continues_pagination_until_total_or_empty(payload):
    offsets = []
    def handler(request):
        limit, offset = int(request.url.params["limit"]), int(request.url.params["offset"])
        offsets.append((limit, offset))
        # Simulate Freehire dropping 1 filtered row on the first slice while meta.total is still large.
        count = max(0, limit - 1) if offset == 0 else limit
        return httpx.Response(200, json={
            "data": [dict(payload, public_slug=f"job-{offset + i}") for i in range(count)],
            "meta": {"total": 20, "limit": limit, "offset": offset},
        })
    with FreehireClient(transport=httpx.MockTransport(handler), interval=0) as client:
        pages = list(client.pages({"countries": "DE"}, page_size=3, max_records=6))
    assert offsets == [(3, 0), (3, 3)]
    assert [p.source_count for p, _, _ in pages] == [2, 3]


def test_empty_results_stop():
    with FreehireClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [], "meta": {"total": 0, "limit": 20, "offset": 0}})), interval=0) as client:
        assert len(list(client.pages({}, page_size=20))) == 1
        assert client.requests == 1


def test_mismatched_pagination(payload):
    with FreehireClient(transport=httpx.MockTransport(lambda r: response(r, payload, offset=1)), interval=0) as client:
        with pytest.raises(APIError, match="pagination_mismatch"):
            list(client.pages({}))


@pytest.mark.parametrize("page_size,max_records", [(101, 10), (0, 10), (20, 10001)])
def test_pagination_bound(page_size, max_records):
    with FreehireClient(interval=0) as client:
        with pytest.raises(ValueError):
            list(client.pages({}, page_size=page_size, max_records=max_records))


def test_optional_bearer_not_required_or_logged(monkeypatch, payload):
    monkeypatch.setenv("FREEHIRE_API_TOKEN", "test-only-placeholder")
    def handler(request):
        assert request.headers["Authorization"] == "Bearer test-only-placeholder"
        return response(request, payload)
    with FreehireClient(transport=httpx.MockTransport(handler)) as client:
        client.page({"limit": 1, "offset": 0})


def test_request_pacing_uses_elapsed_time(payload):
    times = iter([0.0, 0.3, 1.1])
    waits = []
    with FreehireClient(transport=httpx.MockTransport(lambda r: response(r, payload)), interval=1.1,
                        clock=lambda: next(times), sleep=waits.append) as client:
        client.page({"limit": 1, "offset": 0})
        client.page({"limit": 1, "offset": 0})
    assert waits == pytest.approx([0.8])
