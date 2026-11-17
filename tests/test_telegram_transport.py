"""Offline transport bounds cover slow trickles and oversized Telegram replies."""
import asyncio
import time

import httpx
import pytest

from job_radar.platform import bot, telegram_transport as transport


class SyncReply(httpx.SyncByteStream):
    def __init__(self, slow=False):
        self.reads = 0
        self.slow = slow
        self.closed = False
    def __iter__(self):
        for _ in range(100):
            self.reads += 1
            if self.slow:time.sleep(.01)
            yield b'x' * 8192
    def close(self):self.closed = True


class AsyncReply(httpx.AsyncByteStream):
    def __init__(self, slow=False):
        self.reads = 0
        self.slow = slow
        self.closed = False
    async def __aiter__(self):
        for _ in range(100):
            self.reads += 1
            if self.slow:await asyncio.sleep(.01)
            yield b'x' * 8192
    async def aclose(self):self.closed = True


@pytest.mark.parametrize('slow', [False, True])
def test_sync_response_has_byte_and_total_time_limits(monkeypatch, slow):
    monkeypatch.setattr(transport, 'REQUEST_SECONDS', .025 if slow else 1)
    stream = SyncReply(slow)
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200, stream=stream))) as client:
        with pytest.raises(httpx.ReadTimeout if slow else ValueError):
            transport.post(client, 'https://api.telegram.org/botfake/sendMessage', {})
    assert stream.closed and stream.reads < 10


@pytest.mark.parametrize('slow', [False, True])
def test_bot_bounds_reply_and_returns_content_free_error(monkeypatch, slow):
    monkeypatch.setattr(transport, 'REQUEST_SECONDS', .025 if slow else 1)
    stream = AsyncReply(slow)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200, stream=stream))) as client:
            with pytest.raises(bot.BotAPIError) as error:
                await bot.api(client, 'private-token', 'getUpdates', {})
            assert error.value.code == 'network_or_response_error'
    asyncio.run(run())
    assert stream.closed and stream.reads <= transport.MAX_POLL_RESPONSE // 8192 + 1


def test_normal_full_unicode_poll_batch_fits_the_bounded_transport():
    updates = [{'update_id':i, 'message':{'text':'🙂'*4096}} for i in range(20)]
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200, json={'ok':True, 'result':updates}))) as client:
            assert await bot.api(client, 'fake-token', 'getUpdates', {}) == updates
    asyncio.run(run())


def test_deep_json_is_a_bounded_response_failure():
    response = httpx.Response(200)
    body = b'{"ok":true,"result":' + b'[' * 2000 + b'0' + b']' * 2000 + b'}'
    with pytest.raises(ValueError, match='Invalid Telegram response'):
        transport.decode(response, body)
