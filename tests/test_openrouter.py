import json

import httpx
import pytest

from job_radar.platform.models import Settings
from job_radar.platform.providers import OPENROUTER_MODELS
from job_radar.platform.security import Vault
from job_radar.platform.service import inbox
from job_radar.platform.store import Store
from test_dashboard import platform, run_job


def reply(request):
    payload = json.loads(request.content)
    assert request.url.host == "openrouter.ai"
    assert request.headers["Authorization"] == "Bearer fake-openrouter-only"
    if request.url.path == "/api/v1/systemone":
        assert payload["model"] == "typesafe/jev-1.14"
        answers = {}
        for name, question in payload["questions"].items():
            if question["type"] == "score": answers[name] = {"score": 1.6, "confidence": .99}
            else: answers[name] = {"choice": "p0" if name.endswith("__evidence") else next(iter(question["criteria"])), "confidence": .99}
        return httpx.Response(200, json={"model": payload["model"], "answers": answers, "usage": {"input_tokens": 1000, "output_tokens": 100, "cost": .000042}})
    assert request.url.path == "/api/v1/chat/completions"
    assert payload["model"] in OPENROUTER_MODELS
    assert payload["provider"]["require_parameters"] and not payload["provider"]["allow_fallbacks"]
    assert payload["provider"]["max_price"]["request"] == 0
    assert payload["response_format"]["json_schema"]["strict"]
    prompt = json.loads(payload["messages"][0]["content"])
    result = {"summary": "Build backend services and own distributed systems.", "concerns": ["Confirm on-call"], "questions": ["What is the promotion path?"]}
    if payload["response_format"]["json_schema"]["name"] != "job_brief":
        result["findings"] = [{"criterion_id": c["id"], "value": "met" if c["kind"] == "requirement" else 8 if c["kind"] == "rating" else c["options"][0], "confidence": .99, "evidence": ["p0"], "reason": "Supplied evidence."} for c in prompt["criteria"]]
    return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 300, "cost": .0002}})


@pytest.mark.parametrize("screening", ["jev", "gemini"])
def test_one_key_runs_screening_and_text_with_cache_and_isolated_usage(platform, screening):
    db, key, alice, bob = platform
    vault, requests = Vault(key), []
    def transport(request):
        requests.append(request)
        return reply(request)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice)
        settings.ai_provider, settings.screening = "openrouter", screening
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        assert run_job(store, vault, alice, client)[0] == "complete"
        assert len(requests) == (2 if screening == "jev" else 1)
        job = inbox(store, alice)[0]
        assert not job["pending"] and job["ranking"]["match"] == 8
        assert store.spending(alice) == pytest.approx(.000242 if screening == "jev" else .0002)
        assert all(r[0].startswith("openrouter:") for r in store.db.execute("SELECT provider FROM usage_ledger"))
        assert run_job(store, vault, alice, client)[0] == "complete"
        assert len(requests) == (2 if screening == "jev" else 1)
        store.save_settings(bob, settings)
        assert run_job(store, vault, bob, client)[0] == "partial"
        assert len(requests) == (2 if screening == "jev" else 1)


@pytest.mark.parametrize("model", list(OPENROUTER_MODELS))
def test_supported_text_model_choices(platform, model):
    db, key, alice, _ = platform
    vault = Vault(key)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(reply)) as client:
        settings = store.settings(alice)
        settings.ai_provider, settings.screening, settings.openrouter_model = "openrouter", "gemini", model
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        assert run_job(store, vault, alice, client)[0] == "complete"
        assert inbox(store, alice)[0]["assessment"]["model"] == model


@pytest.mark.parametrize("failure", ["timeout", "refusal", "length", "bad_json", "bad_choice", "bad_usage"])
def test_failures_keep_work_pending_and_never_retry_or_echo_tokens(platform, failure):
    db, key, alice, _ = platform
    vault, calls = Vault(key), []
    def transport(request):
        calls.append(request)
        if failure == "timeout": raise httpx.ReadTimeout("fake-openrouter-only", request=request)
        if failure == "bad_json": return httpx.Response(200, content=b"invalid")
        if failure == "bad_choice": return httpx.Response(200, json={"choices": [None]})
        if failure == "bad_usage": return httpx.Response(200, json={"usage": []})
        return httpx.Response(200, json={"choices": [{"finish_reason": "length" if failure == "length" else "stop", "message": {"refusal": "refused", "content": "{}"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 1, "cost": .00001}})
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice)
        settings.ai_provider, settings.screening = "openrouter", "gemini"
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        status, run = run_job(store, vault, alice, client)
        assert status == "partial" and len(calls) == 1
        assert inbox(store, alice)[0]["pending"]
        assert "fake-openrouter-only" not in store.db.execute("SELECT error FROM app_runs WHERE id=?", (run["id"],)).fetchone()[0]


def test_provider_model_cache_semantics_preserve_direct_and_ignore_weights():
    settings = Settings()
    old = settings.evaluation_config()
    settings.openrouter_model = "z-ai/glm-5.3-flash"
    assert settings.evaluation_config() == old
    settings.ai_provider = "openrouter"
    routed = settings.evaluation_config()
    assert routed != old
    settings.criteria[2].weight = 10
    assert settings.evaluation_config() == routed
    settings.openrouter_model = "openai/gpt-6-luna"
    assert settings.evaluation_config() != routed
