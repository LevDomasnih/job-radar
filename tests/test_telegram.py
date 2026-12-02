import json
import re
from html.parser import HTMLParser

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform.evaluation import evaluation_key
from job_radar.platform.models import Assessment, Finding
from job_radar.platform.security import Vault
from job_radar.platform.run_execution import execute_run
from job_radar.platform.notifications import notify, send_delivery
from job_radar.platform.results import record_result, save_evaluation
from job_radar.platform.store import Store
from job_radar.platform.telegram import digest_messages, http_url, run_url, units
from job_radar.web.app import create_app, login_destination
from test_dashboard import platform, run_job, sign_in


RUN = "12345678-1234-1234-1234-123456789abc"
URL = "https://jobs.example.test/runs/" + RUN


class ParsedHTML(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.stack, self.text = [], []
        self.feed(text)
        assert not self.stack

    def handle_starttag(self, tag, attrs):
        assert tag in {"b", "i", "a"}
        self.stack.append(tag)
        if tag == "a":
            assert http_url(dict(attrs)["href"])

    def handle_endtag(self, tag):
        assert self.stack.pop() == tag

    def handle_data(self, data):
        self.text.append(data)


def sample_job(i=1, summary="Build reliable distributed systems. Own the SDK and mentor engineers."):
    return {"id": i, "signature": str(i), "title": "Staff Python Engineer | Germany | Remote", "company": "Example & Co",
            "url": 'https://example.test/jobs?a=1&b=2', "summary": summary, "work_mode": "remote", "match": 7.5, "review": False,
            "ranking": {"provisional": True, "components": [{"id": "technical_fit", "name": "Technical fit", "value": 8}], "coverage": .5, "unmet": [], "unknown": []}}


def render(jobs, **kwargs):
    return digest_messages(jobs, url=URL, status="complete", progress={}, mode="notify", created_at="2026-11-09T07:15:00+00:00", **kwargs)


def test_digest_has_full_summary_escaped_formatting_and_specific_run_links():
    summary = "Own <critical> systems & SDKs. " * 12 + "This final sentence must be preserved."
    job = sample_job(summary=summary)
    job["title"] = '<b>Untrusted title</b> & "quotes"'
    messages = render([job])
    assert len(messages) == 1
    message = messages[0]
    plain = "".join(ParsedHTML(message["text"]).text)
    assert summary in plain and job["title"] in plain
    assert "<b><b>Untrusted" not in message["text"]
    assert 'href="https://example.test/jobs?a=1&amp;b=2"' in message["text"]
    assert "https://jobs.example.test/jobs/1" in message["text"]
    assert "/runs/" not in message["text"]
    assert message["reply_markup"]["inline_keyboard"][0][0]["url"] == "https://jobs.example.test/overview"
    assert message["parse_mode"] == "HTML" and "AI match" in plain and "Provisional" not in plain and "evidence coverage" not in plain
    assert "0 evaluated" not in plain and "Digest complete" in plain
    assert "Based on unverified posting claims." not in plain


def test_long_unicode_digests_keep_all_text_and_checkpoint_jobs_only_at_the_end():
    # Oversized titles and non-BMP summaries exercise splitting inside any segment.
    jobs = [sample_job(i, ("🧑‍💻 Own platforms & APIs. " * 110) + f"END-{i}") for i in range(1, 6)]
    jobs[0]["title"] = "🛰" * 2500
    messages = render(jobs)
    assert len(messages) > 5
    all_text = []
    completions = []
    for message in messages:
        plain = "".join(ParsedHTML(message["text"]).text)
        assert units(plain) <= 4096
        all_text.append(plain)
        for job in message["jobs"]:
            assert f"END-{job['id']}" in "".join(all_text)
            completions.append(job["id"])
        assert message["reply_markup"]["inline_keyboard"][0][0]["url"] == "https://jobs.example.test/overview"
    assert completions == [1, 2, 3, 4, 5]
    assert sum(text.count("Own platforms & APIs.") for text in all_text) == 550
    assert "Part 1 of" in all_text[0]


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://user:password@example.test", "https://example.test:bad", "https://example.test/\npath", "//example.test", None])
def test_invalid_or_credential_bearing_urls_are_not_linked(url):
    assert http_url(url) is None


@pytest.mark.parametrize("url", ["https://example.test/path", "https://example.test?token=x", "https://user:secret@example.test"])
def test_dashboard_origin_is_explicit_and_has_no_path_or_credentials(url):
    with pytest.raises(ValueError):
        run_url(url, RUN)


def seed(store, owner, summary="Complete review summary."):
    settings = store.settings(owner)
    assessment = Assessment(findings=[Finding(criterion_id=c.id, value="met" if c.kind == "requirement" else 9 if c.kind == "rating" else c.options[0], confidence=.99) for c in settings.criteria], summary=summary)
    for row in store.db.execute("SELECT * FROM jobs").fetchall():
        job = dict(row)
        save_evaluation(store, owner, job, evaluation_key(job, settings), assessment, settings)
    return settings, assessment


def test_multipart_retry_resumes_checkpoint_and_does_not_start_another_digest(platform, row):
    db, key, alice, bob = platform
    vault = Vault(key)
    calls = []
    def transport(request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 2:
            raise httpx.ReadTimeout("uncertain", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(calls)}})
    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as client:
        store.upsert(dict(row, public_slug="second-job"), "S01")
        store.db.commit()
        settings, _ = seed(store, alice, "Own systems and improve reliability. " * 75)
        settings.telegram_enabled = True
        settings.telegram_chat = "123456"
        store.save_settings(alice, settings)
        store.save_secret(alice, "telegram", "mock-bot-token", vault)
        original = store.enqueue(alice, "notify")
        assert execute_run(store, vault, store.claim(), telegram_client=client) == "partial"
        delivery = dict(store.db.execute("SELECT * FROM deliveries").fetchone())
        assert delivery["status"] == "uncertain" and len(calls) == 2
        assert json.loads(delivery["payload_json"])["sent_count"] == 1
        assert store.db.execute("SELECT count(*) FROM notified_jobs").fetchone()[0] == 1
        assert len(store.run_results(alice, original)) == 2
        assert store.run_results(bob, original) == []
        notify(store, vault, alice, original, settings, {}, "complete", client)
        assert len(calls) == 2  # A repeated call never replays an uncertain page.
        with TestClient(create_app(db, key)) as web:
            csrf = sign_in(web)
            assert web.post(f"/deliveries/{delivery['id']}/retry", data={"csrf": csrf}).status_code == 400
            assert web.post(f"/deliveries/{delivery['id']}/retry", data={"csrf": csrf, "accept_duplicate": "on"}).status_code == 200
        retry = store.claim()
        assert retry["retry_delivery_id"] == delivery["id"]
        assert execute_run(store, vault, retry, telegram_client=client) == "complete"
        assert len(calls) == 3 and calls[1] == calls[2]
        assert store.db.execute("SELECT count(*) FROM notified_jobs").fetchone()[0] == 2
        assert store.db.execute("SELECT count(*) FROM deliveries").fetchone()[0] == 1
        assert store.db.execute("SELECT count(*) FROM usage_ledger").fetchone()[0] == 0


def test_cached_runs_keep_their_own_snapshots_after_reweighting_and_other_user_login(platform):
    db, key, alice, bob = platform
    with Store(db) as store:
        settings, assessment = seed(store, alice)
        original = store.enqueue(alice, "evaluate")
        assert execute_run(store, Vault(key), store.claim()) == "complete"
        results = store.run_results(alice, original)
        assert len(results) == 1 and not results[0]["pending"]
        settings.criteria[2].weight = 88
        store.save_settings(alice, settings)
        changed = assessment.model_copy(update={"summary": "A different assessment after the original run."})
        job = dict(store.db.execute("SELECT * FROM jobs").fetchone())
        save_evaluation(store, alice, job, evaluation_key(job, settings), changed, settings)
        assert store.run_results(alice, original) == results
        with pytest.raises(ValueError):
            store.save_run_result(bob, original, job["id"], results[0])
    with TestClient(create_app(db, key)) as web:
        target = f"/runs/{original}?job=1"
        response = web.get(target)
        assert response.url.path == "/login" and "next=" in str(response.url)
        csrf = re.search(r'name="csrf" value="([^"]+)"', response.text)[1]
        response = web.post("/login", data={"email": "alice@example.test", "password": "a-long-test-password-only", "csrf": csrf, "next": target})
        assert response.status_code == 200 and response.url.path == f"/runs/{original}"
        assert response.url.fragment == "job-1"
        assert "Complete review summary." in response.text
        assert "A different assessment after" not in response.text
    with TestClient(create_app(db, key)) as web:
        sign_in(web, "bob@example.test")
        assert web.get(f"/runs/{original}").status_code == 404


@pytest.mark.parametrize("target", ["//evil.test", "https://evil.test", "/\\evil.test", "/%2f%2fevil.test", "/runs/../account", "/runs/" + RUN + "?next=https://evil.test", "/runs/" + RUN + "\n"])
def test_login_return_rejects_open_redirects(target):
    assert login_destination(target) == "/"


def test_legacy_plain_text_delivery_still_sends_without_enabling_html(platform):
    db, key, alice, _ = platform
    vault = Vault(key)
    with Store(db) as store:
        run = store.enqueue(alice, "notify")
        store.save_secret(alice, "telegram", "mock-bot-token", vault)
        payload = {"text": "Legacy <literal> content", "jobs": [], "chat_id": "123456"}
        with store.db:
            store.db.execute("INSERT INTO deliveries (user_id,run_id,fingerprint,payload_json,created_at,updated_at) VALUES (?,?,?,?,?,?)", (alice, run, "legacy", json.dumps(payload), "now", "now"))
        def transport(request):
            assert json.loads(request.content)["text"] == payload["text"]
            assert "parse_mode" not in json.loads(request.content)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            send_delivery(store, vault, dict(store.db.execute("SELECT * FROM deliveries").fetchone()), client)
        assert store.db.execute("SELECT status FROM deliveries").fetchone()[0] == "sent"


@pytest.mark.parametrize("code,expected", [(403, "failed"), (503, "uncertain")])
def test_delivery_errors_stop_without_retry_and_are_visible_on_the_run(platform, code, expected):
    db, key, alice, _ = platform
    with Store(db) as store:
        settings, _ = seed(store, alice)
        settings.telegram_enabled, settings.telegram_chat = True, "123456"
        store.save_settings(alice, settings)
        store.save_secret(alice, "telegram", "mock-bot-token", Vault(key))
        run = store.enqueue(alice, "notify")
        calls = []
        def transport(request):
            calls.append(request)
            return httpx.Response(code, json={"ok": False, "error_code": code})
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, Vault(key), store.claim(), telegram_client=client) == "partial"
        assert len(calls) == 1
        assert store.db.execute("SELECT status FROM deliveries").fetchone()[0] == expected
        assert store.db.execute("SELECT count(*) FROM notified_jobs").fetchone()[0] == 0
    with TestClient(create_app(db, key)) as web:
        sign_in(web)
        page = web.get(f"/runs/{run}")
        assert page.status_code == 200 and "0 of 1 message accepted" in page.text


def test_run_job_deep_link_selects_the_page_containing_that_job(platform, row):
    db, key, alice, _ = platform
    with Store(db) as store:
        for i in range(26):
            store.upsert(dict(row, public_slug=f"many-jobs-{i}"), "S01")
        store.db.commit()
        settings, assessment = seed(store, alice)
        run = store.enqueue(alice, "evaluate")
        jobs = [dict(r) for r in store.db.execute("SELECT * FROM jobs")]
        for job in jobs:
            record_result(store, alice, run, job, assessment, settings)
        target = jobs[-1]["id"]
    with TestClient(create_app(db, key)) as web:
        sign_in(web)
        assert f'id="job-{target}"' not in web.get(f"/runs/{run}").text
        page = web.get(f"/runs/{run}?job={target}")
        assert f'id="job-{target}"' in page.text and "Page 2 of 2" in page.text


def test_old_run_with_retired_settings_still_has_an_honest_empty_history_page(platform):
    db, key, alice, _ = platform
    with Store(db) as store, store.db:
        run = store.enqueue(alice, "evaluate")
        store.db.execute("UPDATE app_runs SET settings_json=?,status='complete' WHERE id=?", (json.dumps({"screening": "gemini", "ai_provider": "direct"}), run))
    with TestClient(create_app(db, key)) as web:
        sign_in(web)
        page = web.get(f"/runs/{run}")
        assert page.status_code == 200 and "No saved assessments for this run" in page.text


def test_cancelling_a_multipart_digest_stops_before_the_next_message(platform, row):
    db, key, alice, _ = platform
    with Store(db) as store:
        store.upsert(dict(row, public_slug="another-job"), "S01")
        store.db.commit()
        settings, _ = seed(store, alice, "Own systems and improve reliability. " * 75)
        settings.telegram_enabled, settings.telegram_chat = True, "123456"
        store.save_settings(alice, settings)
        store.save_secret(alice, "telegram", "mock-bot-token", Vault(key))
        run = store.enqueue(alice, "notify")
        calls = []
        def transport(request):
            calls.append(request)
            with store.db:
                store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE id=?", (run,))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, Vault(key), store.claim(), telegram_client=client) == "cancelled"
        delivery = store.db.execute("SELECT * FROM deliveries").fetchone()
        assert len(calls) == 1 and delivery["status"] == "queued"
        assert json.loads(delivery["payload_json"])["sent_count"] == 1


def test_scheduled_zero_match_telegram_run_stays_silent_while_manual_run_replies(platform):
    from job_radar.platform.notifications import notify
    db, key, alice, _ = platform
    with Store(db) as store:
        settings = store.settings(alice)
        settings.telegram_enabled, settings.telegram_chat = True, "123456"
        store.save_settings(alice, settings)
        store.save_secret(alice, "telegram", "mock-bot-token", Vault(key))
        scheduled_run = store.enqueue(alice, "pipeline")
        with store.transaction():
            store.db.execute("INSERT INTO pipeline_schedules(user_id,enabled,interval_days,interval_value,interval_unit,last_run_id,updated_at) VALUES (?,1,1,1,'days',?,'now')", (alice, scheduled_run))
        sent = []
        transport = httpx.MockTransport(lambda req: sent.append(req) or httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent)}}))
        with httpx.Client(transport=transport) as client:
            assert notify(store, Vault(key), alice, scheduled_run, settings, {}, "complete", client=client) is None
            assert len(sent) == 0
            with store.transaction():
                store.db.execute("UPDATE app_runs SET status='complete' WHERE id=?", (scheduled_run,))
            manual_run = store.enqueue(alice, "pipeline")
            delivery = notify(store, Vault(key), alice, manual_run, settings, {}, "complete", client=client)
            assert delivery is not None and delivery["status"] == "sent" and len(sent) == 1
            assert "No new matches." in json.loads(sent[0].content)["text"]

