"""Explicit, bounded credential metadata checks; never makes AI generations."""
import asyncio
import re
import math
from datetime import UTC, datetime

import httpx
from job_radar.platform.provider_protocol import object_json

MAX_RESPONSE=65536
TOTAL_TIMEOUT=12


async def check(kind,token,transport=None):
    if kind not in {'openrouter','telegram'}:
        return {'status':'unavailable'}
    if not isinstance(token,str) or any(ord(c)<33 or ord(c)>126 for c in token) or kind=='telegram' and not re.fullmatch(r'[0-9]{1,20}:[A-Za-z0-9_-]{20,200}',token):
        return {'status':'invalid'}
    url='https://openrouter.ai/api/v1/key' if kind=='openrouter' else f'https://api.telegram.org/bot{token}/getMe'
    headers={'Accept-Encoding':'identity'}
    if kind=='openrouter':
        headers['Authorization']='Bearer '+token
    try:
        async with asyncio.timeout(TOTAL_TIMEOUT), httpx.AsyncClient(transport=transport,timeout=httpx.Timeout(10,connect=5),follow_redirects=False,trust_env=False) as client:
            async with client.stream('GET' if kind=='openrouter' else 'POST',url,headers=headers) as response:
                if kind == 'telegram' and response.status_code in {401,403}:
                    return {'status':'invalid'}
                if response.status_code not in {200,401,402,403} or response.headers.get('content-encoding','identity').lower() not in {'','identity'}:
                    return {'status':'unavailable'}
                content=bytearray()
                if response.is_stream_consumed:
                    if len(response.content)>MAX_RESPONSE:
                        return {'status':'unavailable'}
                    content.extend(response.content)
                else:
                    async for chunk in response.aiter_raw(chunk_size=8192):
                        if len(content)+len(chunk)>MAX_RESPONSE:
                            return {'status':'unavailable'}
                        content.extend(chunk)
                try:
                    data=object_json(content.decode('utf-8'))
                except (ValueError, UnicodeError):
                    if kind == 'openrouter' and response.status_code in {401,402,403}:
                        from job_radar.platform.run_alerts import openrouter_failure
                        return {'status': FAILURE_STATUSES.get(openrouter_failure(response.status_code), 'unavailable')}
                    raise
        if not isinstance(data,dict):
            return {'status':'unavailable'}
        if kind=='openrouter':
            if response.status_code != 200 or data.get('error') is not None:
                from job_radar.platform.run_alerts import openrouter_failure
                return {'status': FAILURE_STATUSES.get(openrouter_failure(response.status_code, data), 'unavailable')}
            details = data.get('data')
            if not isinstance(details, dict):
                return {'status':'unavailable'}
            if details.get('expires_at') is not None:
                expiry = datetime.fromisoformat(details['expires_at'])
                if expiry.tzinfo is None:
                    return {'status':'unavailable'}
                if expiry <= datetime.now(UTC):
                    return {'status':'expired'}
            remaining = details.get('limit_remaining')
            if type(remaining) in {int, float} and math.isfinite(remaining) and remaining <= 0:
                return {'status':'budget_exhausted'}
            budget = details.get('effective_budget')
            remaining = budget.get('remaining_usd') if isinstance(budget, dict) else None
            if type(remaining) in {int, float} and math.isfinite(remaining) and remaining <= 0:
                return {'status':'budget_exhausted'}
            return {'status':'valid'}
        if data.get('ok') is not True:
            return {'status':'invalid' if data.get('error_code') in {401,403} else 'unavailable'}
        identity=data.get('result')
        if not isinstance(identity,dict) or type(identity.get('id')) is not int or identity.get('is_bot') is not True or not isinstance(identity.get('username'),str) or not re.fullmatch(r'[A-Za-z0-9_]{1,32}',identity['username']):
            return {'status':'unavailable'}
        return {'status':'valid','username':identity['username'],'bot_id':identity['id']}
    except (httpx.HTTPError,TimeoutError,ValueError,TypeError,RecursionError,UnicodeError,OverflowError):
        return {'status':'unavailable'}


FAILURE_STATUSES = {
    'openrouter_invalid': 'invalid', 'openrouter_expired': 'expired',
    'openrouter_credit': 'insufficient_funds', 'openrouter_limit': 'budget_exhausted',
    'openrouter_forbidden': 'blocked',
}


def record_failure(store, user_id, revision, code):
    status = FAILURE_STATUSES.get(code)
    if status and revision:
        from job_radar.storage.repository import now
        with store.transaction():
            if store.secret_status(user_id).get('openrouter') == revision:
                store.db.execute('INSERT INTO connection_checks VALUES (?,?,?,?,?) ON CONFLICT(user_id,kind) DO UPDATE SET secret_updated_at=excluded.secret_updated_at,status=excluded.status,checked_at=excluded.checked_at',
                                 (user_id, 'openrouter', revision, status, now()))


def record_success(store, user_id, revision):
    # A successful paid request clears a previous failure, not a metadata check.
    with store.transaction():
        store.db.execute("DELETE FROM connection_checks WHERE user_id=? AND kind='openrouter' AND secret_updated_at=? AND status IN ('invalid','expired','insufficient_funds','budget_exhausted','blocked')", (user_id, revision))
