"""Small Telegram JSON replies, bounded before decoding or JSON parsing."""
import asyncio

from job_radar.platform.deadlines import http_deadline
from job_radar.platform.provider_protocol import object_json

MAX_RESPONSE = 65536
MAX_POLL_RESPONSE = 512 * 1024  # Up to 20 messages, including Unicode and metadata.
REQUEST_SECONDS = 20


def decode(response, body):
    if response.status_code != 200:
        return response.status_code, {}
    if response.headers.get('content-encoding', 'identity').lower() != 'identity':
        raise ValueError('Unsupported Telegram response encoding')
    try:
        text = body.decode('utf-8')
        if not text.lstrip().startswith('{'):
            raise ValueError
        data = object_json(text)
    except ValueError:
        raise ValueError('Invalid Telegram response') from None
    return response.status_code, data


def post(client, url, body):
    with http_deadline(REQUEST_SECONDS):
        with client.stream('POST', url, json=body, headers={'Accept-Encoding': 'identity'}) as response:
            data = bytearray()
            chunks = response.iter_bytes() if response.is_stream_consumed else response.iter_raw()
            for chunk in chunks:
                data.extend(chunk)
                if len(data) > MAX_RESPONSE:
                    raise ValueError('Telegram response too large')
            return decode(response, data)


async def async_post(client, url, body, *, limit=MAX_RESPONSE):
    async with asyncio.timeout(REQUEST_SECONDS):
        async with client.stream('POST', url, json=body, headers={'Accept-Encoding': 'identity'}) as response:
            data = bytearray()
            chunks = response.aiter_bytes() if response.is_stream_consumed else response.aiter_raw()
            async for chunk in chunks:
                data.extend(chunk)
                if len(data) > limit:
                    raise ValueError('Telegram response too large')
            return decode(response, data)
