"""Synchronous, paced public API client with bounded retries and fail-closed filters."""
import logging
import os
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Callable

import httpx
from pydantic import ValidationError

from job_radar.models import SearchPage

logger = logging.getLogger(__name__)


class APIError(RuntimeError):
    def __init__(self, code: str, message: str, status: int | None = None):
        self.code, self.status = code, status
        super().__init__(f"{code}: {message}" + (f" (HTTP {status})" if status else ""))


class CollectionCancelled(Exception):
    """Cooperative stop; never a provider error or reason to retry."""


def retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


class FreehireClient:
    def __init__(self, *, interval: float = 1.1, retries: int = 3,
                 token: str | None = None, use_environment_token: bool = True,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 cancelled: Callable[[], bool] | None = None):
        token = token or (os.environ.get("FREEHIRE_API_TOKEN") if use_environment_token else None)
        headers = {"Accept": "application/json", "User-Agent": "JobRadar/0.1 personal-research"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.http = httpx.Client(base_url="https://freehire.me/api/v1/", headers=headers,
                                 timeout=httpx.Timeout(30.0, connect=10.0), transport=transport)
        self.interval, self.retries = interval, retries
        self.sleep, self.clock = sleep, clock
        self.cancelled = cancelled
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

    def _wait(self,seconds):
        if not self.cancelled:
            self.sleep(seconds)
            return
        while seconds>0:
            self._check()
            delay=min(seconds,.25)
            self.sleep(delay)
            seconds-=delay
        self._check()

    def page(self, params: dict) -> tuple[SearchPage, dict]:
        for attempt in range(self.retries + 1):
            self._check()
            self._pace()
            self._check()
            self.requests += 1
            try:
                response = self.http.get("agent/jobs/search", params=params)
            except httpx.TransportError as exc:
                if attempt == self.retries:
                    raise APIError("transport_error", type(exc).__name__) from exc
                self._wait(2 ** attempt + random.uniform(0, .25))
                continue
            self._check()
            if response.status_code in {429, 500, 502, 503, 504} and attempt < self.retries:
                delay = retry_after(response.headers.get("Retry-After"))
                delay = delay if delay is not None else 2 ** attempt + random.uniform(0, .25)
                logger.warning("retry status=%d attempt=%d delay=%.2fs", response.status_code, attempt + 1, delay)
                self._wait(delay)
                continue
            if response.is_error:
                # Do not echo arbitrary upstream bodies or request/auth headers.
                raise APIError("http_error", "search request failed", response.status_code)
            try:
                raw = response.json()
                page = SearchPage.model_validate(raw)
            except (ValueError, ValidationError) as exc:
                raise APIError("schema_error", "invalid JSON or vacancy schema") from exc
            ignored = [v if isinstance(v, str) else v.get("param", "?") for v in page.meta.ignored_params]
            if ignored or page.meta.ignored_values:
                raise APIError("ignored_filter", f"ignored parameters={ignored}; invalid values reported={bool(page.meta.ignored_values)}")
            if page.meta.offset != params["offset"] or page.meta.limit != params["limit"]:
                raise APIError("pagination_mismatch", "response limit/offset differs from request")
            if len(page.data) > params["limit"]:
                raise APIError("pagination_mismatch", "response exceeds requested limit")
            return page, raw
        raise AssertionError("unreachable")

    def pages(self, params: dict, *, page_size: int = 20, max_records: int = 30):
        if not 1 <= page_size <= 100 or not 1 <= max_records <= 10000:
            raise ValueError("page_size must be 1..100; max_records must be 1..10000")
        offset = 0
        while offset < max_records:
            limit = min(page_size, max_records - offset, 10000 - offset)
            request = dict(params, limit=limit, offset=offset)
            page, raw = self.page(request)
            yield page, raw, request
            offset += len(page.data)
            if not page.data or len(page.data) < limit or offset >= page.meta.total:
                break
