"""Durable opt-in Telegram notifications to admins for new pending registrations."""
from html import escape
import os
import time
import uuid

import httpx

from job_radar.platform import shared_telegram, telegram_transport
from job_radar.platform.telegram import http_url
from job_radar.storage.repository import now


def _admin_chat(settings) -> str:
    return (settings.telegram_chat or settings.telegram_command_user or '').strip()


def enqueue_pending_approval(store, applicant_id: str) -> int:
    """Queue one Telegram alert per opted-in active admin with a connected bot.

    Must be called inside the caller's write transaction.
    """
    admins = store.db.execute(
        """SELECT u.id FROM users u
           WHERE u.is_admin=1 AND u.active=1 AND u.approval_status='approved' AND u.id!=?""",
        (applicant_id,),
    ).fetchall()
    stamp = now()
    queued = 0
    for row in admins:
        admin_id = row['id']
        settings = store.settings(admin_id)
        if not settings.admin_pending_approval_telegram or not _admin_chat(settings):
            continue
        if not shared_telegram.is_usable(store, admin_id, settings):
            continue
        cursor = store.db.execute(
            """INSERT OR IGNORE INTO admin_pending_notifications
               (id, user_id, applicant_id, status, attempts, next_attempt_at, created_at, updated_at)
               VALUES (?, ?, ?, 'queued', 0, 0, ?, ?)""",
            (str(uuid.uuid4()), admin_id, applicant_id, stamp, stamp),
        )
        queued += cursor.rowcount
    return queued


def recover(store) -> None:
    """Mark in-flight Telegram sends uncertain on restart; never replay implicitly."""
    with store.transaction():
        store.db.execute(
            "UPDATE admin_pending_notifications SET status='uncertain', updated_at=? WHERE status='sending'",
            (now(),),
        )


def _message_payload(chat_id: str, emails: list[str], total: int) -> dict:
    origin = http_url(os.getenv('JOB_RADAR_PUBLIC_ORIGIN') or 'http://localhost:8805')
    header = f'<b>Pending approval ({total})</b>' if total > 1 else '<b>Pending approval</b>'
    lines = [header, *(f'• <code>{escape(addr)}</code>' for addr in emails[:20])]
    if total > 20:
        lines.append(f'…and {total - 20} more')
    body = {
        'chat_id': chat_id,
        'text': '\n'.join(lines),
        'parse_mode': 'HTML',
        'disable_web_page_preview': True,
    }
    if origin and origin.startswith('https://'):
        body['reply_markup'] = {
            'inline_keyboard': [[{'text': 'Review pending approvals →', 'url': origin.rstrip('/') + '/admin?view=pending'}]]
        }
    return body


def process_one(store, vault, client=None) -> bool:
    """Claim and send at most one due pending-approval admin Telegram notification."""
    stamp = time.time()
    if not store.db.execute(
        "SELECT 1 FROM admin_pending_notifications WHERE status='queued' AND next_attempt_at<=? LIMIT 1",
        (stamp,),
    ).fetchone():
        return False
    token = None
    chat_id = ''
    payload = None
    row_id = None
    attempts = 0
    with store.transaction():
        row = store.db.execute(
            """SELECT id, user_id, applicant_id, attempts FROM admin_pending_notifications
               WHERE status='queued' AND next_attempt_at<=? ORDER BY created_at LIMIT 1""",
            (stamp,),
        ).fetchone()
        if not row:
            return False
        row_id = row['id']
        attempts = row['attempts']
        admin = store.db.execute(
            "SELECT id FROM users WHERE id=? AND is_admin=1 AND active=1 AND approval_status='approved'",
            (row['user_id'],),
        ).fetchone()
        applicant = store.db.execute(
            """SELECT u.email, u.password_enabled,
                      EXISTS(SELECT 1 FROM google_identities g WHERE g.user_id=u.id) AS google_linked
               FROM users u
               WHERE u.id=? AND u.approval_status='pending' AND u.email_verified_at IS NOT NULL""",
            (row['applicant_id'],),
        ).fetchone()
        if not admin or not applicant:
            store.db.execute(
                "UPDATE admin_pending_notifications SET status='cancelled', updated_at=? WHERE id=?",
                (now(), row_id),
            )
            return True
        settings = store.settings(row['user_id'])
        chat_id = _admin_chat(settings)
        bot_info = shared_telegram.resolve_bot(store, vault, row['user_id'], settings)
        token = bot_info['token'] if bot_info else None
        if bot_info and bot_info['mode'] == 'managed' and not shared_telegram.is_private_chat_id(chat_id):
            token = None
        if not settings.admin_pending_approval_telegram or not chat_id or not token:
            store.db.execute(
                "UPDATE admin_pending_notifications SET status='cancelled', updated_at=? WHERE id=?",
                (now(), row_id),
            )
            return True
        pending_count = store.db.execute(
            "SELECT count(*) FROM users WHERE approval_status='pending' AND email_verified_at IS NOT NULL"
        ).fetchone()[0]
        pending_emails = [
            r['email'] for r in store.db.execute(
                "SELECT email FROM users WHERE approval_status='pending' AND email_verified_at IS NOT NULL ORDER BY created_at DESC LIMIT 20"
            ).fetchall()
        ]
        payload = _message_payload(chat_id, pending_emails, pending_count)
        store.db.execute(
            "UPDATE admin_pending_notifications SET status='sending', attempts=attempts+1, updated_at=? WHERE id=?",
            (now(), row_id),
        )

    from job_radar.platform.security import is_safe_secret_value
    outcome = 'uncertain'
    try:
        if not is_safe_secret_value('telegram', token):
            outcome = 'failed'
        else:
            if client is not None:
                status_code, data = telegram_transport.post(client, f'https://api.telegram.org/bot{token}/sendMessage', payload)
            else:
                with httpx.Client(timeout=telegram_transport.REQUEST_SECONDS, follow_redirects=False, trust_env=False) as http:
                    status_code, data = telegram_transport.post(http, f'https://api.telegram.org/bot{token}/sendMessage', payload)
            if status_code == 200 and data.get('ok'):
                outcome = 'sent'
            elif status_code == 429 or status_code >= 500:
                outcome = 'queued' if attempts + 1 < 3 else 'failed'
            else:
                outcome = 'failed'
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError):
        outcome = 'uncertain'

    next_at = time.time() + 60 * (2 ** min(attempts, 2)) if outcome == 'queued' else 0
    with store.transaction():
        store.db.execute(
            "UPDATE admin_pending_notifications SET status=?, next_attempt_at=?, updated_at=? WHERE id=? AND status='sending'",
            (outcome, next_at, now(), row_id),
        )
    return True
