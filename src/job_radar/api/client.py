"""Synchronous, paced public API client with bounded retries and fail-closed filters."""
import logging
import math
import zlib
import os
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Callable

import httpx
from pydantic import ValidationError

from job_radar.models import SearchEnvelope, SearchPage, WireJob
from job_radar.platform.deadlines import http_deadline, SOURCE_REQUEST_SECONDS, RUN_SECONDS
from job_radar.platform.provider_protocol import object_json

logger = logging.getLogger(__name__)


class APIError(RuntimeError):
    def __init__(self, code: str, message: str, status: int | None = None):
        self.code, self.status = code, status
        super().__init__(f"{code}: {message}" + (f" (HTTP {status})" if status else ""))


class RateLimitedError(APIError):
    """Upstream 429/cooldown; callers may defer queued work instead of failing."""

    def __init__(self, code: str, message: str, status: int | None = 429, *, retry_after: float = 60.0):
        self.retry_after = max(1.0, float(retry_after))
        super().__init__(code, message, status)


class CollectionCancelled(Exception):
    """Cooperative stop; never a provider error or reason to retry."""


def retry_after(value: str | None) -> float | None:
    if not value or len(value)>128:
        return None
    try:
        result = float(value)
        return min(30., max(0., result)) if math.isfinite(result) else None
    except ValueError:
        try:
            return min(30., max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return None


class FreehireClient:
    def __init__(self, *, interval: float = 1.1, retries: int = 3,
                 token: str | None = None, use_environment_token: bool = True,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 cancelled: Callable[[], bool] | None = None, deadline: float | None = None,
                 checkpoint: Callable[[], None] | None = None,
                 store=None, use_cache: bool = False, rate_limit_provider: str | None = None):
        token = token or (os.environ.get("FREEHIRE_API_TOKEN") if use_environment_token else None)
        self.has_token = bool(token)
        self.store = store
        self.use_cache = bool(use_cache)
        self.rate_limit_provider = rate_limit_provider
        self.deadline = deadline if deadline is not None else time.monotonic() + RUN_SECONDS
        from importlib.metadata import PackageNotFoundError, version
        try:
            app_version = version("job-radar")
        except PackageNotFoundError:
            app_version = "0.2.0"
        headers = {
            "Accept-Encoding": "identity",
            "Accept": "application/json",
            "User-Agent": f"ValeriiZhyla/job-radar/{app_version} (+https://github.com/ValeriiZhyla/job-radar)",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.http = httpx.Client(base_url="https://freehire.me/api/v1/", headers=headers,
                                 timeout=httpx.Timeout(30.0, connect=10.0), transport=transport, follow_redirects=False, trust_env=False)
        self.interval, self.retries = interval, retries
        self.sleep, self.clock = sleep, clock
        self.cancelled = cancelled
        self.checkpoint = checkpoint
        self.last_checkpoint = None
        self.last_request: float | None = None
        self.requests = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.http.close()

    def _pace(self):
        if self.last_request is not None:
            self._wait(max(0.0, self.interval - (self.clock() - self.last_request)))
        self.last_request = self.clock()

    def _check(self):
        if self.cancelled and self.cancelled():raise CollectionCancelled
        if time.monotonic() >= self.deadline:
            raise APIError("deadline", "collection wall-clock limit reached")

    def _checkpoint(self, *, force=False):
        if not self.checkpoint:
            return
        stamp = self.clock()
        if force or self.last_checkpoint is None or stamp-self.last_checkpoint >= 30:
            self.checkpoint()
            self.last_checkpoint = stamp

    def _wait(self,seconds):
        if not self.cancelled and not self.checkpoint:
            self._check()
            if seconds > self.deadline-time.monotonic():
                raise APIError("deadline", "retry wait exceeds collection deadline")
            self.sleep(seconds)
            self._check()
            return
        while seconds>0:
            self._check()
            self._checkpoint()
            delay=min(seconds,.25)
            self.sleep(delay)
            seconds-=delay
        self._check()

    def _parse_raw(self, raw: dict, params: dict) -> tuple[SearchPage, dict]:
        try:
            envelope = SearchEnvelope.model_validate(raw)
        except (ValueError, ValidationError) as exc:
            raise APIError("schema_error", "invalid JSON or vacancy schema") from exc
        ignored = [v if isinstance(v, str) else v.get("param", "?") for v in envelope.meta.ignored_params]
        ignored_values = envelope.meta.ignored_values
        has_ignored_values = any(ignored_values.values()) if isinstance(ignored_values, dict) else bool(ignored_values)
        if ignored or has_ignored_values:
            raise APIError("ignored_filter", "source ignored a requested filter or value")
        if envelope.meta.offset != params["offset"] or envelope.meta.limit != params["limit"]:
            raise APIError("pagination_mismatch", "response limit/offset differs from request")
        if len(envelope.data) > params["limit"]:
            raise APIError("pagination_mismatch", "response exceeds requested limit")
        accepted, records, rejected = [], [], []
        for index, record in enumerate(envelope.data):
            try:
                job = WireJob.model_validate(record)
                if not all(value.strip() for value in (job.public_slug, job.title, job.company)):
                    raise ValueError('Blank vacancy identity')
            except (ValidationError, ValueError):
                rejected.append(index)
                continue
            accepted.append(job)
            records.append(record)
        page = SearchPage(data=accepted, meta=envelope.meta, received_count=len(envelope.data), rejected_records=rejected)
        # Keep accepted records aligned with typed rows. Rejected upstream
        # content is never persisted or echoed; only bounded row indexes.
        cleaned = dict(raw, data=records)
        if rejected:
            cleaned['meta'] = dict(cleaned['meta'], job_radar_records={'received':len(envelope.data), 'rejected_indexes':rejected})
        return page, cleaned

    def page(self, params: dict) -> tuple[SearchPage, dict]:
        from job_radar.platform import rate_limits
        if self.store is not None and self.use_cache and not self.has_token:
            cached = rate_limits.cache_get(self.store, params, provider=self.rate_limit_provider or rate_limits.FREEHIRE_PROVIDER)
            if cached is not None:
                try:
                    return self._parse_raw(cached, params)
                except APIError:
                    pass
        for attempt in range(self.retries + 1):
            self._check()
            # Outside the HTTP signal deadline and all page transactions.
            self._checkpoint(force=True)
            if self.store is not None and self.rate_limit_provider:
                wait_s, cooldown_s = rate_limits.acquire_slot(self.store, self.rate_limit_provider, interval=self.interval)
                if cooldown_s > 0:
                    raise RateLimitedError("retry_later", "source rate-limit cooldown active", 429, retry_after=cooldown_s)
                if wait_s > 0:
                    self._wait(wait_s)
                self.last_request = self.clock()
            else:
                self._pace()
            self._check()
            self.requests += 1
            try:
                response = self._response(params)
            except httpx.TransportError as exc:
                if attempt == self.retries:
                    raise APIError("transport_error", type(exc).__name__) from exc
                self._wait(2 ** attempt + random.uniform(0, .25))
                continue
            self._check()
            if response.status_code in {429, 500, 502, 503, 504}:
                delay = retry_after(response.headers.get("Retry-After"))
                if response.status_code == 429 and (attempt >= self.retries or (delay is not None and delay >= 30)):
                    if self.store is not None and self.rate_limit_provider:
                        wait = rate_limits.record_rate_limit(self.store, self.rate_limit_provider, retry_after=delay, status_code=429)
                        raise RateLimitedError("retry_later", "source cooldown exceeds bounded retry window", 429, retry_after=wait)
                    if delay is not None and delay >= 30:
                        raise APIError('retry_later', 'source cooldown exceeds bounded retry window', response.status_code)
                if attempt < self.retries:
                    if delay is not None and delay >= 30:
                        raise APIError('retry_later', 'source cooldown exceeds bounded retry window', response.status_code)
                    delay = delay if delay is not None else 2 ** attempt + random.uniform(0, .25)
                    logger.warning("retry status=%d attempt=%d delay=%.2fs", response.status_code, attempt + 1, delay)
                    self._wait(delay)
                    continue
            if response.status_code != 200:
                # Do not echo arbitrary upstream bodies or request/auth headers.
                raise APIError("http_error", "search request failed", response.status_code)
            try:
                raw = object_json(response.content.decode("utf-8"))
            except ValueError as exc:
                raise APIError("schema_error", "invalid JSON or vacancy schema") from exc
            page, cleaned = self._parse_raw(raw, params)
            if self.store is not None and self.rate_limit_provider:
                rate_limits.record_success(self.store, self.rate_limit_provider)
            if self.store is not None and self.use_cache and not self.has_token:
                rate_limits.cache_put(self.store, params, raw)
            return page, cleaned
        raise AssertionError("unreachable")

    def _response(self, params):
        # Bound both compressed wire bytes and decoded output, before JSON parsing.
        cap = 2 * 1024 * 1024
        with http_deadline(min(SOURCE_REQUEST_SECONDS, self.deadline-time.monotonic())):
            with self.http.stream("GET", "agent/jobs/search", params=params, follow_redirects=False) as response:
                if response.status_code in {429, 500, 502, 503, 504}:
                    return httpx.Response(response.status_code, content=b"", headers={'Retry-After': response.headers.get('Retry-After','')}, request=response.request)
                body = bytearray()
                encoding = response.headers.get('Content-Encoding', 'identity').strip().lower()
                if encoding not in {'identity', 'gzip', 'deflate'}:
                    raise APIError('response_encoding', 'unsupported content encoding')
                decoder = zlib.decompressobj(16+zlib.MAX_WBITS if encoding=='gzip' else zlib.MAX_WBITS) if encoding!='identity' and not response.is_stream_consumed else None
                wire = 0
                try:
                    chunks = response.iter_bytes() if response.is_stream_consumed else response.iter_raw()
                    from job_radar.platform.deadlines import check_http_deadline
                    for chunk in chunks:
                        check_http_deadline()
                        wire += len(chunk)
                        if wire > cap:raise APIError('too_large', 'search response exceeds size limit')
                        body.extend(decoder.decompress(chunk, cap-len(body)+1) if decoder else chunk)
                        if len(body)>cap:raise APIError('too_large', 'search response exceeds size limit')
                        if decoder and decoder.unused_data:raise APIError('response_encoding', 'invalid content encoding')
                    if decoder and not decoder.eof:raise APIError('response_encoding', 'truncated content encoding')
                except zlib.error:
                    raise APIError('response_encoding', 'invalid content encoding') from None
                return httpx.Response(response.status_code, content=bytes(body), headers={'Retry-After': response.headers.get('Retry-After','')}, request=response.request)

    def pages(self, params: dict, *, page_size: int = 20, max_records: int = 30, start_offset: int = 0):
        if not 1 <= page_size <= 100 or not 1 <= max_records <= 10000:
            raise ValueError("page_size must be 1..100; max_records must be 1..10000")
        if not 0 <= start_offset < 10000:raise ValueError("start_offset must be 0..9999")
        offset = start_offset
        end = min(10000, start_offset+max_records)
        while offset < end:
            limit = min(page_size, end - offset)
            request = dict(params, limit=limit, offset=offset)
            page, raw = self.page(request)
            yield page, raw, request
            offset += limit
            if not page.source_count or offset >= page.meta.total:
                break
