"""Authenticated, bounded city autocomplete; no provider credentials."""
import asyncio
import json
import sqlite3
import time
from collections import OrderedDict

import httpx
from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from job_radar.platform.locations import Place


def install(app, auth):
    slots=asyncio.BoundedSemaphore(4)
    recent=OrderedDict()
    city_cache=OrderedDict()
    owners=set()
    cache_ttl=86400.0
    cache_max=2000

    def _freehire_cooling_down():
        db_path = getattr(app.state, 'db_path', None)
        if not db_path or str(db_path) == ':memory:':
            return False
        try:
            from job_radar.platform import diagnostics, rate_limits
            conn = diagnostics.open_readonly(db_path)
            try:
                return rate_limits.cooldown_remaining(conn, rate_limits.FREEHIRE_PROVIDER) > 0
            finally:
                conn.close()
        except (sqlite3.Error, OSError):
            return False

    @app.get('/locations/suggest')
    async def suggest(request:Request):
        user=auth(request)
        query=request.query_params.get('q','').strip()
        if not 2<=len(query)<=80 or any(ord(c)<32 or c in ',;·' for c in query):
            raise HTTPException(400,'Use a city prefix between 2 and 80 characters.')
        now=time.monotonic()
        calls=[t for t in recent.pop(user['id'],[]) if t>now-60]
        limited=len(calls)>=60 or slots.locked() or user['id'] in owners
        recent[user['id']]=calls if limited else calls+[now]
        while len(recent)>2000:recent.popitem(last=False)
        if limited:return JSONResponse({'cities':[],'available':False},status_code=429)
        cache_key=query.casefold()
        cached=city_cache.get(cache_key)
        if cached is not None:
            expires_at, cached_values = cached
            if expires_at > now:
                city_cache.move_to_end(cache_key)
                return JSONResponse({'cities':list(cached_values),'available':True})
            city_cache.pop(cache_key, None)
        if await run_in_threadpool(_freehire_cooling_down):
            return JSONResponse({'cities':[],'available':False})
        owners.add(user['id'])
        try:
            async with slots, asyncio.timeout(4):
                async with httpx.AsyncClient(timeout=httpx.Timeout(3,connect=2),trust_env=False,follow_redirects=False) as client:
                    async with client.stream('GET','https://freehire.me/api/v1/geo/cities',params={'q':query},
                            headers={'Accept':'application/json','Accept-Encoding':'identity'}) as response:
                        if response.status_code!=200 or response.headers.get('content-encoding','identity')!='identity':raise ValueError
                        body=bytearray()
                        chunks=response.aiter_bytes() if response.is_stream_consumed else response.aiter_raw()
                        async for part in chunks:
                            body.extend(part)
                            if len(body)>65536:raise ValueError
                    payload=json.loads(body)
                    if not isinstance(payload,dict) or not isinstance(payload.get('data'),list) or len(payload['data'])>100:raise ValueError
                    values=[]
                    for item in payload['data'][:20]:
                        if not isinstance(item,dict) or not isinstance(item.get('value'),str) or not isinstance(item.get('country'),str):raise ValueError
                        choice=Place(kind='city',value=item['value'],country=item['country'])
                        if not choice.country:raise ValueError
                        label=choice.label()
                        if label not in values:values.append(label)
                    city_cache[cache_key]=(now+cache_ttl, tuple(values))
                    while len(city_cache)>cache_max:city_cache.popitem(last=False)
                    return JSONResponse({'cities':values,'available':True})
        except (ValueError,TypeError,KeyError,OSError,httpx.HTTPError,TimeoutError):
            return JSONResponse({'cities':[],'available':False})
        finally:
            owners.discard(user['id'])
