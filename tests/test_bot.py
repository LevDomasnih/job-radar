"""Incoming commands use mocked Telegram and never make paid/provider calls."""
import asyncio
import json
import re
import sqlite3
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import bot
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault, digest
from job_radar.platform.run_execution import execute_run
from job_radar.platform.store import Store
from job_radar.web.app import create_app, login_destination
from test_dashboard import platform, sign_in

TOKEN = "mock-command-bot"
KEY = digest(TOKEN)
CLOCK = 2000000000
ORIGIN = "https://jobs.example.test"


def enable(store, vault, user, sender="123", token=TOKEN):
    settings = store.settings(user).model_copy(update={"telegram_commands_enabled": True, "telegram_chat": sender})
    store.save_settings(user, settings)
    store.save_secret(user, "telegram", token, vault)
    return settings


def sync(store, vault, clock=CLOCK):
    bot.synchronize(store, bot.enabled_accounts(store, vault), clock)
    with store.db:
        store.db.execute("UPDATE telegram_bot_state SET username='MockBot'")


def update(i=1, command="run", sender=123, clock=CLOCK):
    text = "/" + command
    return {"update_id": i, "message": {"date": clock, "from": {"id": sender, "is_bot": False}, "chat": {"id": sender, "type": "private"}, "text": text, "entities": [{"type": "bot_command", "offset": 0, "length": len(text)}]}}


def commands(store):
    return store.db.execute("SELECT * FROM telegram_command_updates ORDER BY update_id").fetchall()


def test_run_without_explicit_search_choice_returns_setup_link(platform):
    db, key, alice, _ = platform
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        with store.transaction():
            store.db.execute('UPDATE workspace_state SET search_initialized=0 WHERE user_id=?', (alice,))
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK)
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        reply = json.loads(commands(store)[0]['reply_json'])
        assert 'Choose your search first' in reply['text']
        assert reply['reply_markup']['inline_keyboard'][0][0]['url'] == ORIGIN+'/searches'


def test_run_is_atomic_durable_idempotent_and_preserves_preferences(platform):
    db, key, alice, _ = platform
    vault = Vault(key)
    with Store(db) as store:
        settings = enable(store, vault, alice)
        settings.telegram_chat, settings.telegram_command_user = "-999", "123"
        settings.telegram_enabled, settings.notify_quiet = False, False
        settings.run_budget, settings.max_jobs = .09, 3
        store.save_settings(alice, settings)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK)
    with Store(db) as store:
        bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK)
        run = store.db.execute("SELECT * FROM app_runs").fetchone()
        assert run["mode"] == "pipeline" and run["user_id"] == alice
        snapshot = Settings.model_validate_json(run["settings_json"])
        assert snapshot.telegram_chat == "123" and snapshot.telegram_enabled
        assert snapshot.max_jobs == 3 and snapshot.run_budget == .09
        assert store.settings(alice) == settings
        assert len(commands(store)) == 1
        assert store.db.execute("SELECT next_update FROM telegram_bot_state").fetchone()[0] == 2
        payload = json.loads(commands(store)[0]["reply_json"])
        assert payload["chat_id"] == "123" and payload["parse_mode"] == "HTML"
        assert payload["reply_markup"]["inline_keyboard"][0][0]["url"] == ORIGIN+"/overview"


def test_run_insert_and_offset_roll_back_if_reply_intent_fails(platform):
    db, key, alice, _ = platform
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        with store.db:
            store.db.execute("CREATE TRIGGER fail_intent BEFORE INSERT ON telegram_command_updates BEGIN SELECT RAISE(ABORT,'simulated disk failure'); END")
        with pytest.raises(sqlite3.IntegrityError):
            bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK)
        assert store.db.execute("SELECT count(*) FROM app_runs").fetchone()[0] == 0
        assert store.db.execute("SELECT next_update FROM telegram_bot_state").fetchone()[0] == 0


@pytest.mark.parametrize("change", [
    {"message": None}, {"edited_message": {}},
    {"message": {"chat": None}}, {"message": {"from": []}},
    {"message": {"chat": {"id": -999, "type": "group"}}},
    {"message": {"from": {"id": 456, "is_bot": False}}},
    {"message": {"from": {"id": 123, "is_bot": True}}},
    {"message": {"date": CLOCK-301}}, {"message": {"date": CLOCK-1}},
    {"message": {"date": CLOCK+10}}, {"message": {"forward_origin": {}}},
    {"message": {"via_bot": {}}}, {"message": {"text": "run"}},
    {"message": {"text": "/run argument"}}, {"message": {"text": "/run@OtherBot"}},
    {"message": {"entities": None}}, {"message": {"entities": []}},
])
def test_untrusted_stale_or_malformed_updates_are_ignored_and_acknowledged(platform, change):
    db, key, alice, _ = platform
    incoming = update()
    for k, value in change.items():
        if k == "edited_message":
            incoming[k] = incoming.pop("message")
        elif k == "message" and isinstance(value, dict):
            incoming[k].update(value)
        else:
            incoming[k] = value
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, incoming, ORIGIN, CLOCK)
        assert not commands(store)
        assert store.db.execute("SELECT count(*) FROM app_runs").fetchone()[0] == 0
        assert store.db.execute("SELECT next_update FROM telegram_bot_state").fetchone()[0] == 2


def test_cooldown_and_busy_runs_include_cancellation(platform):
    db, key, alice, _ = platform
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK)
        with store.db:
            store.db.execute("UPDATE app_runs SET status='cancel_requested'")
        bot.accept_update(store, vault, KEY, update(2), ORIGIN, CLOCK+1)
        assert "already active" in commands(store)[1]["reply_json"]
        with store.db:
            store.db.execute("UPDATE app_runs SET status='complete'")
        bot.accept_update(store, vault, KEY, update(3), ORIGIN, CLOCK+2)
        assert "one minute" in commands(store)[2]["reply_json"]
        bot.accept_update(store, vault, KEY, update(4, clock=CLOCK+61), ORIGIN, CLOCK+61)
        assert store.db.execute("SELECT count(*) FROM app_runs").fetchone()[0] == 2


def test_history_links_help_and_start_are_private_and_do_not_queue_work(platform):
    db, key, alice, bob = platform
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        other = store.enqueue(bob, "notify")
        own = []
        for i in range(7):
            own.append(store.enqueue(alice, "evaluate"))
            with store.db:
                store.db.execute("UPDATE app_runs SET status='complete',created_at=?,progress_json=? WHERE id=?", (f"2026-11-09T0{i}:00:00+00:00", json.dumps({"evaluated": i}), own[-1]))
        for i, name in enumerate(["history", "links", "help", "start", "unknown", "help@mockbot"], 1):
            bot.accept_update(store, vault, KEY, update(i, name), ORIGIN, CLOCK)
        history = json.loads(commands(store)[0]["reply_json"])
        assert other not in history["text"]
        assert all(f"{ORIGIN}/runs/{run_id}" in history["text"] for run_id in own[-5:])
        assert all(run_id not in history["text"] for run_id in own[:2])
        assert history["reply_markup"]["inline_keyboard"][0][0]["url"] == ORIGIN + "/overview"
        assert "00:00 UTC" not in history["text"] and "01:00 UTC" not in history["text"]
        assert "UTC" in history["text"] and "6 evaluated" in history["text"]
        links = json.loads(commands(store)[1]["reply_json"])
        assert {b["url"] for row in links["reply_markup"]["inline_keyboard"] for b in row} == {ORIGIN+path for path in ["/overview", "/", "/runs", "/connections", "/companies", "/tracking"]}
        assert all("/run" in json.loads(r["reply_json"])["text"] for r in commands(store)[2:])
        assert all(r["run_id"] is None for r in commands(store))


@pytest.mark.parametrize("change", ["disable", "deactivate", "rotate", "remove", "controller"])
def test_revocation_is_checked_before_accept_and_before_sending(platform, change):
    db, key, alice, _ = platform
    with Store(db) as store:
        vault = Vault(key)
        settings = enable(store, vault, alice)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(1, "help"), ORIGIN, CLOCK)
        if change == "disable":
            settings.telegram_commands_enabled = False
            store.save_settings(alice, settings)
        elif change == "deactivate":
            with store.db:
                store.db.execute("UPDATE users SET active=0 WHERE id=?", (alice,))
        elif change == "rotate":
            store.save_secret(alice, "telegram", "different-mock-token", vault)
        elif change == "remove":
            with store.db:
                store.db.execute("DELETE FROM user_secrets WHERE user_id=?", (alice,))
        else:
            settings.telegram_command_user = "456"
            store.save_settings(alice, settings)
        bot.accept_update(store, vault, KEY, update(2), ORIGIN, CLOCK)
        async def check():
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: pytest.fail("A revoked binding sent a reply"))) as client:
                await bot.send_replies(store, vault, KEY, TOKEN, client)
        asyncio.run(check())
        assert len(commands(store)) == 1 and commands(store)[0]["status"] == "failed"
        assert not store.db.execute("SELECT 1 FROM app_runs").fetchone()


def test_shared_bot_routes_distinct_users_and_rejects_ambiguous_binding(platform):
    db, key, alice, bob = platform
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        settings = enable(store, vault, bob, "456")
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(1, "run", 123), ORIGIN, CLOCK)
        bot.accept_update(store, vault, KEY, update(2, "run", 456), ORIGIN, CLOCK)
        assert [(r["user_id"], json.loads(r["reply_json"])["chat_id"]) for r in commands(store)] == [(alice, "123"), (bob, "456")]
        settings.telegram_chat = "123"
        store.save_settings(bob, settings)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(3, "help"), ORIGIN, CLOCK)
        assert len(commands(store)) == 2
        assert all(r[0] == "ambiguous_account" for r in store.db.execute("SELECT error FROM telegram_command_accounts"))


def test_group_destination_requires_private_controller_and_reenabling_skips_backlog(platform):
    db, key, alice, _ = platform
    with Store(db) as store:
        vault = Vault(key)
        settings = enable(store, vault, alice, "-999")
        sync(store, vault)
        assert not bot.enabled_accounts(store, vault)
        settings.telegram_command_user = "123"
        store.save_settings(alice, settings)
        sync(store, vault)
        settings.telegram_commands_enabled = False
        store.save_settings(alice, settings)
        sync(store, vault)
        settings.telegram_commands_enabled = True
        store.save_settings(alice, settings)
        sync(store, vault, CLOCK+10)
        bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK+10)
        assert not commands(store)


def test_poll_initialization_menu_cursor_and_durable_reply(platform):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        method = request.url.path.rsplit("/", 1)[1]
        payload = json.loads(request.content)
        calls.append((method, payload))
        result = {"getWebhookInfo": {"url": ""}, "getMe": {"id": 789, "username": "MockBot"}, "setMyCommands": True, "getUpdates": [update(9, "links"), update(8, "help")], "sendMessage": {"message_id": 99}}[method]
        return httpx.Response(200, json={"ok": True, "result": result})
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        async def check():
            async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
                await bot.poll_bot(store, vault, KEY, TOKEN, client, ORIGIN, CLOCK)
                await bot.poll_bot(store, vault, KEY, TOKEN, client, ORIGIN, CLOCK)
        asyncio.run(check())
        assert len(commands(store)) == 2 and all(r["status"] == "sent" for r in commands(store))
        assert len([c for c in calls if c[0] == "setMyCommands"]) == 1
        assert [c[1]["offset"] for c in calls if c[0] == "getUpdates"] == [0, 10]
        menu = next(c[1] for c in calls if c[0] == "setMyCommands")
        assert [c["command"] for c in menu["commands"]] == ["run", "track", "cancel", "links", "history", "settings", "help"]
        assert menu["scope"] == {"type": "all_private_chats"}


@pytest.mark.parametrize("failure", ["timeout", "invalid", "denied"])
def test_ambiguous_replies_are_not_replayed_and_run_is_retained(platform, failure):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        calls.append(True)
        if failure == "timeout":
            raise httpx.ReadTimeout("secret-must-not-escape", request=request)
        if failure == "invalid":
            return httpx.Response(200, json={"ok": True, "result": {"message_id": None}})
        return httpx.Response(403, text="secret-must-not-escape")
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK)
        async def check():
            async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
                await bot.send_replies(store, vault, KEY, TOKEN, client)
                await bot.send_replies(store, vault, KEY, TOKEN, client)
        asyncio.run(check())
        assert len(calls) == 1 and commands(store)[0]["status"] == "uncertain"
        assert store.db.execute("SELECT status FROM app_runs").fetchone()[0] == "queued"


@pytest.mark.parametrize("failure,expected", [("webhook", "webhook_active"), ("conflict", "polling_conflict"), ("network", "network_or_response_error")])
def test_poll_failure_preserves_webhook_and_records_safe_backoff(platform, failure, expected):
    db, key, alice, _ = platform
    calls = []
    def transport(request):
        method = request.url.path.rsplit("/", 1)[1]
        calls.append(method)
        if failure == "webhook":
            return httpx.Response(200, json={"ok": True, "result": {"url": "https://private-webhook.example"}})
        if failure == "conflict":
            return httpx.Response(409, text="sensitive response")
        raise httpx.ConnectError("sensitive-token-url", request=request)
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        async def check():
            async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
                await bot.poll_bot(store, vault, KEY, TOKEN, client, ORIGIN, time.time())
                await bot.poll_bot(store, vault, KEY, TOKEN, client, ORIGIN, time.time())
        asyncio.run(check())
        state = store.db.execute("SELECT * FROM telegram_bot_state").fetchone()
        assert state["error"] == expected and state["next_attempt"] > time.time()
        assert calls == ["getWebhookInfo"]  # no webhook deletion, retry or initialization


def test_command_pipeline_uses_normal_worker_and_sends_quiet_digest(platform, monkeypatch):
    db, key, alice, _ = platform
    from job_radar.platform import run_execution as service
    monkeypatch.setattr(service.discovery, "collect", lambda *a, **k: [])
    sent = []
    def transport(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})
    with Store(db) as store:
        vault = Vault(key)
        settings = enable(store, vault, alice)
        settings.screening, settings.summaries, settings.notification_min = "rules", False, 10
        settings.telegram_enabled, settings.notify_quiet = False, False
        store.save_settings(alice, settings)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(), ORIGIN, CLOCK)
        run = store.claim()
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            assert execute_run(store, vault, run, telegram_client=client) == "complete"
        assert len(sent) == 1 and sent[0]["chat_id"] == "123"
        assert sent[0]["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("/overview")
        assert not store.settings(alice).telegram_enabled and not store.settings(alice).notify_quiet
        assert not store.db.execute("SELECT 1 FROM usage_ledger").fetchone()


def test_listener_stops_during_network_wait_and_marks_inflight_reply_uncertain(platform, monkeypatch):
    db, key, alice, _ = platform
    vault = Vault(key)
    started, cancelled = threading.Event(), threading.Event()
    with Store(db) as store:
        enable(store, vault, alice)
        sync(store, vault)
        bot.accept_update(store, vault, KEY, update(1, "help"), ORIGIN, CLOCK)
        with store.db:
            store.db.execute("UPDATE telegram_command_updates SET status='sending'")
    async def blocked_poll(*args, **kwargs):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
    monkeypatch.setattr(bot, "poll_bot", blocked_poll)
    with bot.command_listener(db, key):
        assert started.wait(5)
    assert cancelled.is_set()
    assert not any(t.name == "telegram-commands" and t.is_alive() for t in threading.enumerate())
    with Store(db) as store:
        assert commands(store)[0]["status"] == "uncertain"


def test_command_settings_are_account_owned_and_links_survive_login(platform):
    db, key, alice, bob = platform
    with Store(db) as store:
        store.save_secret(alice, "telegram", TOKEN, Vault(key))
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        response = client.post("/connections", data={"csrf": csrf, "screening": "rules", "telegram_chat": "-999", "telegram_command_user": "123", "telegram_commands_enabled": "on"})
        assert response.status_code == 200 and "Waiting for the web listener" in response.text
        with Store(db) as store:
            assert store.settings(alice).telegram_commands_enabled
            assert store.settings(alice).telegram_command_user == "123"
            assert not store.settings(bob).telegram_commands_enabled
        assert client.post("/connections", data={"csrf": csrf, "screening": "rules", "telegram_command_user": "-123"}).status_code == 400
    with TestClient(create_app(db, key)) as client:
        response = client.get("/connections")
        csrf = re.search(r'name="csrf" value="([^"]+)"', response.text)[1]
        response = client.post("/login", data={"csrf": csrf, "email": "alice@example.test", "password": "a-long-test-password-only", "next": "/connections"})
        assert response.url.path == "/connections"
    assert all(login_destination(path) == path for path in ["/runs", "/preferences", "/connections"])
    assert all(login_destination(path) == "/" for path in ["/connections?next=//evil", "/connections/", "/connections\n"])


def test_fresh_command_arriving_during_long_poll_is_accepted(platform, monkeypatch):
    db, key, alice, _ = platform
    clock = [CLOCK]
    monkeypatch.setattr(bot.time, "time", lambda: clock[0])
    def transport(request):
        method = request.url.path.rsplit("/", 1)[1]
        if method == "getUpdates":
            clock[0] += 5
            result = [update(1, "help", clock=CLOCK+4)]
        else:
            result = {"getWebhookInfo": {"url": ""}, "getMe": {"id": 789, "username": "MockBot"}, "setMyCommands": True, "sendMessage": {"message_id": 1}}[method]
        return httpx.Response(200, json={"ok": True, "result": result})
    with Store(db) as store:
        vault = Vault(key)
        enable(store, vault, alice)
        sync(store, vault)
        async def check():
            async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
                await bot.poll_bot(store, vault, KEY, TOKEN, client, ORIGIN)
        asyncio.run(check())
        assert len(commands(store)) == 1 and commands(store)[0]["status"] == "sent"


def test_shutdown_waits_for_sqlite_contention_before_leaving_listener_scope(platform, monkeypatch):
    """A synchronous SQLite wait must never let the listener outlive its owner."""
    db, key, *_ = platform
    Vault(key)
    locked, release, attempted = threading.Event(), threading.Event(), threading.Event()
    def hold_database():
        with Store(db) as writer:
            with writer.db:
                writer.db.execute("BEGIN IMMEDIATE")
                locked.set()
                release.wait(10)
    locker = threading.Thread(target=hold_database)
    locker.start()
    assert locked.wait(5)
    original_store, original_join = bot.Store, threading.Thread.join
    waits = []
    def blocked_store(path):
        attempted.set()
        return original_store(path)
    def join(thread, timeout=None):
        if thread.name == "telegram-commands":
            waits.append(timeout)
            # Release a real competing transaction only once shutdown is waiting.
            release.set()
        return original_join(thread, timeout)
    monkeypatch.setattr(bot, "Store", blocked_store)
    monkeypatch.setattr(threading.Thread, "join", join)
    try:
        with bot.command_listener(db, key):
            assert attempted.wait(5)
            assert locked.is_set() and not release.is_set()
        assert waits == [None]
        assert not any(t.name == "telegram-commands" and t.is_alive() for t in threading.enumerate())
    finally:
        release.set()
        locker.join(5)


def test_listener_has_exclusive_ownership_and_releases_lock_after_shutdown(platform, monkeypatch):
    db, key, *_ = platform
    started = threading.Event()
    async def blocked(*args):
        started.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(bot, "listen", blocked)
    with bot.command_listener(db, key):
        assert started.wait(5)
        with pytest.raises(ValueError, match="already owns"):
            with bot.command_listener(db, key):
                pytest.fail("Second listener acquired the same database")
    started.clear()
    with bot.command_listener(db, key):
        assert started.wait(5)


def test_serve_owns_listener_for_exactly_the_server_lifetime(platform, monkeypatch):
    from job_radar.cli import main
    import uvicorn
    db, key, *_ = platform
    started = threading.Event()
    async def blocked(*args):
        started.set()
        await asyncio.Event().wait()
    def serve(app, **kwargs):
        assert started.wait(5)
        assert str(app.state.db_path) == str(db)
        with pytest.raises(ValueError, match="already owns"):
            with bot.command_listener(db, key):
                pytest.fail("Serving process did not own the listener")
    monkeypatch.setattr(bot, "listen", blocked)
    monkeypatch.setattr(uvicorn, "run", serve)
    assert main(["--db", str(db), "--master-key-file", str(key), "serve"]) == 0
    assert not any(t.name == "telegram-commands" and t.is_alive() for t in threading.enumerate())
