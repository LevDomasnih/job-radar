"""Authenticated bounded multipart uploads; parsing never runs in the web container."""
import asyncio

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from job_radar.platform import cv, telemetry
from job_radar.platform.cv_contract import CVError, ERRORS, MAX_UPLOAD
from job_radar.platform.store import Store


def install(app, db_path, vault, form, auth, preference_page, public_origin=''):
    slots = asyncio.BoundedSemaphore(3)
    owners = set()

    def show_error(request, message, status=400):
        request.state.errors = {'form': message}
        response = preference_page(request, force_section='cv')
        response.status_code = status
        return response

    def process(owner, expected, name, data):
        with Store(db_path) as store:
            cv.attempt(store, owner)
            current = cv.metadata(store, owner)
            if expected != (current['revision'] if current else 'none'):
                raise CVError('Your CV changed in another tab. Reload before replacing it.')
        name = cv.filename(name)
        try:
            result = cv.parse(name.rsplit('.', 1)[1].lower(), data)
            telemetry.touch_heartbeat('cv_parser', db_path=db_path, status='ok')
        except CVError as exc:
            if str(exc) == ERRORS['unavailable']:
                telemetry.touch_heartbeat('cv_parser', db_path=db_path, status='error')
                telemetry.emit('web', 'cv.sandbox_error', level='error', db_path=db_path, user_id=owner, vault=vault, code='cv_unavailable')
            raise
        with Store(db_path) as store:
            cv.replace(store, vault, owner, expected, name, data, result)

    @app.post('/preferences/cv/upload')
    async def upload(request: Request):
        user = auth(request)
        origin = request.headers.get('origin')
        if origin and origin != (public_origin or str(request.base_url).rstrip('/')):
            raise HTTPException(403, 'Origin check failed')
        if user['id'] in owners:
            raise HTTPException(429, 'CV processing is busy. Try again shortly.')
        owners.add(user['id'])
        parsed = None
        try:
            # Bound actual streamed bytes, including chunked requests,
            # before the multipart parser can spool anything to disk.
            chunks, count = [], 0
            async with asyncio.timeout(20):
                async for part in request.stream():
                    count += len(part)
                    if count > MAX_UPLOAD+16000: raise HTTPException(413, ERRORS['size'])
                    chunks.append(part)
            request._body = b''.join(chunks)
            chunks.clear()
            parsed = await form(request, uploads=True)
            uploaded = parsed.get('cv_file')
            if not isinstance(uploaded, UploadFile): raise CVError(ERRORS['format'])
            revision = str(parsed.get('revision', ''))
            filename = uploaded.filename
            data = await uploaded.read(MAX_UPLOAD+1)
            # Release spooled /tmp multipart file and raw body bytes immediately before waiting on parser slots.
            await parsed.close()
            parsed = None
            request._body = b''
            if hasattr(request, '_form'):
                request._form = None
            if not 0 < len(data) <= MAX_UPLOAD: raise HTTPException(413, ERRORS['size'])
            try:
                await asyncio.wait_for(slots.acquire(), timeout=8.0)
            except TimeoutError:
                raise HTTPException(429, 'CV processing is busy. Try again shortly.') from None
            try:
                await run_in_threadpool(process, user['id'], revision, filename, data)
            finally:
                slots.release()
        except TimeoutError:
            return await run_in_threadpool(show_error, request, 'Upload timed out. Try again.', 408)
        except CVError as exc:
            return await run_in_threadpool(show_error, request, str(exc), 409 if 'another tab' in str(exc) else 400)
        finally:
            cleanup = parsed if parsed is not None else getattr(request, '_form', None)
            try:
                if cleanup is not None: await cleanup.close()
            finally:
                owners.discard(user['id'])
        return RedirectResponse('/preferences/cv?saved=1', 303)

    @app.post('/preferences/cv/remove')
    async def remove(request: Request):
        user = auth(request)
        data = await form(request)
        def erase():
            with Store(db_path) as store:
                cv.remove(store, user['id'], str(data.get('revision', '')))
        try:
            await run_in_threadpool(erase)
        except CVError as exc:
            return await run_in_threadpool(show_error, request, str(exc), 409)
        return RedirectResponse('/preferences/cv?saved=1', 303)
