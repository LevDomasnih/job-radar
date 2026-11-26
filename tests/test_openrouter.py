import json

import httpx
import pytest

from job_radar.platform.models import Settings
from job_radar.platform.evaluation import screening_key
from job_radar.platform.providers import OPENROUTER_MODELS
from job_radar.platform.security import Vault
from job_radar.platform.inbox import inbox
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
    prompt = json.loads(payload["messages"][-1]["content"])
    result = {"position_summary": "Build backend services and own distributed systems.", "fit_summary": "Strong backend overlap with your Python experience.", "concerns": ["Confirm on-call"], "questions": ["What is the promotion path?"]}
    result.update({name:{'value':'unknown','confidence':0,'evidence':[],'reason':'Not established in the supplied posting.'} for name in ('bonus','equity')})
    if 'product_caution' in payload['response_format']['json_schema']['schema']['properties']:
        result['product_caution']={'value':'unknown','confidence':0,'evidence':[],'reason':'Product overlap is not established.'}
    if payload["response_format"]["json_schema"]["name"] != "job_brief":
        result["findings"] = [{"criterion_id": c["id"], "value": "met" if c["kind"] == "requirement" else 8 if c["kind"] == "rating" else c["options"][0], "confidence": .99, "evidence": ["p1" if c["id"] == "technical_fit" else "p0"], "reason": "Supplied evidence."} for c in prompt["criteria"]]
    return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 300, "cost": .0002}})


@pytest.mark.parametrize("screening", ["jev", "llm"])
def test_one_key_runs_screening_and_text_with_cache_and_isolated_usage(platform, screening):
    db, key, alice, bob = platform
    vault, requests = Vault(key), []
    def transport(request):
        requests.append(request)
        return reply(request)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice)
        settings.screening = screening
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
        store.save_settings(bob, Settings.model_validate(settings.model_dump() | {'cv_context':store.settings(bob).cv_context}))
        assert run_job(store, vault, bob, client)[0] == "partial"
        assert len(requests) == (2 if screening == "jev" else 1)


@pytest.mark.parametrize("model", list(OPENROUTER_MODELS))
def test_supported_text_model_choices(platform, model):
    db, key, alice, _ = platform
    vault = Vault(key)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(reply)) as client:
        settings = store.settings(alice)
        settings.screening, settings.openrouter_model = "llm", model
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        assert run_job(store, vault, alice, client)[0] == "complete"
        assert inbox(store, alice)[0]["assessment"]["model"] == model


@pytest.mark.parametrize("failure", ["timeout", "refusal", "length", "bad_json", "bad_choice", "bad_usage", "invalid_schema"])
def test_failures_keep_work_pending_and_only_recover_confirmed_output_errors(platform, failure):
    db, key, alice, _ = platform
    vault, calls = Vault(key), []
    def transport(request):
        calls.append(request)
        if failure == "timeout": raise httpx.ReadTimeout("fake-openrouter-only", request=request)
        if failure == "bad_json": return httpx.Response(200, content=b"invalid")
        if failure == "bad_choice": return httpx.Response(200, json={"choices": [None]})
        if failure == "bad_usage": return httpx.Response(200, json={"usage": []})
        if failure == "invalid_schema":
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"findings": [{"criterion_id": "technical_fit", "confidence": "fake-openrouter-only"}]})}}], "usage": {"prompt_tokens": 10, "completion_tokens": 1, "cost": .00001}})
        return httpx.Response(200, json={"choices": [{"finish_reason": "length" if failure == "length" else "stop", "message": {"refusal": "refused", "content": "{}"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 1, "cost": .00001}})
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice)
        settings.screening = "llm"
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        status, run = run_job(store, vault, alice, client)
        assert status == "partial" and len(calls) == (2 if failure == "invalid_schema" else 1)
        assert inbox(store, alice)[0]["pending"]
        assert "fake-openrouter-only" not in store.db.execute("SELECT error FROM app_runs WHERE id=?", (run["id"],)).fetchone()[0]


def test_model_changes_invalidate_cache_but_weight_changes_do_not():
    settings = Settings()
    original = settings.evaluation_config()
    settings.openrouter_model = "z-ai/glm-5.3-flash"
    changed = settings.evaluation_config()
    assert changed != original
    settings.criteria[2].weight = 10
    assert settings.evaluation_config() == changed
    settings.openrouter_jev_model = "typesafe/jev-1.13"
    assert settings.evaluation_config() != changed


def test_evidenced_preliminary_failure_receives_paid_verification(platform):
    db, key, alice, _ = platform
    vault, calls = Vault(key), []
    def transport(request):
        calls.append(request.url.path)
        response = reply(request)
        if not request.url.path.endswith("systemone"):return response
        data = response.json()
        data["answers"]["location"] = {"choice": "unmet", "confidence": .99}
        data["answers"]["location__evidence"] = {"choice": "p1", "confidence": .99}
        data["answers"]["technical_fit__evidence"] = {"choice": "p1", "confidence": .99}
        return httpx.Response(200, json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice)
        settings.screening = "jev"
        settings.auto_reject = False
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        assert run_job(store, vault, alice, client)[0] == "complete"
        job = inbox(store, alice)[0]
        assert job["ranking"]["status"] == "match" and job["ranking"]["match"] == 8.0 and not job["pending"]
        assert job['assessment']['provider'] == 'jev+openrouter'
        assert calls == ["/api/v1/systemone", "/api/v1/chat/completions"]


def test_text_model_changes_reuse_screening_but_criterion_changes_do_not(platform):
    db, key, alice, bob = platform
    vault, calls = Vault(key), []
    def transport(request):
        calls.append(request.url.path)
        return reply(request)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice)
        settings.screening = "jev"
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        assert run_job(store, vault, alice, client)[0] == "complete"
        assert calls == ["/api/v1/systemone", "/api/v1/chat/completions"]
        job = dict(store.db.execute("SELECT * FROM jobs").fetchone())
        original_key = screening_key(job, settings)
        settings.openrouter_model = "z-ai/glm-5.3-flash"
        store.save_settings(alice, settings)
        assert screening_key(job, settings) == original_key
        assert run_job(store, vault, alice, client, refresh_scope="old_settings")[0] == "complete"
        assert calls.count("/api/v1/systemone") == 1 and calls.count("/api/v1/chat/completions") == 2
        assert store.db.execute("SELECT count(*) FROM evaluations WHERE user_id=? AND json_extract(result_json,'$.stage')='screened'", (alice,)).fetchone()[0] == 1
        settings.reject_threshold = .99
        store.save_settings(alice, settings)
        assert screening_key(job, settings) == original_key
        assert run_job(store, vault, alice, client, refresh_scope="old_settings")[0] == "complete"
        assert calls.count("/api/v1/systemone") == 1 and calls.count("/api/v1/chat/completions") == 3
        settings.criteria[2].instructions += " Prioritize distributed storage."
        store.save_settings(alice, settings)
        assert screening_key(job, settings) != original_key
        assert run_job(store, vault, alice, client, refresh_scope="old_settings")[0] == "complete"
        assert calls.count("/api/v1/systemone") == 2
        store.save_settings(bob, Settings.model_validate(settings.model_dump() | {'cv_context':store.settings(bob).cv_context}))
        store.save_secret(bob, "openrouter", "fake-openrouter-only", vault)
        assert run_job(store, vault, bob, client)[0] == "complete"
        assert calls.count("/api/v1/systemone") == 3


def test_weak_screening_failure_is_verified_by_text_model(platform):
    db, key, alice, _ = platform
    vault, calls = Vault(key), []
    def transport(request):
        calls.append(request.url.path)
        response = reply(request)
        data = response.json()
        if request.url.path.endswith("systemone"):
            data["answers"]["engineering_role"] = {"choice": "unmet", "confidence": .67}
            data["answers"]["engineering_role__evidence"] = {"choice": "p1", "confidence": .99}
        return httpx.Response(200, json=data)
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice); settings.screening = "jev"
        store.save_settings(alice, settings)
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        assert run_job(store, vault, alice, client)[0] == "complete"
        job = inbox(store, alice)[0]
        assert job["criterion_values"]["engineering_role"] == "met"
        assert calls == ["/api/v1/systemone", "/api/v1/chat/completions"]


def test_rules_failure_keeps_text_verification_independent_of_jev_threshold(platform):
    from job_radar.platform.evaluation import evaluation_key

    db, key, alice, _ = platform
    vault, calls = Vault(key), []

    def transport(request):
        calls.append(request.url.path)
        return reply(request)

    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        settings = store.settings(alice)
        assert settings.screening == "rules" and settings.summaries
        with store.db:
            store.db.execute("UPDATE jobs SET title='Principal Software Engineer'")
        store.save_secret(alice, "openrouter", "fake-openrouter-only", vault)
        job = dict(store.db.execute("SELECT * FROM jobs").fetchone())
        original_key = evaluation_key(job, settings)
        assert run_job(store, vault, alice, client)[0] == "complete"
        assert calls == ["/api/v1/chat/completions"]
        assert inbox(store, alice)[0]["criterion_values"]["engineering_role"] == "met"
        settings.reject_threshold = 1.0
        store.save_settings(alice, settings)
        assert evaluation_key(job, settings) == original_key
        assert run_job(store, vault, alice, client)[0] == "complete"
        assert calls == ["/api/v1/chat/completions"]  # Final result is reusable.
