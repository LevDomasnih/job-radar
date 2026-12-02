"""Private Telegram commands with durable offsets, deduplication and reply intents.

One listener belongs to the web entrypoint under an exclusive database lock. It uses a separate SQLite connection
in its own thread; the async loop polls each distinct bot once, including shared
account bots. Credentials never leave the encrypted secret store or API headers/URL.
"""
import asyncio
import fcntl
from contextlib import contextmanager
from datetime import UTC, datetime
from html import escape
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import uuid

import httpx

logger = logging.getLogger(__name__)

from job_radar.platform.security import Vault, digest
from job_radar.platform import shared_telegram
from job_radar.platform.store import Store
from job_radar.platform.telegram import run_url
from job_radar.platform import telegram_tracking
from job_radar.storage.repository import now

COMMANDS = [
    {"command": "run", "description": "Run collection, AI evaluation and a digest"},
    {"command": "track", "description": "Add an application to Tracking"},
    {"command": "cancel", "description": "Discard an application draft"},
    {"command": "links", "description": "Open your dashboard and settings"},
    {"command": "history", "description": "Show your last five runs"},
    {"command": "settings", "description": "View connection status or disconnect Telegram"},
    {"command": "help", "description": "Show commands and usage"},
]
MAX_AGE = 300
CLOCK_SKEW = 5
RUN_COOLDOWN = 60


def controller(settings):
    value = settings.telegram_command_user or settings.telegram_chat
    return value if re.fullmatch(r"[1-9]\d{0,19}", value) else None


def enabled_accounts(store, vault):
    accounts = []
    now_ts = time.time()
    shared_revision = store.app_secret_status(shared_telegram.SECRET_KIND)
    shared_token = None
    if shared_revision:
        try:
            shared_token = store.app_secret(shared_telegram.SECRET_KIND, vault)
        except ValueError:
            shared_token = None
    shared_key = digest(shared_token) if shared_token else None
    # Pre-filter in SQL so users without Telegram commands or pending links avoid Pydantic deserialization.
    rows = store.db.execute(
        """SELECT u.id FROM users u
           LEFT JOIN user_settings us ON us.user_id=u.id
           WHERE u.active=1 AND (
               json_extract(us.settings_json, '$.telegram_commands_enabled') = 1
               OR EXISTS (SELECT 1 FROM telegram_links tl WHERE tl.user_id=u.id AND tl.expires_at>?)
           )
           ORDER BY u.id""",
        (now_ts,),
    ).fetchall()
    for row in rows:
        uid = row[0]
        settings = store.settings(uid)
        target = controller(settings) if settings.telegram_commands_enabled else None
        pending = store.db.execute('SELECT bot_key FROM telegram_links WHERE user_id=? AND expires_at>?', (uid, now_ts)).fetchone()
        if not target and not pending:
            continue
        creds = store.secret_status(uid)
        mode = shared_telegram.effective_mode(store, uid, settings, credentials=creds, shared_configured=bool(shared_token))
        if mode == "managed":
            token, bot_key = shared_token, shared_key
        else:
            try:
                token = store.secret(uid, "telegram", vault)
            except ValueError:
                continue
            bot_key = digest(token) if token else None
        if token and bot_key and (target or pending and pending['bot_key'] == bot_key):
            accounts.append({"user_id": uid, "bot_key": bot_key, "controller_id": target or '', "token": token, "mode": mode})
    return accounts


def _has_chat_collision(store, vault, bot_key, sender_id, linking_user_id, *, mode):
    sender_text = str(sender_id)
    if store.db.execute(
        "SELECT 1 FROM telegram_command_accounts WHERE bot_key=? AND controller_id=? AND user_id!=? LIMIT 1",
        (bot_key, sender_text, linking_user_id),
    ).fetchone():
        return True
    rows = store.db.execute(
        """SELECT u.id FROM users u JOIN user_settings us ON us.user_id=u.id
           WHERE u.active=1 AND u.id!=?
           AND (json_extract(us.settings_json, '$.telegram_chat')=? OR json_extract(us.settings_json, '$.telegram_command_user')=?)""",
        (linking_user_id, sender_text, sender_text),
    ).fetchall()
    if not rows:
        return False
    shared_token = None
    if store.app_secret_status(shared_telegram.SECRET_KIND):
        try:
            shared_token = store.app_secret(shared_telegram.SECRET_KIND, vault)
        except ValueError:
            shared_token = None
    shared_key = digest(shared_token) if shared_token else None
    for row in rows:
        other_uid = row['id']
        other_settings = store.settings(other_uid)
        other_mode = shared_telegram.effective_mode(store, other_uid, other_settings, shared_configured=bool(shared_token))
        if mode == 'managed' and other_mode == 'managed':
            if other_settings.telegram_command_user == sender_text or other_settings.telegram_chat == sender_text:
                return True
        if other_settings.telegram_commands_enabled and controller(other_settings) == sender_text:
            other_bot_key = shared_key if other_mode == 'managed' else None
            if other_mode != 'managed':
                try:
                    tok = store.secret(other_uid, 'telegram', vault)
                    other_bot_key = digest(tok) if tok else None
                except ValueError:
                    other_bot_key = None
            if other_bot_key == bot_key:
                return True
    return False


def synchronize(store, accounts, clock):
    """A new/changed binding starts accepting commands now, never from its backlog."""
    # Avoid taking a BEGIN IMMEDIATE write lock every second when nothing changed and no drafts need cleanup.
    if not store.db.in_transaction:
        existing_rows = store.db.execute("SELECT user_id, bot_key, controller_id, error FROM telegram_command_accounts").fetchall()
        existing_bindings = {(r["user_id"], r["bot_key"], r["controller_id"]) for r in existing_rows}
        desired_bindings = {(a["user_id"], a["bot_key"], a["controller_id"]) for a in accounts if a["controller_id"]}
        if existing_bindings == desired_bindings:
            desired_bots = {a["bot_key"] for a in accounts}
            existing_bots = {r[0] for r in store.db.execute("SELECT bot_key FROM telegram_bot_state")} if desired_bots else set()
            if desired_bots.issubset(existing_bots):
                pair_counts: dict[tuple[str, str], int] = {}
                for _, bk, cid in desired_bindings:
                    pair_counts[(bk, cid)] = pair_counts.get((bk, cid), 0) + 1
                errors_match = all(
                    (r["error"] == "ambiguous_account") == (pair_counts.get((r["bot_key"], r["controller_id"]), 0) > 1)
                    for r in existing_rows
                )
                if errors_match:
                    stale_draft = store.db.execute(
                        """SELECT 1 FROM telegram_track_drafts WHERE expires_at<=? OR NOT EXISTS (
                            SELECT 1 FROM telegram_command_accounts a WHERE a.user_id=telegram_track_drafts.user_id
                            AND a.bot_key=telegram_track_drafts.bot_key AND a.controller_id=telegram_track_drafts.controller_id
                            AND a.activated_at=telegram_track_drafts.binding_at AND a.error IS NULL) LIMIT 1""",
                        (clock,),
                    ).fetchone()
                    if not stale_draft:
                        return
    with store.transaction():

        active_ids = {a["user_id"] for a in accounts if a['controller_id']}
        for row in store.db.execute("SELECT user_id FROM telegram_command_accounts").fetchall():
            if row[0] not in active_ids:
                store.db.execute("DELETE FROM telegram_command_accounts WHERE user_id=?", (row[0],))
        for account in accounts:
            # A cached polling list may outlive a deletion/access change.
            if not store.db.execute('SELECT 1 FROM users WHERE id=? AND active=1',(account['user_id'],)).fetchone():
                continue
            store.db.execute("INSERT OR IGNORE INTO telegram_bot_state (bot_key) VALUES (?)", (account["bot_key"],))
            if not account['controller_id']:
                continue
            prior = store.db.execute("SELECT * FROM telegram_command_accounts WHERE user_id=?", (account["user_id"],)).fetchone()
            if not prior or (prior["bot_key"], prior["controller_id"]) != (account["bot_key"], account["controller_id"]):
                store.db.execute("INSERT INTO telegram_command_accounts VALUES (?,?,?,?,NULL) ON CONFLICT(user_id) DO UPDATE SET bot_key=excluded.bot_key,controller_id=excluded.controller_id,activated_at=excluded.activated_at,error=NULL",
                                 (account["user_id"], account["bot_key"], account["controller_id"], clock))
        store.db.execute("UPDATE telegram_command_accounts SET error=NULL")
        store.db.execute("""UPDATE telegram_command_accounts SET error='ambiguous_account' WHERE (bot_key,controller_id) IN
            (SELECT bot_key,controller_id FROM telegram_command_accounts GROUP BY bot_key,controller_id HAVING count(*)>1)""")
        telegram_tracking.cleanup(store, clock)


def authorize(store, vault, bot_key, sender):
    # Re-read account activation, credentials and routing at the point of use in O(1) without scanning all users.
    sender_text = str(sender)
    bindings = store.db.execute(
        """SELECT tca.* FROM telegram_command_accounts tca
           JOIN users u ON u.id=tca.user_id
           WHERE tca.bot_key=? AND tca.controller_id=? AND tca.error IS NULL AND u.active=1""",
        (bot_key, sender_text),
    ).fetchall()
    if len(bindings) != 1:
        return None
    binding = bindings[0]
    uid = binding["user_id"]
    settings = store.settings(uid)
    if not settings.telegram_commands_enabled or controller(settings) != sender_text:
        return None
    shared_token = None
    if store.app_secret_status(shared_telegram.SECRET_KIND):
        try:
            shared_token = store.app_secret(shared_telegram.SECRET_KIND, vault)
        except ValueError:
            shared_token = None
    creds = store.secret_status(uid)
    mode = shared_telegram.effective_mode(store, uid, settings, credentials=creds, shared_configured=bool(shared_token))
    if mode == "managed":
        live_key = digest(shared_token) if shared_token else None
    else:
        try:
            tok = store.secret(uid, "telegram", vault)
        except ValueError:
            return None
        live_key = digest(tok) if tok else None
    if live_key != bot_key:
        return None
    # Verify no other active user also routes this exact (bot_key, sender_text) live.
    if _has_chat_collision(store, vault, bot_key, sender_text, uid, mode=mode):
        return None
    return dict(binding)


def button(text, url):
    return {"text": text, "url": url}


def _safe_keyboard(keyboard):
    """Omit non-HTTPS URL buttons that Telegram rejects on localhost dev origins."""
    cleaned = []
    for row in keyboard:
        items = [btn for btn in row if not ("url" in btn and not str(btn["url"]).startswith("https://"))]
        if items:
            cleaned.append(items)
    return cleaned


def command_reply(store, user_id, command, origin, clock, sender):
    root = run_url(origin, "placeholder").rsplit("/runs/", 1)[0]
    links = [[button("Overview →", root + "/overview"), button("Inbox →", root + "/")],
             [button("Tracking →", root + "/tracking"), button("Company notes →", root + "/companies")],
             [button("Runs →", root + "/runs"), button("Connectors →", root + "/connections")]]
    run_id = None
    if command == "run":
        setup=store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?',(user_id,)).fetchone()
        from .profile import needs_cv
        if setup and not setup[0] or needs_cv(store.settings(user_id)):
            return '<b>Finish your profile first.</b> Upload your CV and describe your target role before starting a run.',[[button('Finish setup on Overview →',root+'/overview')]],None
        if not store.search_initialized(user_id):
            return '<b>Choose your search first.</b> Select starter presets or generate a search from your profile.',[[button('Choose a search →',root+'/searches')]],None
        active = store.db.execute("SELECT id FROM app_runs WHERE user_id=? AND status IN ('queued','running','cancel_requested') ORDER BY created_at DESC LIMIT 1", (user_id,)).fetchone()
        recent = store.db.execute("SELECT 1 FROM telegram_command_updates WHERE user_id=? AND command='run' AND run_id IS NOT NULL AND received_at>? LIMIT 1", (user_id, clock-RUN_COOLDOWN)).fetchone()
        if active:
            return "<b>A run is already active.</b> You can follow its progress in Overview.", [[button("Open Overview →", root + "/overview")]], None
        if recent:
            return "Please wait one minute between /run requests. Use /history to check your latest results.", links[:1], None
        settings = store.settings(user_id).model_copy(update={"telegram_enabled": True, "telegram_chat": str(sender)})
        run_id = str(uuid.uuid4())
        store.db.execute("INSERT INTO app_runs (id,user_id,mode,settings_json,created_at) VALUES (?,?,?,?,?)", (run_id, user_id, "pipeline", settings.model_dump_json(), now()))
        from .scheduling import record_manual_pipeline
        record_manual_pipeline(store, user_id)
        text = f"<b>Pipeline queued.</b>\nUp to {settings.max_jobs} jobs · ${settings.run_budget:.2f} limit."
        return text, [[button("Open Overview →", root + "/overview")]], run_id
    if command == "links":
        return "<b>Job Radar</b>", links, None
    if command == "history":
        rows = store.db.execute("""SELECT r.id,r.mode,r.status,r.created_at,r.progress_json,
            COALESCE((SELECT SUM(COALESCE(charged_usd,reserved_usd)) FROM usage_ledger l WHERE l.run_id=r.id AND l.user_id=r.user_id),0) AS cost
            FROM app_runs r WHERE r.user_id=? ORDER BY r.created_at DESC,r.id DESC LIMIT 5""", (user_id,)).fetchall()
        from .run_alerts import status_label
        lines = ["<b>Last five runs</b>"]
        for row in rows:
            stamp = datetime.fromisoformat(row["created_at"]).astimezone(UTC).strftime("%d %b · %H:%M UTC")
            progress = json.loads(row["progress_json"])
            evaluated = progress.get("evaluated", 0)
            detail = f" · {evaluated} evaluated" if evaluated else ""
            mode_label = "Search suggestions" if row["mode"] == "suggest_searches" else row["mode"].capitalize()
            status_text = status_label(row["status"], progress)
            lines.append(f'<a href="{escape(run_url(origin, row["id"]), quote=True)}">{escape(stamp)} · {escape(mode_label)}</a>\n<b>{escape(status_text)}</b> · ${row["cost"]:.2f}{detail}')
        if not rows:
            lines.append("No runs yet. Send /run to start your first pipeline.")
        return "\n\n".join(lines), [[button("Open Overview →", root + "/overview")]], None
    if command == "settings":
        settings = store.settings(user_id)
        user_row = store.db.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
        email = escape(user_row["email"]) if user_row and user_row["email"] else "your account"
        digests = "On" if settings.telegram_enabled else "Off"
        text = (
            f"<b>Telegram settings</b>\n"
            f"Account: <code>{email}</code>\n"
            f"Digests: {digests} · Commands: On\n\n"
            "Disconnecting stops Telegram digests and bot commands for this account. You can reconnect anytime in Job Radar."
        )
        keyboard = [
            [{"text": "Disconnect Telegram", "callback_data": "settings:disconnect"}],
            [button("Notifications →", root + "/connections?section=notifications")],
        ]
        return text, keyboard, None
    return ("<b>Job Radar commands</b>\n\n/run — collect and evaluate new vacancies\n/track — add an application to Tracking\n/cancel — discard an application draft\n/links — open Job Radar pages\n/history — show your last five runs\n/settings — view connection or disconnect Telegram\n/help — show this message", links[:1], None)


def _reply_intent(store, bot_key, update_id, user_id, command, clock, sender, reply):
    body, keyboard, run_id = reply
    payload = {"chat_id": str(sender), "text": body, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    safe = _safe_keyboard(keyboard)
    if safe:
        payload["reply_markup"] = {"inline_keyboard": safe}
    store.db.execute("INSERT INTO telegram_command_updates (bot_key,update_id,user_id,command,received_at,run_id,reply_json) VALUES (?,?,?,?,?,?,?)", (bot_key, update_id, user_id, command, clock, run_id, json.dumps(payload)))


def _track_callback(store, vault, bot_key, update_id, callback, origin, clock):
    if not isinstance(callback, dict):
        return
    sender, message = callback.get('from'), callback.get('message')
    if (not isinstance(sender, dict) or not isinstance(message, dict)
            or any(k in message for k in ('forward_origin', 'forward_date', 'via_bot'))):
        return
    chat, value, callback_id = message.get('chat'), callback.get('data'), callback.get('id')
    if (not isinstance(chat, dict) or chat.get('type') != 'private'
            or type(sender.get('id')) is not int or not 0 < sender['id'] < 10**20
            or sender.get('is_bot') is not False or chat.get('id') != sender['id']
            or not isinstance(value, str) or len(value) > 64
            or not isinstance(callback_id, str) or not 1 <= len(callback_id) <= 256):
        return
    owner = authorize(store, vault, bot_key, sender['id'])
    if not owner or type(message.get('date')) is not int or not int(owner['activated_at']) <= message['date'] <= clock + CLOCK_SKEW:
        return
    root = run_url(origin, 'placeholder').rsplit('/runs/', 1)[0]
    if value == 'settings:disconnect':
        shared_telegram.clear_user_telegram_binding(store, owner['user_id'])
        reply = (
            '<b>Telegram disconnected.</b>\nDigests and bot commands are now off for this account. You can reconnect anytime in Job Radar.',
            [[button('Notifications →', root + '/connections?section=notifications')]],
            None,
        )
        _reply_intent(store, bot_key, update_id, owner['user_id'], 'disconnect', clock, sender['id'], reply)
        return callback_id
    reply = telegram_tracking.callback(store, owner, value, root, clock)
    if reply is None:
        return
    _reply_intent(store, bot_key, update_id, owner['user_id'], 'track', clock, sender['id'], reply)
    return callback_id


def accept_update(store, vault, bot_key, update, origin, clock):
    """The dedup record, mutation and reply intent commit with the cursor."""
    update_id = update.get("update_id")
    if type(update_id) is not int or not 0<=update_id<2**63-1:
        return
    with store.transaction():

        state = store.db.execute("SELECT username,next_update FROM telegram_bot_state WHERE bot_key=?", (bot_key,)).fetchone()
        if not state or update_id < state["next_update"]:
            return
        store.db.execute("UPDATE telegram_bot_state SET next_update=max(next_update,?) WHERE bot_key=?", (update_id+1, bot_key))
        if 'callback_query' in update:
            return _track_callback(store, vault, bot_key, update_id, update['callback_query'], origin, clock)
        message = update.get("message")
        if not isinstance(message, dict) or any(k in message for k in ("forward_origin", "forward_date", "via_bot")):
            return
        chat, sender = message.get("chat"), message.get("from")
        if not isinstance(chat, dict) or not isinstance(sender, dict):
            return
        sent_at = message.get("date")
        if (chat.get("type") != "private" or type(sender.get("id")) is not int or not 0<sender['id']<10**20 or sender.get("id") != chat.get("id")
                or sender.get("is_bot") is not False or type(sent_at) is not int or not -CLOCK_SKEW <= clock-sent_at <= MAX_AGE):
            return
        text = message.get("text", "")
        if not isinstance(text, str) or len(text) > 4096:
            return
        link_match=re.fullmatch(r'/start(?:@([A-Za-z0-9_]{1,32}))? ([A-Za-z0-9_-]{43})',text.strip())
        if link_match:
            entities=message.get('entities',[])
            command_length=len(text.strip().split(' ',1)[0])
            if not isinstance(entities,list) or not any(isinstance(e,dict) and e.get('type')=='bot_command' and e.get('offset')==0 and e.get('length')==command_length for e in entities):
                return
            if link_match[1] and link_match[1].casefold()!=(state['username'] or '').casefold():
                return
            link=store.db.execute('SELECT l.* FROM telegram_links l JOIN users u ON u.id=l.user_id WHERE l.bot_key=? AND l.code_hash=? AND l.expires_at>? AND u.active=1',(bot_key,digest(link_match[2]),clock)).fetchone()
            if not link or sent_at < int(link['created_at']) - CLOCK_SKEW:
                return
            resolved = shared_telegram.resolve_bot(store, vault, link['user_id'])
            if not resolved or resolved['bot_key'] != bot_key:
                return
            # One private Telegram identity cannot silently take over another account's binding.
            if _has_chat_collision(store, vault, bot_key, sender['id'], link['user_id'], mode=resolved['mode']):
                store.db.execute(
                    "UPDATE telegram_links SET error='chat_already_linked' WHERE user_id=? AND code_hash=?",
                    (link['user_id'], link['code_hash']),
                )
                existing_owner = authorize(store, vault, bot_key, sender['id'])
                if existing_owner and not store.db.execute(
                    "SELECT 1 FROM telegram_command_updates WHERE bot_key=? AND update_id=?",
                    (bot_key, update_id),
                ).fetchone():
                    root = run_url(origin, 'placeholder').rsplit('/runs/', 1)[0]
                    _reply_intent(
                        store, bot_key, update_id, existing_owner['user_id'], 'link_conflict', clock, sender['id'],
                        (
                            '<b>This Telegram account is already connected to another Job Radar account.</b>\n'
                            'Disconnect it first with /settings (or from Notifications on that account), then tap <b>Connect Telegram</b> again.',
                            [
                                [{"text": "Disconnect Telegram", "callback_data": "settings:disconnect"}],
                                [button("Notifications →", root + "/connections?section=notifications")],
                            ],
                            None,
                        ),
                    )
                return
            settings=store.settings(link['user_id'])
            settings.telegram_command_user=str(sender['id'])
            if resolved['mode'] == 'managed':
                settings.telegram_mode = 'managed'
                settings.telegram_chat = str(sender['id'])
            elif not settings.telegram_chat.startswith('-'):
                settings.telegram_chat=str(sender['id'])
            settings.telegram_commands_enabled=True
            settings.telegram_enabled=True
            settings.notifications_configured=True
            store.save_settings(link['user_id'], settings)
            store.db.execute('INSERT INTO telegram_command_accounts VALUES (?,?,?,?,NULL) ON CONFLICT(user_id) DO UPDATE SET bot_key=excluded.bot_key,controller_id=excluded.controller_id,activated_at=excluded.activated_at,error=NULL',(link['user_id'],bot_key,str(sender['id']),min(clock,sent_at)))
            store.db.execute('DELETE FROM telegram_links WHERE user_id=? AND code_hash=?',(link['user_id'],link['code_hash']))
            root=run_url(origin,'placeholder').rsplit('/runs/',1)[0]
            payload={'chat_id':str(sender['id']),'text':'<b>Telegram connected.</b>\nYour private chat is linked. Commands (/run, /track, /links, /history, /settings, /help) and pipeline run notifications are now active. Adjust notification filters anytime in Job Radar.','parse_mode':'HTML','link_preview_options':{'is_disabled':True}}
            safe=_safe_keyboard([[button('Open Inbox →',root+'/'),button('Notifications →',root+'/connections?section=notifications')]])
            if safe:
                payload['reply_markup']={'inline_keyboard':safe}
            store.db.execute('INSERT INTO telegram_command_updates (bot_key,update_id,user_id,command,received_at,reply_json) VALUES (?,?,?,?,?,?)',(bot_key,update_id,link['user_id'],'link',clock,json.dumps(payload)))
            return
        command, argument = None, ''
        if text.startswith('/'):
            match = re.fullmatch(r"/([a-zA-Z_]{1,32})(?:@([a-zA-Z0-9_]{1,32}))?(?:\s+([\s\S]*))?", text)
            entities = message.get('entities', [])
            if not match or not isinstance(entities, list):
                return
            token_length = len(text.split(None, 1)[0])
            if not any(isinstance(e, dict) and e.get('type') == 'bot_command' and e.get('offset') == 0 and e.get('length') == token_length for e in entities):
                return
            if match[2] and match[2].casefold() != (state['username'] or '').casefold():
                return
            command, argument = match[1].lower(), (match[3] or '').strip()
            if argument and command != 'track':
                return
        owner = authorize(store, vault, bot_key, sender["id"])
        if not owner or sent_at < int(owner["activated_at"]):
            return
        if store.db.execute("SELECT 1 FROM telegram_command_updates WHERE bot_key=? AND update_id=?", (bot_key, update_id)).fetchone():
            return
        reply = telegram_tracking.message(store, owner, command, argument, text, sent_at, clock)
        if reply is None:
            if command is None:
                return
            reply = command_reply(store, owner['user_id'], command, origin, clock, sender['id'])
        _reply_intent(store, bot_key, update_id, owner['user_id'], command or 'track', clock, sender['id'], reply)


class BotAPIError(Exception):
    def __init__(self, code):
        self.code = code


async def api(client, token, method, body):
    from job_radar.platform.security import is_safe_secret_value
    if not is_safe_secret_value("telegram", token):
        raise BotAPIError("unauthorized")
    try:
        from job_radar.platform.telegram_transport import async_post, MAX_RESPONSE, MAX_POLL_RESPONSE
        status, data = await async_post(client, f"https://api.telegram.org/bot{token}/{method}", body,
                                       limit=MAX_POLL_RESPONSE if method == 'getUpdates' else MAX_RESPONSE)
        if status != 200:
            code = "polling_conflict" if status == 409 else "unauthorized" if status == 401 else "telegram_http_error"
            raise BotAPIError(code)
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise BotAPIError("invalid_response")
        return data["result"]
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError, TimeoutError):
        raise BotAPIError("network_or_response_error") from None


async def send_replies(store, vault, bot_key, token, client):
    rows = store.db.execute("SELECT * FROM telegram_command_updates WHERE bot_key=? AND status='queued' ORDER BY update_id LIMIT 3", (bot_key,)).fetchall()
    for row in rows:
        payload = json.loads(row["reply_json"])
        if row["command"] == "disconnect":
            active = store.db.execute("SELECT 1 FROM users WHERE id=? AND active=1", (row["user_id"],)).fetchone()
            if not active:
                with store.transaction():
                    store.db.execute("UPDATE telegram_command_updates SET status='failed' WHERE bot_key=? AND update_id=? AND status='queued'", (bot_key, row["update_id"]))
                continue
        else:
            owner = authorize(store, vault, bot_key, payload["chat_id"])
            if not owner or owner["user_id"] != row["user_id"]:
                with store.transaction():
                    store.db.execute("UPDATE telegram_command_updates SET status='failed' WHERE bot_key=? AND update_id=? AND status='queued'", (bot_key, row["update_id"]))
                continue
        with store.transaction():
            claim = store.db.execute("UPDATE telegram_command_updates SET status='sending' WHERE bot_key=? AND update_id=? AND status='queued'", (bot_key, row["update_id"]))
        if not claim.rowcount:
            continue
        status, message_id = "uncertain", None
        try:
            result = await api(client, token, "sendMessage", payload)
            if not isinstance(result, dict) or type(result.get("message_id")) is not int or result["message_id"] <= 0:
                raise BotAPIError("invalid_response")
            status, message_id = "sent", str(result["message_id"])
        except BotAPIError:
            pass  # Replies are never replayed automatically; the queued run stays valid.
        with store.transaction():
            store.db.execute("UPDATE telegram_command_updates SET status=?,message_id=? WHERE bot_key=? AND update_id=?", (status, message_id, bot_key, row["update_id"]))
        if status != "sent":
            break


async def poll_bot(store, vault, bot_key, token, client, origin, clock=None, *, synced_commands=None):
    timestamp = time.time() if clock is None else clock
    state = store.db.execute("SELECT * FROM telegram_bot_state WHERE bot_key=?", (bot_key,)).fetchone()
    if state["next_attempt"] > timestamp:
        return
    try:
        if not state["initialized"]:
            webhook = await api(client, token, "getWebhookInfo", {})
            if not isinstance(webhook, dict) or webhook.get("url"):
                raise BotAPIError("webhook_active")
            identity = await api(client, token, "getMe", {})
            if not isinstance(identity, dict) or type(identity.get("id")) is not int or not isinstance(identity.get("username"), str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,32}", identity["username"]):
                raise BotAPIError("invalid_response")
            await api(client, token, "setMyCommands", {"commands": COMMANDS, "scope": {"type": "all_private_chats"}})
            with store.transaction():
                store.db.execute("UPDATE telegram_bot_state SET initialized=1,bot_id=?,username=? WHERE bot_key=?", (identity["id"], identity["username"], bot_key))
            if synced_commands is not None:
                synced_commands.add(bot_key)
        elif synced_commands is not None and bot_key not in synced_commands:
            await api(client, token, "setMyCommands", {"commands": COMMANDS, "scope": {"type": "all_private_chats"}})
            synced_commands.add(bot_key)
        updates = await api(client, token, "getUpdates", {"offset": state["next_update"], "limit": 20, "timeout": 5, "allowed_updates": ["message", "callback_query"]})
        if not isinstance(updates, list):
            raise BotAPIError("invalid_response")
        for update in sorted((u for u in updates if isinstance(u, dict) and type(u.get("update_id")) is int), key=lambda u:u["update_id"]):
            callback_id = accept_update(store, vault, bot_key, update, origin, time.time() if clock is None else clock)
            if callback_id:
                try:
                    await api(client, token, 'answerCallbackQuery', {'callback_query_id': callback_id})
                except BotAPIError:
                    pass  # The local mutation/reply are already durable.
        await send_replies(store, vault, bot_key, token, client)
        with store.transaction():
            store.db.execute("UPDATE telegram_bot_state SET error=NULL,last_poll=?,next_attempt=0 WHERE bot_key=?", (time.time(), bot_key))
    except BotAPIError as exc:
        with store.transaction():
            store.db.execute("UPDATE telegram_bot_state SET error=?,last_poll=?,next_attempt=? WHERE bot_key=?", (exc.code, time.time(), time.time()+30, bot_key))
        if exc.code == "unauthorized":
            shared_rev = store.app_secret_status(shared_telegram.SECRET_KIND)
            if shared_rev:
                try:
                    shared_tok = store.app_secret(shared_telegram.SECRET_KIND, vault)
                except ValueError:
                    shared_tok = None
                if shared_tok and digest(shared_tok) == bot_key:
                    shared_telegram.mark_check_status(store, shared_rev, "invalid")
        from job_radar.platform import telemetry
        telemetry.emit("web", "telegram.poll_error", level="warning", db_path=getattr(store, "path", None), store=store, code=exc.code)


async def listen(db_path, key_path, stopping):
    origin = os.getenv("JOB_RADAR_PUBLIC_ORIGIN") or "http://localhost:8805"
    # Validate before any bot can be used for command-triggered work.
    run_url(origin, "placeholder")
    from job_radar.platform import telemetry
    with Store(db_path) as store:
        vault = Vault(key_path)
        with store.transaction():
            store.db.execute("UPDATE telegram_command_updates SET status='uncertain' WHERE status='sending'")
        synced_commands = set()
        last_heartbeat = 0.0
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10, connect=5),
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            while not stopping.is_set():
                accounts = enabled_accounts(store, vault)
                synchronize(store, accounts, time.time())
                bots = {a["bot_key"]: a["token"] for a in accounts}
                now_stamp = time.time()
                if now_stamp - last_heartbeat >= 60:
                    last_heartbeat = now_stamp
                    telemetry.touch_heartbeat("web", store=store, status="ok")
                    telemetry.touch_heartbeat("telegram_listener", store=store, status="ok", meta={"bots": len(bots)})
                results = await asyncio.gather(
                    *(poll_bot(store, vault, key, token, client, origin, synced_commands=synced_commands) for key, token in bots.items()),
                    return_exceptions=True,
                )
                for key, outcome in zip(bots.keys(), results):
                    if isinstance(outcome, Exception) and not isinstance(outcome, asyncio.CancelledError):
                        with store.transaction():
                            store.db.execute(
                                "UPDATE telegram_bot_state SET error=?,last_poll=?,next_attempt=? WHERE bot_key=?",
                                ("poll_error", time.time(), time.time() + 30, key),
                            )
                        logger.warning("Telegram bot poll isolated error: %s", type(outcome).__name__)
                        telemetry.emit("web", "telegram.poll_error", level="warning", db_path=getattr(store, "path", None), store=store, code="poll_error", exc=outcome)
                for _ in range(10):
                    if stopping.is_set():
                        break
                    await asyncio.sleep(.1)


async def listen_until_stopped(db_path, key_path, stopping):
    task = asyncio.create_task(listen(db_path, key_path, stopping))
    try:
        while not stopping.is_set() and not task.done():
            await asyncio.sleep(.1)
        if task.done():
            await task  # Let the runner safely restart after internal failures.
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@contextmanager
def listener_thread(db_path, key_path):
    stopping = threading.Event()
    def runner():
        while not stopping.is_set():
            try:
                asyncio.run(listen_until_stopped(db_path, key_path, stopping))
            except Exception as exc:
                # Never log third-party exception text: bot URLs contain tokens.
                logger.warning("Telegram listener error: %s", type(exc).__name__)
                from job_radar.platform import telemetry
                telemetry.emit("web", "telegram.listener_error", level="error", db_path=db_path, exc=exc)
                stopping.wait(5)
    thread = threading.Thread(target=runner, name="telegram-commands", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopping.set()
        # SQLite can be inside a synchronous busy wait when cancellation is
        # requested. Keep the listener lock until that connection has closed.
        thread.join()


@contextmanager
def command_listener(db_path, key_path):
    """The serving process drains commands before deployment checks active work."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with open(str(db_path) + ".telegram.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A Telegram listener already owns this database") from None
        with listener_thread(db_path, key_path):
            yield
