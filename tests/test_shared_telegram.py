"""Tests for admin-managed shared Telegram bot, branding/icon API, multi-tenant safety, and BYO fallback."""
import json
import re
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform import admin_notifications, bot, shared_telegram
from job_radar.platform.notifications import send_delivery
from job_radar.platform.security import Vault, digest
from job_radar.platform.store import Store
from job_radar.storage.repository import now
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in

SHARED_TOKEN = "123456789:SharedBotTokenValue_0123456789abcdef"
ROTATED_TOKEN = "123456789:RotatedBotTokenValue_fedcba987654321"
OTHER_SHARED_TOKEN = "987654321:DifferentBotTokenVal_0123456789abcdef"
CUSTOM_TOKEN = "555555555:PersonalBotTokenValu_0123456789abcdef"
ORIGIN = "https://jobs.example.test"
CLOCK = 2000000000


def _csrf(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match, "Missing CSRF token in HTML"
    return match.group(1)


def _mock_telegram_transport(bot_registry: dict, calls: list):
    """Mock Telegram Bot API supporting getMe, profile/photo methods, and error simulation."""
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        match = re.fullmatch(r"/bot([^/]+)/([^/]+)", path)
        assert match, f"Unexpected Telegram path: {path}"
        token, method = match.group(1), match.group(2)
        body_bytes = request.read()
        calls.append({"token": token, "method": method, "content_type": request.headers.get("content-type", ""), "body": body_bytes})
        info = bot_registry.get(token)
        if not info:
            return httpx.Response(401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": info["id"], "is_bot": True, "username": info["username"]}})
        if method == "getWebhookInfo":
            return httpx.Response(200, json={"ok": True, "result": {"url": info.get("webhook", "")}})
        if method == "getMyName":
            return httpx.Response(200, json={"ok": True, "result": {"name": info.get("name", "")}})
        if method == "getMyShortDescription":
            return httpx.Response(200, json={"ok": True, "result": {"short_description": info.get("short_description", "")}})
        if method == "getMyDescription":
            return httpx.Response(200, json={"ok": True, "result": {"description": info.get("description", "")}})
        if method in {"setMyName", "setMyShortDescription", "setMyDescription"}:
            payload = json.loads(body_bytes.decode("utf-8"))
            for key in ("name", "short_description", "description"):
                if key in payload:
                    info[key] = payload[key]
            return httpx.Response(200, json={"ok": True, "result": True})
        if method == "setMyProfilePhoto":
            if b"attach://bot_icon" not in body_bytes or b"\xff\xd8" not in body_bytes:
                return httpx.Response(400, json={"ok": False, "error_code": 400, "description": "Bad photo"})
            info["photo_set"] = True
            return httpx.Response(200, json={"ok": True, "result": True})
        if method == "removeMyProfilePhoto":
            info["photo_set"] = False
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(404, json={"ok": False})

    return httpx.MockTransport(handler)


def _start_update(update_id: int, sender_id: int, code: str, clock: int = CLOCK):
    text = f"/start {code}"
    return {
        "update_id": update_id,
        "message": {
            "date": clock,
            "from": {"id": sender_id, "is_bot": False},
            "chat": {"id": sender_id, "type": "private"},
            "text": text,
            "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
        },
    }


def _cmd_update(update_id: int, sender_id: int, command: str = "links", clock: int = CLOCK):
    text = "/" + command
    return {
        "update_id": update_id,
        "message": {
            "date": clock,
            "from": {"id": sender_id, "is_bot": False},
            "chat": {"id": sender_id, "type": "private"},
            "text": text,
            "entities": [{"type": "bot_command", "offset": 0, "length": len(text)}],
        },
    }


def test_app_secret_vault_isolation_and_missing_master_key_guard(tmp_path):
    key_file = tmp_path / "master.key"
    db_file = tmp_path / "app.sqlite3"
    vault = Vault(key_file)
    app_ct = vault.encrypt_app(shared_telegram.SECRET_KIND, SHARED_TOKEN)
    assert vault.decrypt_app(shared_telegram.SECRET_KIND, app_ct) == SHARED_TOKEN

    # User secrets and app secrets can never decrypt each other's ciphertexts.
    with pytest.raises(ValueError):
        vault.decrypt("__app__", "telegram", app_ct)
    with pytest.raises(ValueError):
        vault.encrypt("__app__", "telegram", SHARED_TOKEN)
    user_ct = vault.encrypt("user-1", "telegram", CUSTOM_TOKEN)
    with pytest.raises(ValueError):
        vault.decrypt_app(shared_telegram.SECRET_KIND, user_ct)

    with Store(db_file) as store:
        store.save_app_secret(shared_telegram.SECRET_KIND, SHARED_TOKEN, vault)
    key_file.unlink()
    with pytest.raises(ValueError, match="Master key is missing"):
        create_app(db_file, key_file)


def test_default_icon_and_jpeg_validation():
    raw = shared_telegram.default_icon_bytes()
    width, height = shared_telegram.validate_jpeg_icon(raw)
    assert (width, height) == (640, 640)

    with pytest.raises(ValueError):
        shared_telegram.validate_jpeg_icon(b"")
    with pytest.raises(ValueError):
        shared_telegram.validate_jpeg_icon(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    with pytest.raises(ValueError):
        shared_telegram.validate_jpeg_icon(b"\xff\xd8\xff\xe0" + b"0" * 40)
    with pytest.raises(ValueError):
        shared_telegram.validate_jpeg_icon(raw + b"0" * (shared_telegram.MAX_ICON_BYTES + 1))


def test_admin_telegram_bot_lifecycle_branding_and_icon_controls(platform):
    db, key, alice, bob = platform
    registry = {SHARED_TOKEN: {"id": 123456789, "username": "SharedRadarBot"}}
    calls = []
    app = create_app(db, key)
    app.state.connection_transport = _mock_telegram_transport(registry, calls)

    # Non-admin (bob) cannot view or mutate admin Telegram bot routes.
    with TestClient(app) as bob_client:
        sign_in(bob_client, "bob@example.test")
        assert bob_client.get("/admin?view=telegram").status_code == 403
        assert bob_client.get("/admin/telegram-bot/icon").status_code == 403

    with TestClient(app) as admin_client:
        sign_in(admin_client, "alice@example.test")
        page = admin_client.get("/admin?view=telegram")
        assert page.status_code == 200
        assert "Not configured" in page.text
        csrf = _csrf(page.text)

        # Invalid token is rejected and not saved.
        bad = admin_client.post("/admin/telegram-bot/token", data={"csrf": csrf, "action": "save", "token": "111:invalid_token_value_1234567890", "apply_defaults": "on"})
        assert bad.status_code == 400
        with Store(db) as store:
            assert not shared_telegram.is_configured(store)

        # Save valid token with defaults applied (default Job Radar black-circle icon + description).
        saved = admin_client.post(
            "/admin/telegram-bot/token",
            data={"csrf": csrf, "action": "save", "token": SHARED_TOKEN, "apply_defaults": "on"},
            follow_redirects=False,
        )
        assert saved.status_code == 303
        assert saved.headers["location"] == "/admin?view=telegram&saved=1"
        methods = [c["method"] for c in calls]
        assert "setMyProfilePhoto" in methods
        assert "setMyName" in methods
        assert "setMyShortDescription" in methods
        assert "setMyDescription" in methods
        assert registry[SHARED_TOKEN]["photo_set"] is True
        assert registry[SHARED_TOKEN]["name"] == shared_telegram.DEFAULT_BOT_NAME

        # Token is write-only: never echoed in rendered HTML.
        after = admin_client.get("/admin?view=telegram")
        assert after.status_code == 200
        assert "@SharedRadarBot" in after.text
        assert SHARED_TOKEN not in after.text
        assert "Default Job Radar icon" in after.text

        # Icon endpoint serves default black-circle JPEG.
        icon_resp = admin_client.get("/admin/telegram-bot/icon")
        assert icon_resp.status_code == 200
        assert icon_resp.headers["content-type"] == "image/jpeg"
        assert icon_resp.content == shared_telegram.default_icon_bytes()

        # Admin edits name & descriptions from website.
        csrf = _csrf(after.text)
        upd = admin_client.post(
            "/admin/telegram-bot/profile",
            data={
                "csrf": csrf,
                "action": "save",
                "name": "Acme Job Radar",
                "short_description": "Private job alerts for Acme.",
                "description": "Open Job Radar Connectors to link your private chat.",
            },
            follow_redirects=False,
        )
        assert upd.status_code == 303
        assert registry[SHARED_TOKEN]["name"] == "Acme Job Radar"
        assert registry[SHARED_TOKEN]["short_description"] == "Private job alerts for Acme."

        # Length validation rejects >64-char display name.
        too_long = admin_client.post(
            "/admin/telegram-bot/profile",
            data={"csrf": csrf, "action": "save", "name": "A" * 65, "short_description": "", "description": ""},
        )
        assert too_long.status_code == 400

        # Invalid custom upload (non-JPEG) rejected cleanly.
        bad_icon = admin_client.post(
            "/admin/telegram-bot/icon",
            data={"csrf": csrf, "action": "upload"},
            files={"icon_file": ("not-a-jpg.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")},
        )
        assert bad_icon.status_code == 400

        # Valid custom JPEG upload succeeds and updates preview.
        custom_jpg = shared_telegram.default_icon_bytes()
        good_icon = admin_client.post(
            "/admin/telegram-bot/icon",
            data={"csrf": csrf, "action": "upload"},
            files={"icon_file": ("custom.jpg", custom_jpg, "image/jpeg")},
            follow_redirects=False,
        )
        assert good_icon.status_code == 303
        with Store(db) as store:
            assert shared_telegram.get_meta(store)["icon_source"] == "custom"

        # Remove icon calls removeMyProfilePhoto and returns 404 on icon preview endpoint.
        rm_icon = admin_client.post(
            "/admin/telegram-bot/icon",
            data={"csrf": csrf, "action": "remove"},
            follow_redirects=False,
        )
        assert rm_icon.status_code == 303
        assert registry[SHARED_TOKEN]["photo_set"] is False
        assert admin_client.get("/admin/telegram-bot/icon").status_code == 404

        # One-click reapply default Job Radar icon.
        reapply = admin_client.post(
            "/admin/telegram-bot/icon",
            data={"csrf": csrf, "action": "default"},
            follow_redirects=False,
        )
        assert reapply.status_code == 303
        assert registry[SHARED_TOKEN]["photo_set"] is True
        assert admin_client.get("/admin/telegram-bot/icon").status_code == 200

        # Check & sync works.
        chk = admin_client.post("/admin/telegram-bot/check", data={"csrf": csrf}, follow_redirects=False)
        assert chk.status_code == 303

        # Audit records exist for admin actions.
        with Store(db) as store:
            actions = {r["action"] for r in store.db.execute("SELECT action FROM admin_operation_events").fetchall()}
            assert {"shared_telegram_bot_save", "shared_telegram_bot_profile", "shared_telegram_bot_icon"} <= actions


@pytest.mark.parametrize('mode', ['managed', 'custom'])
def test_link_status_is_owner_scoped_read_only_and_requires_new_start(platform, mode):
    db, key, alice, bob = platform
    vault = Vault(key)
    token = SHARED_TOKEN if mode == 'managed' else CUSTOM_TOKEN
    username = 'SharedRadarBot' if mode == 'managed' else 'BobOwnBot'
    app = create_app(db, key)
    calls = []
    app.state.connection_transport = _mock_telegram_transport({token: {'id': 123456789, 'username': username}}, calls)
    with Store(db) as store:
        if mode == 'managed':
            shared_telegram.apply_token_change(store, vault, alice, token,
                {'status': 'valid', 'username': username, 'bot_id': 123456789}, icon_source='default')
        else:
            store.save_secret(alice, 'telegram', token, vault)
    with TestClient(app) as client, TestClient(app) as other:
        assert client.get('/connections/telegram/link-status', follow_redirects=False).status_code == 401
        csrf = sign_in(client)
        sign_in(other, 'bob@example.test')

        def link():
            result = client.post('/connections/telegram/link', data={'csrf': csrf})
            assert result.status_code == 200
            code = re.search(r'https://t.me/[^?]+\?start=([A-Za-z0-9_-]{43})', result.text)[1]
            baseline = re.search(r'data-link-baseline="([a-f0-9]*)"', result.text)[1]
            attempt = re.search(r'data-link-attempt="([a-f0-9]{64})"', result.text)[1]
            assert attempt == digest(code)
            assert code not in attempt and token not in result.text
            return code, {'X-Job-Radar-Refresh': '1', 'X-Job-Radar-Link-Attempt': attempt, 'X-Job-Radar-Link-Baseline': baseline}

        def status(headers, expected):
            before_calls = len(calls)
            response = client.get('/connections/telegram/link-status', headers=headers)
            assert response.status_code == 200
            assert response.json() == {'owner': alice, 'status': expected}
            assert response.headers['cache-control'] == 'no-store'
            assert 'set-cookie' not in response.headers
            assert len(calls) == before_calls  # Polling never calls Telegram.

        code, headers = link()
        status(headers, 'pending')
        assert other.get('/connections/telegram/link-status', headers=headers).json() == {'owner': bob, 'status': 'inactive'}
        assert client.get('/connections/telegram/link-status').status_code == 400
        with Store(db) as store:
            before = store.settings(alice).model_dump()
            link_before = dict(store.db.execute('SELECT * FROM telegram_links WHERE user_id=?', (alice,)).fetchone())
        status(headers, 'pending')
        with Store(db) as store:
            assert store.settings(alice).model_dump() == before
            assert dict(store.db.execute('SELECT * FROM telegram_links WHERE user_id=?', (alice,)).fetchone()) == link_before
            clock = int(time.time())
            bot.synchronize(store, bot.enabled_accounts(store, vault), clock)
            bot.accept_update(store, vault, digest(token), _start_update(100, 1001, code, clock), ORIGIN, clock)
        status(headers, 'connected')

        # A relink must await a new /start, even though a previous chat is connected.
        _, relink_headers = link()
        assert relink_headers['X-Job-Radar-Link-Baseline']
        status(relink_headers, 'pending')
        client.post('/connections/telegram/link/cancel', data={'csrf': csrf})
        status(relink_headers, 'inactive')
        _, expired_headers = link()
        with Store(db) as store, store.transaction():
            store.db.execute('UPDATE telegram_links SET expires_at=? WHERE user_id=?', (time.time() - 1, alice))
        status(expired_headers, 'expired')
        _, conflict_headers = link()
        with Store(db) as store, store.transaction():
            store.db.execute("UPDATE telegram_links SET error='chat_already_linked' WHERE user_id=?", (alice,))
        status(conflict_headers, 'conflict')
        _, newest_headers = link()
        status(conflict_headers, 'replaced')
        status(newest_headers, 'pending')


def test_shared_bot_multi_tenant_linking_isolation_and_byo_coexistence(platform):
    db, key, alice, bob = platform
    vault = Vault(key)
    registry = {
        SHARED_TOKEN: {"id": 123456789, "username": "SharedRadarBot"},
        CUSTOM_TOKEN: {"id": 555555555, "username": "BobOwnBot"},
    }
    calls = []
    app = create_app(db, key)
    app.state.connection_transport = _mock_telegram_transport(registry, calls)

    # Admin configures shared bot.
    with Store(db) as store:
        shared_telegram.apply_token_change(
            store, vault, alice, SHARED_TOKEN,
            {"status": "valid", "username": "SharedRadarBot", "bot_id": 123456789},
            icon_source="default",
        )

    # Both Alice and Bob see one-click Connect Telegram and generate distinct single-use links.
    with TestClient(app) as alice_client, TestClient(app) as bob_client:
        sign_in(alice_client, "alice@example.test")
        sign_in(bob_client, "bob@example.test")

        alice_conn = alice_client.get("/connections?section=notifications")
        assert alice_conn.status_code == 200
        assert "@SharedRadarBot" in alice_conn.text
        assert "Connect Telegram" in alice_conn.text
        assert "Advanced setup" in alice_conn.text

        alice_link = alice_client.post("/connections/telegram/link", data={"csrf": _csrf(alice_conn.text)})
        assert alice_link.status_code == 200
        alice_code = re.search(r"https://t\.me/SharedRadarBot\?start=([A-Za-z0-9_-]{43})", alice_link.text).group(1)

        bob_conn = bob_client.get("/connections?section=notifications")
        bob_link = bob_client.post("/connections/telegram/link", data={"csrf": _csrf(bob_conn.text)})
        assert bob_link.status_code == 200
        bob_code = re.search(r"https://t\.me/SharedRadarBot\?start=([A-Za-z0-9_-]{43})", bob_link.text).group(1)
        assert alice_code != bob_code

        # Shared bot polls once for both pending accounts.
        with Store(db) as store:
            clock = int(time.time())
            accounts = bot.enabled_accounts(store, vault)
            assert len(accounts) == 2
            assert len({a["bot_key"] for a in accounts}) == 1
            bot.synchronize(store, accounts, clock)
            with store.transaction():
                store.db.execute("UPDATE telegram_bot_state SET username='SharedRadarBot'")

            shared_key = digest(SHARED_TOKEN)
            # Alice completes /start from Telegram user 1001.
            bot.accept_update(store, vault, shared_key, _start_update(1, 1001, alice_code, clock), ORIGIN, clock)
            assert store.settings(alice).telegram_chat == "1001"
            assert store.settings(alice).telegram_mode == "managed"
            assert store.settings(alice).telegram_enabled is True
            assert store.settings(alice).telegram_commands_enabled is True

            # Even if Alice disables commands, Telegram user 1001 CANNOT steal/claim Bob's link!
            store.save_settings(alice, store.settings(alice).model_copy(update={"telegram_commands_enabled": False}))
            bot.accept_update(store, vault, shared_key, _start_update(2, 1001, bob_code, clock), ORIGIN, clock)
            assert store.settings(bob).telegram_chat == ""
            store.save_settings(alice, store.settings(alice).model_copy(update={"telegram_commands_enabled": True}))

            # Bob completes /start from Telegram user 2002.
            bot.accept_update(store, vault, shared_key, _start_update(3, 2002, bob_code, clock), ORIGIN, clock)
            assert store.settings(bob).telegram_chat == "2002"
            assert store.settings(bob).telegram_mode == "managed"

            # Re-sync and verify commands route strictly to each user's private chat.
            bot.synchronize(store, bot.enabled_accounts(store, vault), clock)
            bot.accept_update(store, vault, shared_key, _cmd_update(4, 1001, "links", clock), ORIGIN, clock)
            bot.accept_update(store, vault, shared_key, _cmd_update(5, 2002, "links", clock), ORIGIN, clock)
            # Stranger (9999) is silently ignored (zero reply intents).
            bot.accept_update(store, vault, shared_key, _cmd_update(6, 9999, "links", clock), ORIGIN, clock)
            rows = store.db.execute("SELECT user_id, reply_json FROM telegram_command_updates WHERE command='links' ORDER BY update_id").fetchall()
            assert [(r["user_id"], json.loads(r["reply_json"])["chat_id"]) for r in rows] == [(alice, "1001"), (bob, "2002")]

        # Manual chat ID / group ID override is FORBIDDEN on the shared bot!
        tg_page = alice_client.get("/connections?section=telegram")
        assert tg_page.status_code == 200
        assert "group destination or manual IDs" not in tg_page.text
        attack = alice_client.post(
            "/connections/telegram",
            data={"csrf": _csrf(tg_page.text), "telegram_commands_enabled": "on", "update_destination": "on", "telegram_chat": "2002", "telegram_command_user": "2002"},
        )
        assert attack.status_code == 400
        with Store(db) as store:
            assert store.settings(alice).telegram_chat == "1001"

        # Notifications tab recognizes shared-bot connection cleanly.
        notif_page = alice_client.get("/connections?section=notifications")
        assert notif_page.status_code == 200
        assert "Telegram is not connected." not in notif_page.text

        # Bob opts into his own BYO bot: his shared-bot chat binding is cleared and group IDs become available.
        bob_conn = bob_client.get("/connections?section=keys")
        byo_resp = bob_client.post(
            "/connections/credentials/telegram",
            data={"csrf": _csrf(bob_conn.text), "action": "save", "token": CUSTOM_TOKEN},
        )
        assert byo_resp.status_code == 200
        assert "BobOwnBot" in byo_resp.text
        with Store(db) as store:
            bob_settings = store.settings(bob)
            assert bob_settings.telegram_mode == "custom"
            assert bob_settings.telegram_chat == ""  # old managed chat cleared cleanly
            # Alice on shared bot is completely unaffected.
            assert store.settings(alice).telegram_chat == "1001"
            assert store.settings(alice).telegram_mode == "managed"

        bob_tg = bob_client.get("/connections?section=telegram")
        assert "group destination or manual IDs" in bob_tg.text

        # Alice disconnects her shared-bot chat cleanly.
        disc = alice_client.post(
            "/connections/telegram/disconnect",
            data={"csrf": _csrf(alice_client.get("/connections?section=telegram").text)},
            follow_redirects=False,
        )
        assert disc.status_code == 303
        with Store(db) as store:
            assert store.settings(alice).telegram_chat == ""
            assert store.settings(alice).telegram_enabled is False
            assert store.settings(alice).telegram_commands_enabled is False


def test_token_rotation_preserves_links_and_bot_switch_or_removal_isolates_byo(platform):
    db, key, alice, bob = platform
    vault = Vault(key)
    with Store(db) as store:
        # Configure shared bot.
        shared_telegram.apply_token_change(
            store, vault, alice, SHARED_TOKEN,
            {"status": "valid", "username": "SharedRadarBot", "bot_id": 123456789},
        )
        # Alice uses managed bot; Bob uses personal BYO bot.
        store.save_settings(alice, store.settings(alice).model_copy(update={
            "telegram_mode": "managed", "telegram_chat": "1001", "telegram_command_user": "1001",
            "telegram_enabled": True, "telegram_commands_enabled": True,
        }))
        store.save_secret(bob, "telegram", CUSTOM_TOKEN, vault)
        store.save_settings(bob, store.settings(bob).model_copy(update={
            "telegram_chat": "-999", "telegram_command_user": "2002",
            "telegram_enabled": True, "telegram_commands_enabled": True,
        }))
        bot.synchronize(store, bot.enabled_accounts(store, vault), CLOCK)
        with store.transaction():
            store.db.execute("UPDATE telegram_bot_state SET username='SharedRadarBot', next_update=42 WHERE bot_key=?", (digest(SHARED_TOKEN),))

        # 1. Rotate token for the SAME numeric bot_id: Alice stays linked and cursor is preserved!
        shared_telegram.apply_token_change(
            store, vault, alice, ROTATED_TOKEN,
            {"status": "valid", "username": "SharedRadarBot", "bot_id": 123456789},
        )
        rotated_key = digest(ROTATED_TOKEN)
        state = store.db.execute("SELECT next_update FROM telegram_bot_state WHERE bot_key=?", (rotated_key,)).fetchone()
        assert state and state["next_update"] == 42
        acct = store.db.execute("SELECT bot_key, controller_id FROM telegram_command_accounts WHERE user_id=?", (alice,)).fetchone()
        assert acct["bot_key"] == rotated_key and acct["controller_id"] == "1001"
        bot.accept_update(store, vault, rotated_key, _cmd_update(42, 1001, "links", CLOCK), ORIGIN, CLOCK)
        assert store.db.execute("SELECT count(*) FROM telegram_command_updates WHERE user_id=? AND command='links'", (alice,)).fetchone()[0] == 1

        # 2. Switch to a DIFFERENT bot_id: Alice is cleanly unlinked, Bob's BYO bot is untouched!
        shared_telegram.apply_token_change(
            store, vault, alice, OTHER_SHARED_TOKEN,
            {"status": "valid", "username": "OtherBot", "bot_id": 987654321},
        )
        assert store.settings(alice).telegram_chat == ""
        assert store.settings(alice).telegram_enabled is False
        assert store.settings(bob).telegram_chat == "-999"
        assert store.settings(bob).telegram_enabled is True
        assert shared_telegram.effective_mode(store, bob) == "custom"

        # 3. Remove shared bot: Bob's BYO bot remains untouched.
        shared_telegram.remove_bot(store, vault, alice)
        assert not shared_telegram.is_configured(store)
        assert store.settings(bob).telegram_chat == "-999"
        assert store.secret(bob, "telegram", vault) == CUSTOM_TOKEN


def test_managed_bot_delivery_guards_429_retry_401_isolation_and_admin_alerts(platform, monkeypatch):
    db, key, alice, bob = platform
    vault = Vault(key)
    monkeypatch.setattr(time, "sleep", lambda _s: None)

    with Store(db) as store:
        shared_telegram.apply_token_change(
            store, vault, alice, SHARED_TOKEN,
            {"status": "valid", "username": "SharedRadarBot", "bot_id": 123456789},
        )
        store.save_settings(alice, store.settings(alice).model_copy(update={
            "telegram_mode": "managed", "telegram_chat": "1001", "telegram_command_user": "1001",
            "telegram_enabled": True, "telegram_commands_enabled": True,
        }))

        # Defense-in-depth: shared bot refuses negative group chat ID in delivery payload.
        with store.transaction():
            store.db.execute("INSERT INTO app_runs (id,user_id,mode,settings_json,created_at) VALUES (?,?,?,?,?)", ("r-grp", alice, "notify", store.settings(alice).model_dump_json(), now()))
            store.db.execute(
                "INSERT INTO deliveries (user_id,run_id,fingerprint,status,payload_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                (alice, "r-grp", "fp-grp", "queued", json.dumps({"messages": [{"text": "hi", "jobs": []}], "jobs": [], "chat_id": "-100999", "sent_count": 0}), now(), now()),
            )
            grp_delivery = dict(store.db.execute("SELECT * FROM deliveries WHERE run_id='r-grp'").fetchone())
        sent_calls = []
        with httpx.Client(transport=httpx.MockTransport(lambda req: sent_calls.append(req) or httpx.Response(200, json={"ok": True, "result": {"message_id": 1}}))) as client:
            send_delivery(store, vault, grp_delivery, client=client)
        assert sent_calls == []
        row = store.db.execute("SELECT status, payload_json FROM deliveries WHERE run_id='r-grp'").fetchone()
        assert row["status"] == "failed" and json.loads(row["payload_json"])["failure_code"] == "telegram_forbidden"

        # Definite HTTP 429 Retry-After retries cleanly and delivers!
        with store.transaction():
            store.db.execute("INSERT INTO app_runs (id,user_id,mode,settings_json,created_at) VALUES (?,?,?,?,?)", ("r-429", alice, "notify", store.settings(alice).model_dump_json(), now()))
            store.db.execute(
                "INSERT INTO deliveries (user_id,run_id,fingerprint,status,payload_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                (alice, "r-429", "fp-429", "queued", json.dumps({"messages": [{"text": "hello", "jobs": []}], "jobs": [], "chat_id": "1001", "sent_count": 0}), now(), now()),
            )
            d429 = dict(store.db.execute("SELECT * FROM deliveries WHERE run_id='r-429'").fetchone())
        attempts = {"n": 0}
        def handler_429(_req):
            attempts["n"] += 1
            if attempts["n"] == 1:
                return httpx.Response(429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 1}})
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})
        with httpx.Client(transport=httpx.MockTransport(handler_429)) as client:
            send_delivery(store, vault, d429, client=client)
        assert attempts["n"] == 2
        assert store.db.execute("SELECT status, message_id FROM deliveries WHERE run_id='r-429'").fetchone()["status"] == "sent"

        # Admin pending-approval alerts work over the shared bot without a personal BYO token!
        with store.transaction():
            store.db.execute(
                "INSERT INTO users (id,email,password_hash,active,approval_status,email_verified_at,created_at) VALUES (?,?,?,0,'pending',?,?)",
                ("applicant-1", "new@example.com", "hash", now(), now()),
            )
            queued = admin_notifications.enqueue_pending_approval(store, "applicant-1")
            assert queued == 1
        admin_sent = []
        with httpx.Client(transport=httpx.MockTransport(lambda req: admin_sent.append(req.url.path) or httpx.Response(200, json={"ok": True, "result": {"message_id": 88}}))) as client:
            assert admin_notifications.process_one(store, vault, client=client) is True
        assert admin_sent == [f"/bot{SHARED_TOKEN}/sendMessage"]

        # Shared-bot HTTP 401 updates shared bot meta status (NOT per-user connection_checks).
        with store.transaction():
            store.db.execute("INSERT INTO app_runs (id,user_id,mode,settings_json,created_at) VALUES (?,?,?,?,?)", ("r-401", alice, "notify", store.settings(alice).model_dump_json(), now()))
            store.db.execute(
                "INSERT INTO deliveries (user_id,run_id,fingerprint,status,payload_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                (alice, "r-401", "fp-401", "queued", json.dumps({"messages": [{"text": "hello", "jobs": []}], "jobs": [], "chat_id": "1001", "sent_count": 0}), now(), now()),
            )
            d401 = dict(store.db.execute("SELECT * FROM deliveries WHERE run_id='r-401'").fetchone())
        with httpx.Client(transport=httpx.MockTransport(lambda _req: httpx.Response(401, json={"ok": False, "error_code": 401}))) as client:
            send_delivery(store, vault, d401, client=client)
        assert shared_telegram.get_meta(store)["check_status"] == "invalid"
        assert not store.db.execute("SELECT 1 FROM connection_checks WHERE user_id=? AND kind='telegram'", (alice,)).fetchone()


def test_telegram_link_conflict_and_settings_disconnect(platform):
    import asyncio
    db, key, alice, bob = platform
    vault = Vault(key)
    clock = time.time()
    bot_key = digest(SHARED_TOKEN)
    with Store(db) as store:
        shared_telegram.apply_token_change(
            store, vault, alice, SHARED_TOKEN,
            {"status": "valid", "username": "JobRadarSharedBot", "bot_id": 123456},
            icon_source="default",
        )
        with store.transaction():
            store.db.execute("INSERT OR REPLACE INTO telegram_bot_state (bot_key,initialized,bot_id,username,next_update) VALUES (?,1,123456,'JobRadarSharedBot',1)", (bot_key,))
            # Link Alice to chat 777001.
            code_a = "A" * 43
            store.db.execute(
                "INSERT INTO telegram_links (user_id,bot_key,code_hash,created_at,expires_at,error) VALUES (?,?,?,?,?,NULL)",
                (alice, bot_key, digest(code_a), clock - 5, clock + 600),
            )
            bot.accept_update(store, vault, bot_key, {
                "update_id": 1,
                "message": {
                    "date": int(clock),
                    "chat": {"id": 777001, "type": "private"},
                    "from": {"id": 777001, "is_bot": False},
                    "text": f"/start {code_a}",
                    "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
                },
            }, "https://jobs.example.test", clock)
            assert store.settings(alice).telegram_command_user == "777001"

            # Bob starts linking with the same shared bot; chat 777001 sends /start <bob_code>.
            code_b = "B" * 43
            store.db.execute(
                "INSERT INTO telegram_links (user_id,bot_key,code_hash,created_at,expires_at,error) VALUES (?,?,?,?,?,NULL)",
                (bob, bot_key, digest(code_b), clock - 2, clock + 600),
            )
            bot.accept_update(store, vault, bot_key, {
                "update_id": 2,
                "message": {
                    "date": int(clock),
                    "chat": {"id": 777001, "type": "private"},
                    "from": {"id": 777001, "is_bot": False},
                    "text": f"/start {code_b}",
                    "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
                },
            }, "https://jobs.example.test", clock)
            # Bob is NOT bound; link records chat_already_linked; Telegram queues conflict reply without leaking Bob's email.
            assert store.settings(bob).telegram_command_user == ""
            link_row = store.db.execute("SELECT error FROM telegram_links WHERE user_id=?", (bob,)).fetchone()
            assert link_row and link_row["error"] == "chat_already_linked"
            conflict_reply = store.db.execute("SELECT command, reply_json FROM telegram_command_updates WHERE update_id=2").fetchone()
            assert conflict_reply and conflict_reply["command"] == "link_conflict"
            conflict_payload = json.loads(conflict_reply["reply_json"])
            assert "already connected to another Job Radar account" in conflict_payload["text"]
            assert "bob@example.test" not in conflict_payload["text"]
            assert any(btn.get("callback_data") == "settings:disconnect" for row in conflict_payload["reply_markup"]["inline_keyboard"] for btn in row)

    # Bob's Notifications page clearly explains the conflict without leaking Alice's email.
    with TestClient(create_app(db, key)) as client:
        sign_in(client, "bob@example.test")
        notif = client.get("/connections?section=notifications").text
        assert "Already linked elsewhere" in notif
        assert "This Telegram account is already connected to another Job Radar account." in notif
        assert "alice@example.test" not in notif

    # Alice runs /settings in Telegram -> gets account info + Disconnect Telegram button.
    with Store(db) as store:
        bot.accept_update(store, vault, bot_key, {
            "update_id": 3,
            "message": {
                "date": int(clock + 1),
                "chat": {"id": 777001, "type": "private"},
                "from": {"id": 777001, "is_bot": False},
                "text": "/settings",
                "entities": [{"type": "bot_command", "offset": 0, "length": 9}],
            },
        }, "https://jobs.example.test", clock + 1)
        settings_row = store.db.execute("SELECT reply_json FROM telegram_command_updates WHERE update_id=3").fetchone()
        settings_payload = json.loads(settings_row["reply_json"])
        assert "alice@example.test" in settings_payload["text"]
        assert any(btn.get("callback_data") == "settings:disconnect" for row in settings_payload["reply_markup"]["inline_keyboard"] for btn in row)

        # Alice taps "Disconnect Telegram" callback -> unlinks Alice and delivers disconnect confirmation.
        cb_id = bot.accept_update(store, vault, bot_key, {
            "update_id": 4,
            "callback_query": {
                "id": "cb-disconnect-1",
                "from": {"id": 777001, "is_bot": False},
                "data": "settings:disconnect",
                "message": {"date": int(clock + 1), "chat": {"id": 777001, "type": "private"}},
            },
        }, "https://jobs.example.test", clock + 2)
        assert cb_id == "cb-disconnect-1"
        assert store.settings(alice).telegram_command_user == ""
        assert not store.settings(alice).telegram_enabled
        assert not store.settings(alice).telegram_commands_enabled

        sent_texts = []
        async def flush():
            transport = httpx.MockTransport(lambda req: (sent_texts.append(json.loads(req.content)["text"]), httpx.Response(200, json={"ok": True, "result": {"message_id": 99}}))[1])
            async with httpx.AsyncClient(transport=transport) as http_client:
                await bot.send_replies(store, vault, bot_key, SHARED_TOKEN, http_client)
        asyncio.run(flush())
        assert any("Telegram disconnected." in text for text in sent_texts)

        # Duplicate disconnect tap after unlinking is safely ignored.
        cb_dup = bot.accept_update(store, vault, bot_key, {
            "update_id": 5,
            "callback_query": {
                "id": "cb-disconnect-2",
                "from": {"id": 777001, "is_bot": False},
                "data": "settings:disconnect",
                "message": {"date": int(clock + 1), "chat": {"id": 777001, "type": "private"}},
            },
        }, "https://jobs.example.test", clock + 3)
        assert cb_dup is None
