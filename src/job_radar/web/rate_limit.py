"""Bounded, thread-safe in-memory sliding-window HTTP rate limiter (zero SQLite writes)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import threading
import time
from typing import Callable

EXPORT_PATHS = frozenset({'/exports/jobs', '/exports/notes', '/exports/executions'})
OAUTH_CLIENT_PATHS = frozenset({'/oauth/token', '/oauth/revoke'})


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    bucket: str | None = None
    retry_after: int = 0
    should_persist_event: bool = False


class RequestRateLimiter:
    """Per-IP and per-user sliding-window request limiter with bounded memory."""

    def __init__(
        self,
        *,
        anon_ip_limit: int = 90,
        anon_ip_window: int = 60,
        user_get_limit: int = 240,
        user_get_window: int = 60,
        user_post_limit: int = 60,
        user_post_window: int = 60,
        ip_all_limit: int = 360,
        ip_all_window: int = 60,
        export_limit: int = 15,
        export_window: int = 600,
        run_limit: int = 20,
        run_window: int = 600,
        cv_upload_limit: int = 25,
        cv_upload_window: int = 600,
        oauth_register_limit: int = 60,
        oauth_register_window: int = 3600,
        oauth_authorize_limit: int = 60,
        oauth_authorize_window: int = 600,
        oauth_token_limit: int = 600,
        oauth_token_window: int = 600,
        mcp_token_limit: int = 120,
        mcp_token_window: int = 60,
        mcp_user_limit: int = 180,
        mcp_user_window: int = 60,
        mcp_ip_limit: int = 3600,
        mcp_ip_window: int = 60,
        mcp_global_limit: int = 4000,
        mcp_global_window: int = 60,
        max_keys: int = 8192,
        persist_cap_per_window: int = 25,
        persist_window: int = 900,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.anon_ip_limit = anon_ip_limit
        self.anon_ip_window = anon_ip_window
        self.user_get_limit = user_get_limit
        self.user_get_window = user_get_window
        self.user_post_limit = user_post_limit
        self.user_post_window = user_post_window
        self.ip_all_limit = ip_all_limit
        self.ip_all_window = ip_all_window
        self.export_limit = export_limit
        self.export_window = export_window
        self.run_limit = run_limit
        self.run_window = run_window
        self.cv_upload_limit = cv_upload_limit
        self.cv_upload_window = cv_upload_window
        self.oauth_register_limit = oauth_register_limit
        self.oauth_register_window = oauth_register_window
        self.oauth_authorize_limit = oauth_authorize_limit
        self.oauth_authorize_window = oauth_authorize_window
        self.oauth_token_limit = oauth_token_limit
        self.oauth_token_window = oauth_token_window
        self.mcp_token_limit = mcp_token_limit
        self.mcp_token_window = mcp_token_window
        self.mcp_user_limit = mcp_user_limit
        self.mcp_user_window = mcp_user_window
        self.mcp_ip_limit = mcp_ip_limit
        self.mcp_ip_window = mcp_ip_window
        self.mcp_global_limit = mcp_global_limit
        self.mcp_global_window = mcp_global_window
        self.max_keys = max(64, max_keys)
        self.persist_cap_per_window = max(1, persist_cap_per_window)
        self.persist_window = max(60, persist_window)
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[deque[float], int]] = {}
        self._persist_log: dict[str, deque[float]] = {}
        self._last_prune = self._clock()

    def _prune_locked(self, now_ts: float) -> None:
        if len(self._buckets) < self.max_keys and now_ts - self._last_prune < 60:
            return
        self._last_prune = now_ts
        for key in list(self._buckets):
            dq, window = self._buckets[key]
            cutoff = now_ts - window
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                del self._buckets[key]
        if len(self._buckets) >= self.max_keys:
            # Evict oldest-activity keys first to keep memory strictly bounded under IP spray.
            overflow = len(self._buckets) - self.max_keys + max(1, self.max_keys // 8)
            oldest = sorted(self._buckets.items(), key=lambda item: item[1][0][-1] if item[1][0] else 0.0)[:overflow]
            for key, _ in oldest:
                self._buckets.pop(key, None)
        persist_cutoff = now_ts - self.persist_window
        for key in list(self._persist_log):
            dq = self._persist_log[key]
            while dq and dq[0] <= persist_cutoff:
                dq.popleft()
            if not dq:
                del self._persist_log[key]
        if len(self._persist_log) >= self.max_keys:
            overflow = len(self._persist_log) - self.max_keys + max(1, self.max_keys // 8)
            oldest = sorted(self._persist_log.items(), key=lambda item: item[1][-1] if item[1] else 0.0)[:overflow]
            for key, _ in oldest:
                self._persist_log.pop(key, None)

    def _should_persist_locked(self, persist_key: str, now_ts: float) -> bool:
        dq = self._persist_log.get(persist_key)
        if dq is None:
            dq = deque()
            self._persist_log[persist_key] = dq
        cutoff = now_ts - self.persist_window
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= self.persist_cap_per_window:
            return False
        dq.append(now_ts)
        return True

    def configure_mcp(self, *, token_limit: int, user_limit: int, ip_limit: int, global_limit: int) -> None:
        """Update live /mcp rate limits safely from server defaults or admin overrides."""
        with self._lock:
            self.mcp_token_limit = max(1, int(token_limit))
            self.mcp_user_limit = max(1, int(user_limit))
            self.mcp_ip_limit = max(1, int(ip_limit))
            self.mcp_global_limit = max(1, int(global_limit))

    def is_anon_limited(self, client_ip: str) -> bool:
        """Read-only check whether an IP has already exhausted its anonymous bucket."""
        ip = client_ip or 'unknown'
        now_ts = self._clock()
        with self._lock:
            entry = self._buckets.get(f'anon:{ip}')
            if entry is None:
                return False
            dq, window = entry
            cutoff = now_ts - window
            while dq and dq[0] <= cutoff:
                dq.popleft()
            return len(dq) >= self.anon_ip_limit

    def _rules(self, method: str, path: str, *, client_ip: str, user_id: str | None, mcp_grant_id: int | None = None) -> list[tuple[str, str, int, int]]:
        ip = client_ip or 'unknown'
        # Hosted connectors share egress IPs across users: verified /mcp grants are limited per grant,
        # per user across grants, per shared egress IP, and globally; unauthenticated/invalid /mcp stays on anon_ip.
        if path == '/mcp':
            if mcp_grant_id is not None:
                mcp_rules: list[tuple[str, str, int, int]] = [
                    ('mcp_grant', f'mcpg:{mcp_grant_id}', self.mcp_token_limit, self.mcp_token_window),
                ]
                if user_id:
                    mcp_rules.append(('mcp_user', f'mcpu:{user_id}', self.mcp_user_limit, self.mcp_user_window))
                mcp_rules.append(('mcp_ip', f'mcpip:{ip}', self.mcp_ip_limit, self.mcp_ip_window))
                mcp_rules.append(('mcp_global', 'mcp:global', self.mcp_global_limit, self.mcp_global_window))
                return mcp_rules
            return [('anon_ip', f'anon:{ip}', self.anon_ip_limit, self.anon_ip_window)]
        # OAuth client endpoints are called server-to-server: per-IP limits, no session.
        if method == 'POST' and path == '/oauth/register':
            return [('oauth_register', f'oreg:{ip}', self.oauth_register_limit, self.oauth_register_window),
                    ('anon_ip', f'anon:{ip}', self.anon_ip_limit, self.anon_ip_window)]
        if path == '/oauth/authorize':
            return [('oauth_authorize', f'oauthz:{ip}', self.oauth_authorize_limit, self.oauth_authorize_window)]
        if method == 'POST' and path in OAUTH_CLIENT_PATHS:
            return [('oauth_token', f'otok:{ip}', self.oauth_token_limit, self.oauth_token_window)]
        if not user_id:
            return [('anon_ip', f'anon:{ip}', self.anon_ip_limit, self.anon_ip_window)]
        rules: list[tuple[str, str, int, int]] = []
        if path in EXPORT_PATHS:
            rules.append(('export', f'exp:{user_id}', self.export_limit, self.export_window))
        elif method == 'POST' and path == '/runs':
            rules.append(('run_start', f'run:{user_id}', self.run_limit, self.run_window))
        elif method == 'POST' and path == '/preferences/cv/upload':
            rules.append(('cv_upload', f'cv:{user_id}', self.cv_upload_limit, self.cv_upload_window))
        if method in {'GET', 'HEAD'}:
            rules.append(('user_get', f'uget:{user_id}', self.user_get_limit, self.user_get_window))
        else:
            rules.append(('user_post', f'upost:{user_id}', self.user_post_limit, self.user_post_window))
        rules.append(('ip_all', f'ip:{ip}', self.ip_all_limit, self.ip_all_window))
        return rules

    def check(self, method: str, path: str, *, client_ip: str, user_id: str | None, mcp_grant_id: int | None = None) -> RateLimitDecision:
        if path.startswith('/static/') or path == '/healthz':
            return RateLimitDecision(allowed=True)
        rules = self._rules(method.upper(), path, client_ip=client_ip, user_id=user_id, mcp_grant_id=mcp_grant_id)
        now_ts = self._clock()
        with self._lock:
            self._prune_locked(now_ts)
            for bucket_name, key, limit, window in rules:
                entry = self._buckets.get(key)
                if entry is not None:
                    dq, _ = entry
                    cutoff = now_ts - window
                    while dq and dq[0] <= cutoff:
                        dq.popleft()
                    if len(dq) >= limit:
                        retry_after = max(1, math.ceil(window - (now_ts - dq[0])))
                        persist = self._should_persist_locked(f'{bucket_name}:{key}', now_ts)
                        return RateLimitDecision(
                            allowed=False,
                            bucket=bucket_name,
                            retry_after=retry_after,
                            should_persist_event=persist,
                        )
            for _, key, _, window in rules:
                entry = self._buckets.get(key)
                if entry is None:
                    self._buckets[key] = (deque([now_ts]), window)
                else:
                    entry[0].append(now_ts)
            return RateLimitDecision(allowed=True)
