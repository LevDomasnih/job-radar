"""Explicit, bounded credential metadata checks; never makes AI generations."""
import asyncio
import re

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
                if response.status_code in {401,403}:
                    return {'status':'invalid'}
                if response.status_code!=200 or response.headers.get('content-encoding','identity').lower() not in {'','identity'}:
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
                data=object_json(content.decode('utf-8'))
        if not isinstance(data,dict):
            return {'status':'unavailable'}
        if kind=='openrouter':
            return {'status':'valid'} if isinstance(data.get('data'),dict) else {'status':'unavailable'}
        if data.get('ok') is not True:
            return {'status':'invalid' if data.get('error_code') in {401,403} else 'unavailable'}
        identity=data.get('result')
        if not isinstance(identity,dict) or type(identity.get('id')) is not int or identity.get('is_bot') is not True or not isinstance(identity.get('username'),str) or not re.fullmatch(r'[A-Za-z0-9_]{1,32}',identity['username']):
            return {'status':'unavailable'}
        return {'status':'valid','username':identity['username']}
    except (httpx.HTTPError,TimeoutError,ValueError,TypeError,RecursionError,UnicodeError):
        return {'status':'unavailable'}
