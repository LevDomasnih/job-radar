"""Regression coverage for the security and concurrency review findings."""
import asyncio
import threading
import time
from urllib.parse import urlencode

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from job_radar.platform import cv
from job_radar.platform.models import Assessment, Criterion, Finding, Settings, score
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.requests import read_form
from test_dashboard import platform, sign_in


def test_chunked_forms_enforce_bytes_and_urlencoded_field_counts(platform):
    async def run():
        app = create_app(*platform[:2])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as client:
            client.cookies.set('jr_login_csrf', 'proof')
            async def chunks(body):
                for offset in range(0, len(body), 8192):
                    yield body[offset:offset+8192]
            for body, status in [(b'csrf=proof&email='+b'x'*150000, 413),
                                 (urlencode([('csrf', 'proof')]+[('x', 'v')]*300).encode(), 400)]:
                response = await client.post('/forgot-password', content=chunks(body), headers={'Content-Type':'application/x-www-form-urlencoded'})
                assert response.status_code == status
    asyncio.run(run())


def test_form_receive_has_a_total_deadline(monkeypatch):
    from job_radar.web import requests
    from fastapi import HTTPException
    monkeypatch.setattr(requests, 'FORM_SECONDS', .02)
    async def run():
        async def receive():
            await asyncio.sleep(1)
            return {'type':'http.request', 'body':b'', 'more_body':False}
        request = Request({'type':'http', 'method':'POST', 'path':'/forgot-password', 'headers':[]}, receive)
        with pytest.raises(HTTPException) as error:
            await read_form(request)
        assert error.value.status_code == 408
    asyncio.run(run())


def test_password_work_is_off_loop_and_has_bounded_admission(platform, monkeypatch):
    import job_radar.web.login_routes as web
    entered = []
    release = threading.Event()
    def blocked(*args):
        entered.append(threading.get_ident())
        release.wait(5)
        return False
    monkeypatch.setattr(web, 'password_matches', blocked)
    async def run():
        app = create_app(*platform[:2])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as client:
            client.cookies.set('jr_login_csrf', 'proof')
            data = {'csrf':'proof', 'email':'alice@example.test', 'password':'synthetic-password'}
            tasks = [asyncio.create_task(client.post('/login', data=data)) for _ in range(2)]
            try:
                async with asyncio.timeout(2):
                    while len(entered) < 2:
                        await asyncio.sleep(.01)
                assert threading.get_ident() not in entered
                assert (await asyncio.wait_for(client.get('/healthz'), .5)).status_code == 200
                assert (await client.post('/login', data=data)).status_code == 429
            finally:
                release.set()
                await asyncio.gather(*tasks)
    asyncio.run(run())


def test_connection_save_preserves_a_cv_committed_after_the_initial_settings_read(platform, monkeypatch):
    db, key, alice, _ = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        original = Store.settings
        uploaded = False
        def interleaved(store, owner):
            nonlocal uploaded
            result = original(store, owner)
            if owner == alice and not uploaded:
                uploaded = True
                # Complete the independent upload between the preliminary read
                # and the route's transaction; no parser or network is involved.
                with Store(db) as other:
                    cv.replace(other, Vault(key), alice, cv.metadata(other,alice)['revision'], 'cv.docx', b'private-original', 'Private CV text with Python experience.')
            return result
        monkeypatch.setattr(Store, 'settings', interleaved)
        assert client.post('/connections/queue', data={'csrf':csrf, 'queue_backlog_percent':'10'}).status_code == 200
    with Store(db) as store:
        settings = store.settings(alice)
        assert uploaded and settings.cv_context and settings.snapshot_version == 1
        assert settings.queue_backlog_percent == 10
        assert cv.metadata(store, alice)


def test_settings_save_does_not_commit_its_callers_transaction(platform):
    db, _, alice, _ = platform
    with Store(db) as store:
        before = store.settings(alice)
        store.db.execute('BEGIN IMMEDIATE')
        store.save_settings(alice, before.model_copy(update={'queue_fresh_days':10}))
        assert store.db.in_transaction
        store.db.rollback()
        assert store.settings(alice) == before


@pytest.mark.parametrize('override,excluded,unmet,unknown', [
    (None, True, True, False), ('met', False, False, False),
    ('unknown', False, False, True), ('unmet', True, True, False)])
def test_manual_requirement_values_govern_exclusion(override, excluded, unmet, unknown):
    settings = Settings(auto_reject=True, criteria=[
        Criterion(id='required', name='Required', kind='requirement', instructions='Required condition'),
        Criterion(id='fit', name='Fit', kind='rating', instructions='Fit rating')])
    result = Assessment(findings=[Finding(criterion_id='required', value='unmet', confidence=.99), Finding(criterion_id='fit', value=8)])
    ranking = score(result.model_dump(), settings, {} if override is None else {'required':override})
    assert (ranking['status'] == 'excluded') == excluded
    assert bool(ranking['unmet']) == unmet
    assert bool(ranking['unknown']) == unknown
    assert ranking['match'] == (None if excluded else 8)


def test_collection_retry_checkpoints_refresh_health_outside_http_deadlines(platform, payload, monkeypatch):
    import signal
    from job_radar.api.client import FreehireClient
    from test_api import response
    db, _, alice, _ = platform
    checkpoints = []
    clock = [time.time()]
    started = clock[0]
    monkeypatch.setattr(time, 'time', lambda: clock[0])
    with Store(db) as store:
        run = store.enqueue(alice, 'collect')
        store.claim()
        def checkpoint():
            assert signal.getitimer(signal.ITIMER_REAL)[0] == 0
            assert not store.db.in_transaction
            store.progress(run, {'collected':0})
            checkpoints.append(store.db.execute('SELECT heartbeat FROM worker_state').fetchone()[0])
        calls = 0
        def reply(request):
            nonlocal calls
            calls += 1
            clock[0] += 70
            assert signal.getitimer(signal.ITIMER_REAL)[0] > 0
            return httpx.Response(503) if calls < 4 else response(request, payload)
        with FreehireClient(transport=httpx.MockTransport(reply), interval=0, sleep=lambda _:None, checkpoint=checkpoint) as client:
            client.page({'limit':1, 'offset':0})
        assert len(checkpoints) == 4 and checkpoints == sorted(checkpoints)
        assert time.time() - started > 180
        assert time.time() - checkpoints[-1] == 70
        assert store.db.execute('SELECT heartbeat FROM app_runs WHERE id=?', (run,)).fetchone()[0] == checkpoints[-1]
