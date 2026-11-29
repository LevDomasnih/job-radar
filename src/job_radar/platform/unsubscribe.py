"""Mailbox opt-out proofs grant no identity/access and never mutate on GET."""
import json
from html import escape

from cryptography.fernet import InvalidToken

from job_radar.storage.repository import now

PURPOSE='email-unsubscribe-v1'
UNSUBSCRIBE_TTL_SECONDS = 90 * 86400


def link(vault,user_id,email,origin):
    cipher=getattr(vault,'unsubscribe_fernet',None) or vault.fernet
    proof=cipher.encrypt(json.dumps([PURPOSE,user_id,email]).encode()).decode()
    return origin.rstrip('/')+'/email/unsubscribe?token='+proof


def owner(store,vault,token):
    try:
        if not isinstance(token,str) or not 1<=len(token)<=2048:raise ValueError
        raw=token.encode()
        primary=getattr(vault,'unsubscribe_fernet',None)
        decrypted=None
        if primary is not None:
            try:
                decrypted=primary.decrypt(raw,ttl=UNSUBSCRIBE_TTL_SECONDS)
            except InvalidToken:
                decrypted=None
        if decrypted is None:
            decrypted=vault.fernet.decrypt(raw,ttl=UNSUBSCRIBE_TTL_SECONDS)
        purpose,uid,email=json.loads(decrypted)
        if purpose!=PURPOSE or not isinstance(uid,str) or not isinstance(email,str):raise ValueError
        row=store.db.execute('SELECT id,email FROM users WHERE id=? AND email=?',(uid,email)).fetchone()
        if not row:raise ValueError
        return row
    except (InvalidToken,ValueError,TypeError,UnicodeError):
        raise ValueError('This unsubscribe link is invalid.') from None


def confirm(store,vault,token):
    with store.transaction():

        row=owner(store,vault,token)
        uid=row['id']
        store.db.execute('INSERT INTO email_opt_outs VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET recipient=excluded.recipient,created_at=excluded.created_at',(uid,row['email'],now()))
        # Preserve all unrelated preferences and raw historical snapshots.
        store.db.execute("UPDATE user_settings SET settings_json=json_set(settings_json,'$.email_enabled',json('false')),updated_at=?,revision=revision+1 WHERE user_id=?",(now(),uid))
        for table in ['email_deliveries','approval_emails']:
            store.db.execute(f"UPDATE {table} SET status='cancelled',updated_at=? WHERE user_id=? AND status='queued'",(now(),uid))
        from job_radar.platform.email_verification import cancel
        cancel(store,uid)


def footer(url):
    return ('\n\nUnsubscribe from Job Radar email: '+url+'\n',
            '<p style="margin:24px 0 0;font:14px/1.6 Arial,sans-serif">'
            f'<a href="{escape(url,quote=True)}" style="display:inline-block;padding:12px 18px;border:1px solid #777;border-radius:4px;color:#333;background:#fff;text-decoration:none">Unsubscribe</a></p>')
