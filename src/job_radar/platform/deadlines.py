"""Wall-clock bounds for synchronous HTTP on the exclusive Linux worker thread."""
import signal
import threading
import time
from contextlib import contextmanager

import httpx

RUN_SECONDS = 900
COLLECTION_SECONDS = 300  # Pipeline discovery leaves time for retained jobs' evaluation.
SOURCE_REQUEST_SECONDS = 60
AI_REQUEST_SECONDS = 90


@contextmanager
def http_deadline(seconds):
    """Interrupt DNS, headers and slow trickles, not only idle socket reads.

    The durable worker and CLI run HTTP on the main thread. Refuse unsupported
    threaded use rather than silently promising a total timeout we cannot enforce.
    Never wrap a database transaction in this timer.
    """
    if seconds <= 0 or threading.current_thread() is not threading.main_thread():
        raise httpx.ReadTimeout('HTTP wall-clock deadline unavailable or exhausted')
    previous = signal.getsignal(signal.SIGALRM)
    timer = signal.getitimer(signal.ITIMER_REAL)
    started = time.monotonic()
    def expired(*_):
        raise httpx.ReadTimeout('HTTP wall-clock deadline reached')
    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, min(seconds, timer[0]) if timer[0] else seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        if timer[0]:
            signal.setitimer(signal.ITIMER_REAL, max(.000001, timer[0] - (time.monotonic()-started)), timer[1])
