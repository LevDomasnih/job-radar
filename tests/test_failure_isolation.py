"""Paid requests are mocked; only confirmed output failures permit one final recovery."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.platform.security import Vault
from job_radar.platform.run_execution import execute_run
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
from test_openrouter import reply


def prepare(store, vault, user, payload, count=3, screening="llm"):
    for i in range(2, count+1):
        item = payload | {"public_slug": f"isolation-case-{i}", "title": f"Senior Backend Engineer {i}"}
        job_id,_ = store.upsert(normalize(WireJob.model_validate(item), item), "S01")
        store.db.execute("INSERT INTO user_discoveries VALUES (?,?,'fixture')",(user,job_id))
    store.db.commit()
    settings = store.settings(user).model_copy(update={"screening": screening, "max_jobs": count})
    store.save_settings(user, settings)
    store.save_secret(user, "openrouter", "fake-openrouter-only", vault)
    return settings


def perform(store, vault, user, client, telegram_client=None):
    run_id = store.enqueue(user, "evaluate")
    status = execute_run(store, vault, store.claim(), client=client, telegram_client=telegram_client)
    run = dict(store.db.execute("SELECT * FROM app_runs WHERE id=?", (run_id,)).fetchone())
    return status, run, json.loads(run["progress_json"]), store.run_results(user, run_id)


def malformed(request, failure):
    data = reply(request).json()
    if failure == "jev":
        data["answers"] = {}
    elif failure == "json":
        data["choices"][0]["message"]["content"] = "<script>fake-openrouter-only</script>"
    elif failure == "schema":
        data["choices"][0]["message"]["content"] = '{"findings":true}'
    elif failure == "duplicate":
        content = json.loads(data["choices"][0]["message"]["content"])
        content["findings"].append(content["findings"][0])
        data["choices"][0]["message"]["content"] = json.dumps(content)
    elif failure == "length":
        data["choices"][0]["finish_reason"] = "length"
    elif failure == "refusal":
        data["choices"][0]["message"]["refusal"] = "Untrusted refusal content"
    return httpx.Response(200, json=data)


@pytest.mark.parametrize("failure", ["json", "schema", "duplicate", "length", "refusal", "jev"])
def test_bad_job_does_not_block_next_jobs_and_preserves_charge_and_private_error(platform, payload, failure):
    db, key, alice, bob = platform
    vault, calls = Vault(key), []
    failed_job = [None]
    def transport(request):
        body = json.loads(request.content)
        state = body.get("state") or json.loads(body["messages"][-1]["content"])["state"]
        title = json.loads(state["passages"]["p0"])["title"]
        calls.append((title, request.url.path))
        if len(calls) == 1 or title == failed_job[0]:
            failed_job[0] = title
            return malformed(request, failure)
        return reply(request)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        prepare(store, vault, alice, payload, screening="jev" if failure == "jev" else "llm")
        status, run, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and progress["evaluated"] == 2 and progress["failed"] == 1 and progress["pending"] == 1
        failed = next(j for j in results if j["title"] == failed_job[0])
        assert failed["pending"] and failed["error"]
        assert sum(title == failed_job[0] for title, _ in calls) == (1 if failure in {"refusal", "jev"} else 2)
        assert all(not j["pending"] for j in results if j is not failed)
        assert "fake-openrouter-only" not in json.dumps(results) + run["error"]
        assert store.db.execute("SELECT charged_usd FROM usage_ledger ORDER BY id LIMIT 1").fetchone()[0] > 0
        assert store.run_results(bob, run["id"]) == []
        failed_id, run_id = failed["id"], run["id"]
    with Store(db) as store:
        assert next(j for j in store.run_results(alice, run_id) if j["id"] == failed_id)["error"]
    with TestClient(create_app(db, key)) as client:
        sign_in(client)
        page = client.get(f"/runs/{run_id}")
        assert page.status_code == 200 and "Assessment incomplete in this run:" in page.text
        assert "fake-openrouter-only" not in page.text


@pytest.mark.parametrize("failure", [401, 402, 403, 404, 422, 429, 500, 502, 503, "timeout", "envelope", "paid_envelope", "choice_error", "finish_error"])
def test_account_route_or_service_failure_stops_before_next_job(platform, payload, failure):
    db, key, alice, _ = platform
    vault, calls = Vault(key), []
    def transport(request):
        calls.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("fake-openrouter-only", request=request)
        if failure in {"choice_error", "finish_error"}:
            body = {"choices": [{"finish_reason": "error", "message": {"content": "fake-openrouter-only"}}]}
            if failure == "choice_error":
                body["choices"][0]["error"] = {"code": 402, "message": "fake-openrouter-only"}
            return httpx.Response(200, json=body)
        if failure in {"envelope", "paid_envelope"}:
            body = {"error": {"code": 402, "message": "fake-openrouter-only"}}
            if failure == "paid_envelope":
                body["usage"] = {"prompt_tokens": 100, "completion_tokens": 1, "cost": .0001}
            return httpx.Response(200, json=body)
        return httpx.Response(failure, text="fake-openrouter-only")
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        prepare(store, vault, alice, payload)
        status, run, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1
        assert progress["failed"] == 1 and progress["pending"] == 3 and progress["evaluated"] == 0
        assert all(j["pending"] for j in results)
        assert "fake-openrouter-only" not in json.dumps(results) + run["error"]
        ledger = store.db.execute("SELECT * FROM usage_ledger").fetchone()
        if failure == "paid_envelope":
            assert ledger["charged_usd"] == .0001 and ledger["status"] == "complete"
        else:
            assert ledger["charged_usd"] is None and ledger["reserved_usd"] > 0


def test_three_consecutive_invalid_results_stop_spending_on_a_broken_route(platform, payload):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        return malformed(request, "schema")
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload, count=5)
        status, run, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 3
        assert progress["failed"] == 3 and progress["pending"] == 5
        assert "three consecutive" in run["error"]
        assert sum("error" in j for j in results) == 3


def test_single_job_http_400_is_isolated_while_three_consecutive_400s_stop_batch(platform, payload):
    db, key, alice, _ = platform
    vault = Vault(key)
    calls = []
    def one_bad(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(400, json={"error": {"message": "fake-openrouter-only"}})
        return reply(request)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(one_bad)) as client:
        prepare(store, vault, alice, payload, count=3)
        status, run, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 3
        assert progress["failed"] == 1 and progress["evaluated"] == 2
        assert "fake-openrouter-only" not in run["error"]
    calls.clear()
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(req) or httpx.Response(400, text="bad"))) as client:
        for i in range(4, 8):
            item = payload | {"public_slug": f"bad-400-{i}", "title": f"Bad 400 {i}"}
            job_id, _ = store.upsert(normalize(WireJob.model_validate(item), item), "S01")
            store.db.execute("INSERT OR IGNORE INTO user_discoveries VALUES (?,?,'fixture')", (alice, job_id))
        store.db.commit()
        status, run, progress, _ = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 3 and progress["failed"] == 3
        assert "three consecutive" in run["error"]


def test_a_success_resets_the_consecutive_failure_guard(platform, payload):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        return reply(request) if len(calls) == 3 else malformed(request, "schema")
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload, count=5)
        status, run, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 6
        assert progress["failed"] == 4 and progress["evaluated"] == 1 and progress["pending"] == 4
        assert "three consecutive" in run["error"]
        assert progress["stop_reason"] == "assessment_circuit"


def test_luna_failure_keeps_jev_and_a_later_explicit_run_reuses_it(platform, payload):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request.url.path)
        if len(calls) in {2,5}:
            return malformed(request, "schema")
        return reply(request)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload, count=2, screening="jev")
        status, run, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and progress["evaluated"] == 1 and len(calls) == 5
        pending = next(j for j in results if j["pending"])
        assert pending["assessment"]["provider"] == "jev" and pending["assessment"]["stage"] == "screened"
        store.enqueue(alice, "evaluate", pending["id"])
        assert execute_run(store, vault, store.claim(), client=client) == "complete"
        assert len(calls)==5  # An ordinary single-job run cannot bypass the retry guard.
        store.enqueue(alice, "evaluate", pending["id"],retry_ai=True)
        assert execute_run(store, vault, store.claim(), client=client) == "complete"
        assert len(calls) == 6 and calls[-1] == "/api/v1/chat/completions"


def test_budget_still_stops_new_calls_after_an_individual_failure(platform, payload):
    db, key, alice, _ = platform
    calls = []
    with Store(db) as store:
        vault = Vault(key)
        prepare(store, vault, alice, payload)
        def transport(request):
            calls.append(request)
            # A user lowering a limit must apply before the next reservation.
            settings = store.settings(alice)
            settings.run_budget = 0
            store.save_settings(alice, settings)
            return malformed(request, "schema")
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            status, run, progress, _ = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1 and progress["failed"] == 1
        assert "budget reached" in run["error"]


def test_optional_null_error_fields_do_not_reject_successful_responses(platform, payload):
    db, key, alice, _ = platform
    def transport(request):
        data = reply(request).json()
        data["error"] = None
        data["choices"][0]["error"] = None
        return httpx.Response(200, json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload, count=2)
        status, _, progress, _ = perform(store, vault, alice, client)
        assert status == "complete" and progress["evaluated"] == 2 and progress["failed"] == 0


def test_oversized_job_is_skipped_before_billing_and_next_job_proceeds(platform, payload):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        return reply(request)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload, count=2)
        with store.db:
            store.db.execute("UPDATE jobs SET description=? WHERE id=2", ("🛰"*48000,))
        status, _, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1 and progress["evaluated"] == 1
        assert progress["failed"] == 1 and progress["pending"] == 1
        assert "context is too large" in next(j for j in results if j["id"] == 2)["error"]
        assert store.db.execute("SELECT count(*) FROM usage_ledger").fetchone()[0] == 1


def test_cancellation_after_bad_job_prevents_next_paid_request(platform, payload):
    db, key, alice, _ = platform
    calls = []
    with Store(db) as store:
        vault = Vault(key)
        prepare(store, vault, alice, payload)
        def transport(request):
            calls.append(request)
            with store.db:
                store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE status='running'")
            return malformed(request, "schema")
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            status, _, progress, _ = perform(store, vault, alice, client)
        assert status == "cancelled" and len(calls) == 1
        assert progress["failed"] == 1 and progress["pending"] == 3


def test_partial_batch_still_sends_completion_digest_with_failed_count(platform, payload):
    db, key, alice, _ = platform
    calls, sent = [], []
    def provider(request):
        calls.append(request)
        return malformed(request, "schema") if len(calls) in {1,4} else reply(request)
    def telegram(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(provider)) as client, httpx.Client(transport=httpx.MockTransport(telegram)) as delivery:
        vault = Vault(key)
        settings = prepare(store, vault, alice, payload)
        settings.telegram_enabled, settings.notify_quiet, settings.telegram_chat = True, True, "123"
        store.save_settings(alice, settings)
        store.save_secret(alice, "telegram", "fake-telegram-only", vault)
        status, _, progress, _ = perform(store, vault, alice, client, delivery)
        assert status == "partial" and progress["evaluated"] == 2 and progress["failed"] == 1
        assert len(sent) == 1 and "completed with assessment issues" in sent[0]["text"] and "Action needed" in sent[0]["text"]
        assert store.db.execute("SELECT status FROM deliveries").fetchone()[0] == "sent"


@pytest.mark.parametrize("body,screening", [
    ({}, "llm"), ({"choices": []}, "llm"), ({"choices": [None]}, "llm"),
    ({"choices": [{}]}, "llm"), ({"choices": [{"finish_reason": "stop", "message": []}]}, "llm"),
    ({"choices": [{"finish_reason": "stop", "message": {}}]}, "llm"),
    ({"choices": [{"finish_reason": "stop", "message": {"content": []}}]}, "llm"),
    ({"choices": [{"message": {"content": "{}"}}]}, "llm"),
    ({}, "jev"), ({"answers": []}, "jev"),
])
def test_unusable_provider_envelope_stops_the_batch_immediately(platform, payload, body, screening):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        return httpx.Response(200, json=body)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload, screening=screening)
        status, run, progress, _ = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1 and progress["failed"] == 1
        assert progress["evaluated"] == 0 and progress["pending"] == 3
        assert "unusable response envelope" in run["error"]
        assert store.db.execute("SELECT charged_usd,status FROM usage_ledger").fetchone()[0] is None


@pytest.mark.parametrize("counters,expected_tokens", [
    ({}, (None, None)), ({"prompt_tokens": 100}, (100, None)),
    ({"completion_tokens": 5}, (None, 5)),
    ({"prompt_tokens": True, "completion_tokens": -1}, (None, None)),
])
@pytest.mark.parametrize("provider_error", [False, True])
def test_reported_cost_is_preserved_without_complete_token_counters(platform, payload, counters, expected_tokens, provider_error):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        data = {"error": {"code": 502}} if provider_error else reply(request).json()
        data["usage"] = {"cost": .25} | counters
        return httpx.Response(200, json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload, count=1)
        status, _, progress, _ = perform(store, vault, alice, client)
        assert len(calls) == 1 and status == ("partial" if provider_error else "complete")
        ledger = store.db.execute("SELECT * FROM usage_ledger").fetchone()
        assert ledger["charged_usd"] == .25 and ledger["status"] == "usage_partial"
        assert (ledger["input_tokens"], ledger["output_tokens"]) == expected_tokens
        assert store.spending(alice) == .25


def test_known_charge_without_tokens_enforces_budget_before_next_job(platform, payload):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        data = malformed(request, "schema").json()
        data["usage"] = {"cost": .5}
        return httpx.Response(200, json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload)
        status, run, progress, _ = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1 and progress["pending"] == 3
        assert "budget reached" in run["error"] and store.spending(alice) == .5


@pytest.mark.parametrize("status_code", [400, 402, 429, 502])
def test_non_200_reported_charge_is_retained_without_token_counters(platform, payload, status_code):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        return httpx.Response(status_code, json={"error": {"message": "fake-openrouter-only"}, "usage": {"cost": .25}})
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload)
        status, run, progress, _ = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1 and progress["pending"] == 3
        assert f"HTTP {status_code}" in run["error"] and "fake-openrouter-only" not in run["error"]
        assert store.spending(alice) == .25
        ledger = store.db.execute("SELECT charged_usd,status FROM usage_ledger").fetchone()
        assert tuple(ledger) == (.25, "usage_partial")


@pytest.mark.parametrize("stage", ["text", "jev"])
@pytest.mark.parametrize("status_code", [200, 502])
@pytest.mark.parametrize("counter", [2**63, 10**100])
def test_oversized_token_counters_do_not_discard_reported_cost(platform, stage, status_code, counter):
    from job_radar.platform.evaluation import Evaluator, ProviderError
    db, key, alice, _ = platform
    with Store(db) as store:
        vault = Vault(key)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        settings = store.settings(alice)
        run_id = store.enqueue(alice, "evaluate")
        field = "prompt_tokens" if stage == "text" else "input_tokens"
        body = {"error": {"code": 502}, "usage": {"cost": .25, field: counter}}
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(status_code, json=body))) as client:
            evaluator = Evaluator(store, vault, alice, run_id, settings, client)
            with pytest.raises(ProviderError):
                evaluator.request(stage, {"model": settings.openrouter_model if stage == "text" else settings.openrouter_jev_model})
        ledger = store.db.execute("SELECT charged_usd,input_tokens,output_tokens,status FROM usage_ledger").fetchone()
        assert tuple(ledger) == (.25, None, None, "usage_partial")
        assert store.spending(alice) == .25


def test_large_integer_reported_cost_uses_real_storage_and_blocks_more_work(platform, payload):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        data = malformed(request, "schema").json()
        data["usage"] = {"cost": 10**20}
        return httpx.Response(200, json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload)
        status, run, progress, _ = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1 and progress["pending"] == 3
        assert "budget reached" in run["error"] and store.spending(alice) == 1e20


@pytest.mark.parametrize("cost", [10**400, "0.25", True, -1])
def test_unusable_cost_metadata_stops_safely_and_retains_reservation(platform, payload, cost):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(request)
        data = reply(request).json()
        data["usage"] = {"cost": cost}
        return httpx.Response(200, json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        vault = Vault(key)
        prepare(store, vault, alice, payload)
        status, run, progress, _ = perform(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1 and progress["pending"] == 3
        ledger = store.db.execute("SELECT charged_usd,status,reserved_usd FROM usage_ledger").fetchone()
        assert ledger["charged_usd"] is None and ledger["status"] == "uncertain" and ledger["reserved_usd"] > 0


@pytest.mark.parametrize("failure", [401, 402, 503, "timeout"])
def test_default_jev_systemic_failure_stops_before_next_job(platform, payload, failure):
    db, key, alice, _ = platform
    vault, calls = Vault(key), []
    def transport(request):
        calls.append(request.url.path)
        if failure == "timeout":
            raise httpx.ReadTimeout("fake-openrouter-only", request=request)
        return httpx.Response(failure, text="fake-openrouter-only")
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        prepare(store, vault, alice, payload, screening="jev")
        status, run, progress, results = perform(store, vault, alice, client)
        assert status == "partial" and calls == ["/api/v1/systemone"]
        assert progress["failed"] == 1 and progress["pending"] == 3 and progress["evaluated"] == 0
        assert "fake-openrouter-only" not in json.dumps(results) + run["error"]
