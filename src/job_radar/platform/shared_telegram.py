"""Deployment-level admin-managed Telegram bot storage, branding and routing."""
import base64
import json
from pathlib import Path
import re
import time

import httpx

from job_radar.platform import connections as connection_api
from job_radar.platform import operations
from job_radar.platform.security import digest
from job_radar.platform.telegram_transport import async_post, async_post_multipart
from job_radar.storage.repository import now

SECRET_KIND = "shared_telegram_bot"
META_KEY = "shared_telegram_bot_meta"
ICON_KEY = "shared_telegram_bot_icon_b64"
MAX_ICON_BYTES = 2 * 1024 * 1024
MIN_ICON_DIMENSION = 160
MAX_ICON_DIMENSION = 4096
DEFAULT_ICON_PATH = Path(__file__).resolve().parents[1] / "web/static/bot-icon-default.jpg"
DEFAULT_BOT_NAME = "Job Radar"
DEFAULT_SHORT_DESCRIPTION = "Private vacancy digests, /run, and /track commands for Job Radar."
DEFAULT_DESCRIPTION = (
    "Connect your private chat from Job Radar → Connectors to receive job match digests "
    "and use /run, /track, /history, and /links."
)
UNUSABLE_STATUSES = frozenset({"invalid", "expired", "insufficient_funds", "budget_exhausted", "blocked"})
_POSITIVE_CHAT_RE = re.compile(r"^[1-9]\d{0,19}$")
_SOF_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})


def is_private_chat_id(value: str | None) -> bool:
    return bool(value and _POSITIVE_CHAT_RE.fullmatch(str(value).strip()))


def default_icon_bytes() -> bytes:
    return DEFAULT_ICON_PATH.read_bytes()


def validate_jpeg_icon(raw: bytes) -> tuple[int, int]:
    """Validate JPEG icon bytes in pure Python (no native image decoder needed)."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise ValueError("Choose a JPEG (.jpg) icon image to upload.")
    if len(raw) > MAX_ICON_BYTES:
        raise ValueError("Bot icon must be 2 MB or smaller.")
    data = bytes(raw)
    if len(data) < 20 or data[:2] != b"\xff\xd8":
        raise ValueError("Bot icon must be a valid JPEG (.jpg) image.")
    pos = 2
    dimensions = None
    found_sos = False
    n = len(data)
    while pos < n:
        if data[pos] != 0xFF:
            raise ValueError("Bot icon must be a valid JPEG (.jpg) image.")
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = data[pos]
        pos += 1
        if marker == 0xD9:  # EOI
            break
        if marker in {0x00, 0x01} or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > n:
            raise ValueError("Bot icon is truncated or invalid.")
        seg_len = int.from_bytes(data[pos:pos + 2], "big")
        if seg_len < 2 or pos + seg_len > n:
            raise ValueError("Bot icon is truncated or invalid.")
        if marker in _SOF_MARKERS:
            if seg_len < 7:
                raise ValueError("Bot icon header is invalid.")
            height = int.from_bytes(data[pos + 3:pos + 5], "big")
            width = int.from_bytes(data[pos + 5:pos + 7], "big")
            dimensions = (width, height)
        if marker == 0xDA:  # Start of scan
            found_sos = True
            break
        pos += seg_len
    if not dimensions or not found_sos or b"\xff\xd9" not in data[pos:]:
        raise ValueError("Bot icon must be a valid JPEG (.jpg) image.")
    width, height = dimensions
    if not (MIN_ICON_DIMENSION <= width <= MAX_ICON_DIMENSION and MIN_ICON_DIMENSION <= height <= MAX_ICON_DIMENSION):
        raise ValueError(f"Bot icon dimensions must be between {MIN_ICON_DIMENSION}×{MIN_ICON_DIMENSION} and {MAX_ICON_DIMENSION}×{MAX_ICON_DIMENSION} pixels.")
    return width, height


def get_meta(store) -> dict:
    raw = store.app_setting(META_KEY)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def save_meta(store, meta: dict) -> None:
    store.save_app_setting(META_KEY, json.dumps(meta, ensure_ascii=False, sort_keys=True))


def is_configured(store) -> bool:
    return bool(store.app_secret_status(SECRET_KIND))


def current_icon_bytes(store) -> tuple[bytes, str] | None:
    meta = get_meta(store)
    source = meta.get("icon_source")
    if source == "custom":
        encoded = store.app_setting(ICON_KEY)
        if encoded:
            try:
                return base64.b64decode(encoded.encode("ascii"), validate=True), "custom"
            except ValueError:
                return None
    if source == "default":
        return default_icon_bytes(), "default"
    return None


def effective_mode(store, user_id: str, settings=None, *, credentials=None, shared_configured=None) -> str:
    """Resolve whether an account uses the admin-managed bot or its own BYO bot.

    Explicit settings win. Legacy accounts without telegram_mode stay on 'custom'
    when they already have a personal bot token, preserving backwards compatibility.
    """
    settings = settings if settings is not None else store.settings(user_id)
    if settings.telegram_mode in {"managed", "custom"}:
        return settings.telegram_mode
    credentials = credentials if credentials is not None else store.secret_status(user_id)
    if "telegram" in credentials:
        return "custom"
    shared = is_configured(store) if shared_configured is None else bool(shared_configured)
    return "managed" if shared else "custom"


def is_usable(store, user_id: str, settings=None, *, credentials=None, checks=None) -> bool:
    """Read-only availability check without decrypting secrets."""
    credentials = credentials if credentials is not None else store.secret_status(user_id)
    mode = effective_mode(store, user_id, settings, credentials=credentials)
    if mode == "managed":
        revision = store.app_secret_status(SECRET_KIND)
        if not revision:
            return False
        meta = get_meta(store)
        status = meta.get("check_status") if meta.get("secret_updated_at") == revision else None
        return status not in UNUSABLE_STATUSES
    if "telegram" not in credentials:
        return False
    if checks is None:
        checks = {
            r["kind"]: r["status"]
            for r in store.db.execute(
                "SELECT kind,status,secret_updated_at FROM connection_checks WHERE user_id=?",
                (user_id,),
            )
            if credentials.get(r["kind"]) == r["secret_updated_at"]
        }
    return checks.get("telegram") not in UNUSABLE_STATUSES


def resolve_bot(store, vault, user_id: str, settings=None) -> dict | None:
    """Resolve the active bot token, key, mode and metadata for an account."""
    credentials = store.secret_status(user_id)
    mode = effective_mode(store, user_id, settings, credentials=credentials)
    if mode == "managed":
        revision = store.app_secret_status(SECRET_KIND)
        if not revision:
            return None
        try:
            token = store.app_secret(SECRET_KIND, vault)
        except ValueError:
            return None
        if not token:
            return None
        meta = get_meta(store)
        status = meta.get("check_status") if meta.get("secret_updated_at") == revision else None
        return {
            "mode": "managed",
            "token": token,
            "bot_key": digest(token),
            "revision": revision,
            "bot_id": meta.get("bot_id"),
            "username": meta.get("username") or "",
            "status": status,
        }
    revision = credentials.get("telegram")
    if not revision:
        return None
    try:
        token = store.secret(user_id, "telegram", vault)
    except ValueError:
        return None
    if not token:
        return None
    row = store.db.execute(
        "SELECT status FROM connection_checks WHERE user_id=? AND kind='telegram' AND secret_updated_at=?",
        (user_id, revision),
    ).fetchone()
    return {
        "mode": "custom",
        "token": token,
        "bot_key": digest(token),
        "revision": revision,
        "bot_id": None,
        "username": "",
        "status": row["status"] if row else None,
    }


def clear_user_telegram_binding(store, user_id: str, *, new_mode: str | None = None) -> None:
    """Clear chat/command link state cleanly inside caller's transaction."""
    settings = store.settings(user_id)
    updates = {
        "telegram_chat": "",
        "telegram_command_user": "",
        "telegram_enabled": False,
        "telegram_commands_enabled": False,
    }
    if new_mode in {"managed", "custom"}:
        updates["telegram_mode"] = new_mode
    store.save_settings(user_id, settings.model_copy(update=updates))
    store.db.execute("DELETE FROM telegram_links WHERE user_id=?", (user_id,))
    store.db.execute("DELETE FROM telegram_track_drafts WHERE user_id=?", (user_id,))
    store.db.execute("DELETE FROM telegram_command_accounts WHERE user_id=?", (user_id,))
    store.db.execute(
        "UPDATE telegram_command_updates SET status='cancelled' WHERE user_id=? AND status='queued'",
        (user_id,),
    )


def mark_check_status(store, expected_revision: str | None, status: str) -> None:
    """Update shared bot check status only if the token revision still matches."""
    if not expected_revision:
        return
    with store.transaction():
        if store.app_secret_status(SECRET_KIND) != expected_revision:
            return
        meta = get_meta(store)
        meta["check_status"] = status
        meta["checked_at"] = now()
        meta["secret_updated_at"] = expected_revision
        save_meta(store, meta)


def _managed_user_ids(store) -> list[str]:
    rows = store.db.execute("SELECT id FROM users ORDER BY id").fetchall()
    managed = []
    for row in rows:
        uid = row["id"]
        if effective_mode(store, uid, shared_configured=True) == "managed":
            managed.append(uid)
    return managed


def linked_user_count(store) -> int:
    if not is_configured(store):
        return 0
    count = 0
    rows = store.db.execute("SELECT id FROM users WHERE active=1").fetchall()
    for row in rows:
        uid = row["id"]
        settings = store.settings(uid)
        if effective_mode(store, uid, settings, shared_configured=True) != "managed":
            continue
        if is_private_chat_id(settings.telegram_command_user) or is_private_chat_id(settings.telegram_chat):
            count += 1
    return count


def summary(store, vault) -> dict:
    """Operational-only view of the shared bot for /admin; never exposes the token."""
    revision = store.app_secret_status(SECRET_KIND)
    meta = get_meta(store)
    poll_error = None
    last_poll = None
    if revision:
        try:
            token = store.app_secret(SECRET_KIND, vault)
        except ValueError:
            token = None
        if token:
            state = store.db.execute(
                "SELECT error, last_poll, username FROM telegram_bot_state WHERE bot_key=?",
                (digest(token),),
            ).fetchone()
            if state:
                poll_error = state["error"]
                last_poll = state["last_poll"]
    status = meta.get("check_status") if revision and meta.get("secret_updated_at") == revision else ("unverified" if revision else "not_configured")
    return {
        "configured": bool(revision),
        "secret_updated_at": revision,
        "bot_id": meta.get("bot_id"),
        "username": meta.get("username") or "",
        "check_status": status,
        "checked_at": meta.get("checked_at"),
        "webhook_active": bool(meta.get("webhook_active")),
        "name": meta.get("name") or "",
        "short_description": meta.get("short_description") or "",
        "description": meta.get("description") or "",
        "icon_source": meta.get("icon_source") or "none",
        "icon_updated_at": meta.get("icon_updated_at"),
        "linked_users": linked_user_count(store) if revision else 0,
        "poll_error": poll_error,
        "last_poll": last_poll,
        "listener_online": bool(last_poll and time.time() - last_poll < 90),
    }


def apply_token_change(
    store,
    vault,
    actor_id: str,
    new_token: str,
    check_result: dict,
    *,
    profile_info: dict | None = None,
    icon_source: str | None = None,
) -> dict:
    """Persist an admin-configured shared bot token with safe rotation/switch handling."""
    with store.transaction():
        old_token = None
        try:
            old_token = store.app_secret(SECRET_KIND, vault)
        except ValueError:
            old_token = None
        old_meta = get_meta(store)
        old_bot_key = digest(old_token) if old_token else None
        old_bot_id = old_meta.get("bot_id")

        new_bot_key = digest(new_token)
        new_bot_id = check_result.get("bot_id")
        new_username = check_result.get("username") or ""
        revision = store.save_app_secret(SECRET_KIND, new_token, vault)

        same_bot = bool(old_bot_id and new_bot_id and old_bot_id == new_bot_id)
        if not same_bot:
            if old_bot_key and old_bot_key != new_bot_key:
                # Switched to a different Telegram bot: cancel old queued replies and clear old bot state.
                store.db.execute(
                    "UPDATE telegram_command_updates SET status='cancelled' WHERE bot_key=? AND status='queued'",
                    (old_bot_key,),
                )
                store.db.execute("DELETE FROM telegram_links WHERE bot_key=?", (old_bot_key,))
                store.db.execute("DELETE FROM telegram_track_drafts WHERE bot_key=?", (old_bot_key,))
                store.db.execute("DELETE FROM telegram_command_accounts WHERE bot_key=?", (old_bot_key,))
                for uid in _managed_user_ids(store):
                    clear_user_telegram_binding(store, uid, new_mode="managed")
                store.delete_app_setting(ICON_KEY)
            else:
                # Initial shared-bot setup: wipe any unverified pre-populated chat/command IDs
                # on accounts without a personal bot token, without stamping telegram_mode.
                for uid in _managed_user_ids(store):
                    cur = store.settings(uid)
                    if cur.telegram_chat or cur.telegram_command_user or cur.telegram_enabled or cur.telegram_commands_enabled:
                        clear_user_telegram_binding(store, uid, new_mode=None)
        elif old_bot_key and old_bot_key != new_bot_key:
            # Token rotated for the exact same Telegram bot: migrate state/bindings transparently.
            old_state = store.db.execute(
                "SELECT initialized, bot_id, username, next_update, last_poll FROM telegram_bot_state WHERE bot_key=?",
                (old_bot_key,),
            ).fetchone()
            if old_state:
                store.db.execute(
                    """INSERT INTO telegram_bot_state (bot_key, initialized, bot_id, username, next_update, last_poll, error, next_attempt)
                       VALUES (?, ?, ?, ?, ?, ?, NULL, 0)
                       ON CONFLICT(bot_key) DO UPDATE SET
                         initialized=excluded.initialized,
                         bot_id=excluded.bot_id,
                         username=excluded.username,
                         next_update=MAX(telegram_bot_state.next_update, excluded.next_update),
                         error=NULL,
                         next_attempt=0""",
                    (
                        new_bot_key,
                        old_state["initialized"],
                        new_bot_id,
                        new_username or old_state["username"],
                        old_state["next_update"],
                        old_state["last_poll"],
                    ),
                )
            store.db.execute(
                "UPDATE telegram_command_accounts SET bot_key=?, error=NULL WHERE bot_key=?",
                (new_bot_key, old_bot_key),
            )
            store.db.execute(
                "UPDATE telegram_links SET bot_key=? WHERE bot_key=?",
                (new_bot_key, old_bot_key),
            )
            store.db.execute(
                "UPDATE telegram_track_drafts SET bot_key=? WHERE bot_key=?",
                (new_bot_key, old_bot_key),
            )
            store.db.execute("DELETE FROM telegram_bot_state WHERE bot_key=?", (old_bot_key,))

        meta = dict(old_meta) if same_bot else {}
        meta.update({
            "bot_id": new_bot_id,
            "username": new_username,
            "check_status": check_result.get("status", "unavailable"),
            "checked_at": now(),
            "secret_updated_at": revision,
        })
        if profile_info:
            meta["webhook_active"] = bool(profile_info.get("webhook_active"))
            if "name" in profile_info:
                meta["name"] = profile_info["name"]
            if "short_description" in profile_info:
                meta["short_description"] = profile_info["short_description"]
            if "description" in profile_info:
                meta["description"] = profile_info["description"]
        if icon_source is not None:
            meta["icon_source"] = icon_source
            meta["icon_updated_at"] = now()
            if icon_source != "custom":
                store.delete_app_setting(ICON_KEY)
        save_meta(store, meta)
        operations.event(store, actor_id, actor_id, "shared_telegram_bot_save")
        return meta


def remove_bot(store, vault, actor_id: str) -> None:
    """Remove the shared bot and unlink managed accounts while leaving BYO bots intact."""
    with store.transaction():
        old_token = None
        try:
            old_token = store.app_secret(SECRET_KIND, vault)
        except ValueError:
            old_token = None
        old_bot_key = digest(old_token) if old_token else None
        managed_users = _managed_user_ids(store)
        for uid in managed_users:
            clear_user_telegram_binding(store, uid)
        if old_bot_key:
            store.db.execute(
                "UPDATE telegram_command_updates SET status='cancelled' WHERE bot_key=? AND status='queued'",
                (old_bot_key,),
            )
            store.db.execute("DELETE FROM telegram_links WHERE bot_key=?", (old_bot_key,))
            store.db.execute("DELETE FROM telegram_track_drafts WHERE bot_key=?", (old_bot_key,))
            store.db.execute("DELETE FROM telegram_command_accounts WHERE bot_key=?", (old_bot_key,))
        store.delete_app_secret(SECRET_KIND)
        store.delete_app_setting(META_KEY)
        store.delete_app_setting(ICON_KEY)
        operations.event(store, actor_id, actor_id, "shared_telegram_bot_remove")


def save_profile_meta(store, actor_id: str, *, name: str, short_description: str, description: str) -> None:
    with store.transaction():
        meta = get_meta(store)
        meta["name"] = name
        meta["short_description"] = short_description
        meta["description"] = description
        save_meta(store, meta)
        operations.event(store, actor_id, actor_id, "shared_telegram_bot_profile")


def save_icon_meta(store, actor_id: str, *, source: str, raw_bytes: bytes | None = None) -> None:
    with store.transaction():
        meta = get_meta(store)
        meta["icon_source"] = source
        meta["icon_updated_at"] = now()
        if source == "custom" and raw_bytes is not None:
            store.save_app_setting(ICON_KEY, base64.b64encode(raw_bytes).decode("ascii"))
        else:
            store.delete_app_setting(ICON_KEY)
        save_meta(store, meta)
        operations.event(store, actor_id, actor_id, "shared_telegram_bot_icon")


class SharedBotAPIError(Exception):
    def __init__(self, message: str, *, code: str = "telegram_error"):
        super().__init__(message)
        self.code = code


async def _call_json(client, token: str, method: str, body: dict) -> object:
    try:
        status, data = await async_post(client, f"https://api.telegram.org/bot{token}/{method}", body)
    except (httpx.HTTPError, ValueError, TimeoutError):
        raise SharedBotAPIError("Could not reach Telegram. Try again shortly.", code="unavailable") from None
    if status in {401, 403}:
        raise SharedBotAPIError("Telegram rejected the bot token. Check or replace the token.", code="invalid")
    if status == 429:
        raise SharedBotAPIError("Telegram rate-limited this request. Wait a moment and try again.", code="rate_limited")
    if status != 200 or not isinstance(data, dict) or data.get("ok") is not True:
        raise SharedBotAPIError("Telegram did not accept that update.", code="rejected")
    return data.get("result")


async def check_bot(token: str, transport=None) -> dict:
    return await connection_api.check("telegram", token, transport)


async def fetch_bot_profile(token: str, transport=None) -> dict:
    """Read current webhook status, name, short description and description from Telegram."""
    result = {"webhook_active": False, "name": "", "short_description": "", "description": ""}
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(10, connect=5),
        follow_redirects=False,
        trust_env=False,
    ) as client:
        for method, key, field in (
            ("getWebhookInfo", "webhook_active", "url"),
            ("getMyName", "name", "name"),
            ("getMyShortDescription", "short_description", "short_description"),
            ("getMyDescription", "description", "description"),
        ):
            try:
                payload = await _call_json(client, token, method, {})
                if isinstance(payload, dict):
                    if key == "webhook_active":
                        result[key] = bool(payload.get(field))
                    elif isinstance(payload.get(field), str):
                        result[key] = payload[field]
            except SharedBotAPIError:
                pass
    return result


async def update_bot_profile(
    token: str,
    *,
    name: str,
    short_description: str,
    description: str,
    transport=None,
) -> None:
    name = name.strip()
    short_description = short_description.strip()
    description = description.strip()
    if len(name) > 64:
        raise ValueError("Bot display name must be 64 characters or fewer.")
    if len(short_description) > 120:
        raise ValueError("Short description must be 120 characters or fewer.")
    if len(description) > 512:
        raise ValueError("Description must be 512 characters or fewer.")
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(10, connect=5),
        follow_redirects=False,
        trust_env=False,
    ) as client:
        await _call_json(client, token, "setMyName", {"name": name})
        await _call_json(client, token, "setMyShortDescription", {"short_description": short_description})
        await _call_json(client, token, "setMyDescription", {"description": description})


async def set_bot_photo(token: str, jpeg_bytes: bytes, transport=None) -> None:
    validate_jpeg_icon(jpeg_bytes)
    photo_spec = json.dumps({"type": "static", "photo": "attach://bot_icon"})
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(15, connect=5),
        follow_redirects=False,
        trust_env=False,
    ) as client:
        try:
            status, data = await async_post_multipart(
                client,
                f"https://api.telegram.org/bot{token}/setMyProfilePhoto",
                data={"photo": photo_spec},
                files={"bot_icon": ("icon.jpg", jpeg_bytes, "image/jpeg")},
            )
        except (httpx.HTTPError, ValueError, TimeoutError):
            raise SharedBotAPIError("Could not upload the bot icon to Telegram. Try again shortly.", code="unavailable") from None
        if status in {401, 403}:
            raise SharedBotAPIError("Telegram rejected the bot token. Check or replace the token.", code="invalid")
        if status == 429:
            raise SharedBotAPIError("Telegram rate-limited this icon update. Wait a moment and try again.", code="rate_limited")
        if status != 200 or not isinstance(data, dict) or data.get("ok") is not True:
            raise SharedBotAPIError("Telegram could not set this profile photo. Check that it is a valid square JPEG.", code="rejected")


async def remove_bot_photo(token: str, transport=None) -> None:
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(10, connect=5),
        follow_redirects=False,
        trust_env=False,
    ) as client:
        await _call_json(client, token, "removeMyProfilePhoto", {})
