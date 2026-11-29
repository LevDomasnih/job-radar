"""Wall-clock bounds for synchronous HTTP on CLI and concurrent worker threads."""
import signal
import threading
import time
from contextlib import contextmanager

import httpx

RUN_SECONDS = 900
COLLECTION_SECONDS = 300  # Pipeline discovery leaves time for retained jobs' evaluation.
SOURCE_REQUEST_SECONDS = 60
AI_REQUEST_SECONDS = 90

_THREAD_STATE = threading.local()


def check_http_deadline():
    """Raise httpx.ReadTimeout when the active thread-local HTTP deadline has expired."""
    deadline = getattr(_THREAD_STATE, "deadline", None)
    if deadline is not None and time.monotonic() >= deadline:
        raise httpx.ReadTimeout("HTTP wall-clock deadline reached")


@contextmanager
def http_deadline(seconds):
    """Bound HTTP requests with SIGALRM on the main thread and cooperative deadlines on worker threads.

    Never wrap a database transaction in this timer.
    """
    if seconds <= 0:
        raise httpx.ReadTimeout("HTTP wall-clock deadline unavailable or exhausted")
    now_mono = time.monotonic()
    prev_deadline = getattr(_THREAD_STATE, "deadline", None)
    new_deadline = min(now_mono + seconds, prev_deadline) if prev_deadline is not None else now_mono + seconds
    _THREAD_STATE.deadline = new_deadline
    if threading.current_thread() is not threading.main_thread():
        try:
            yield
        finally:
            _THREAD_STATE.deadline = prev_deadline
        return
    previous = signal.getsignal(signal.SIGALRM)
    timer = signal.getitimer(signal.ITIMER_REAL)
    started = now_mono

    def expired(*_):
        raise httpx.ReadTimeout("HTTP wall-clock deadline reached")

    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, min(seconds, timer[0]) if timer[0] else seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        if timer[0]:
            signal.setitimer(signal.ITIMER_REAL, max(0.000001, timer[0] - (time.monotonic() - started)), timer[1])
        _THREAD_STATE.deadline = prev_deadline
