"""Bounded form input and admission for synchronous password operations."""
import asyncio
from contextlib import asynccontextmanager

from fastapi import HTTPException, Request

FORM_SECONDS = 20

async def read_form(request: Request, *, uploads=False):
    location = request.url.path == '/preferences/location'
    if uploads and request.url.path == '/admin/telegram-bot/icon':
        limit = 2 * 1024 * 1024 + 16000
    else:
        limit = 5 * 1024 * 1024 + 16000 if uploads else 128000
    fields = 8 if uploads else 900 if location else 300
    chunks, received = [], 0
    try:
        async with asyncio.timeout(FORM_SECONDS):
            async for chunk in request.stream():
                received += len(chunk)
                if received > limit:
                    raise HTTPException(413, 'Request too large')
                chunks.append(chunk)
            request._body = b''.join(chunks)
            data = await request.form(max_fields=fields, max_files=1 if uploads else 0,
                                      max_part_size=2048 if uploads else 128000)
    except TimeoutError:
        raise HTTPException(408, 'Request timed out. Try again.') from None
    # Starlette's URL-encoded parser does not enforce max_fields.
    if len(data.multi_items()) > fields:
        await data.close()
        raise HTTPException(400, 'Too many form fields')
    return data


class Forms:
    def __init__(self, form):
        self.form = form
        self.password_slots = asyncio.BoundedSemaphore(2)

    async def authenticated(self, request: Request):
        return await self.form(request)

    async def authenticated_upload(self, request: Request):
        return await self.form(request, True, uploads=True)

    async def anonymous(self, request: Request):
        return await self.form(request, False)

    @asynccontextmanager
    async def password_slot(self, *, timeout: float = 1.5):
        try:
            await asyncio.wait_for(self.password_slots.acquire(), timeout=timeout)
        except TimeoutError:
            raise HTTPException(429, 'Password verification is busy. Try again shortly.') from None
        try:
            yield
        finally:
            self.password_slots.release()

    @asynccontextmanager
    async def password(self, request, authenticated, *, uploads=False):
        data = await self.form(request, authenticated, uploads=uploads)
        async with self.password_slot():
            yield data

    async def authenticated_password(self, request: Request):
        async with self.password(request, True) as data:
            yield data

    async def authenticated_password_upload(self, request: Request):
        async with self.password(request, True, uploads=True) as data:
            yield data

    async def anonymous_password(self, request: Request):
        async with self.password(request, False) as data:
            yield data
