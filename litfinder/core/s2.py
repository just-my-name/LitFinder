"""Semantic Scholar helpers: key paste normalisation and the shared 1 req/s limit.

Official tutorial (https://www.semanticscholar.org/product/api/tutorial):
an individual API key is sent in the ``x-api-key`` header and grants
1 request per second **across all endpoints**.  Every Semantic Scholar
request in LitFinder (paper search and citation lookup) goes through the
process-wide limiter below.
"""
from __future__ import annotations

import re
import threading
import time

from .net import sleep_cancelled

# The official rate is 1 req/s, but with limit=100 searches the live API was
# observed to return 429 after 3-4 requests even at 2.2s spacing.  Stay more
# conservative and back off on 429 (see sources/semantic_scholar.py).
S2_MIN_INTERVAL = 2.5


def s2_retry_delay(attempt: int) -> float:
    """Exponential cooldown after a 429: 4s, 8s, 16s for attempts 0..2."""
    return 4.0 * (2 ** max(0, int(attempt)))


def normalize_s2_api_key(raw: object) -> str:
    """Accept a bare key or the line/email that Semantic Scholar sent.

    Examples handled: ``abc123``, ``S2 API Key: abc123``, the whole approval
    email, a quoted key, or a key wrapped over several lines.  Only the key
    is returned; the original text is never logged.
    """
    text = str(raw or "").replace("\ufeff", "").replace("\u200b", "").strip()
    # Prefer the key explicitly labelled in the approval email.
    m = re.search(r"(?im)^\s*(?:S2\s+)?API\s+Key\s*[:=：]\s*(.+?)\s*$", text)
    if m:
        text = m.group(1).strip()
    else:
        # Also accept a labelled line that is embedded in a pasted paragraph.
        m = re.search(r"(?i)S2\s+API\s+Key\s*[:=：]\s*([^\s]+)", text)
        if m:
            text = m.group(1)
    text = text.strip().strip("`'\"“”‘’<>").strip()
    return re.sub(r"\s+", "", text)


class S2RateLimiter:
    """A small monotonic-clock spacing limiter shared by every S2 endpoint."""

    def __init__(self, interval: float = S2_MIN_INTERVAL, clock=time.monotonic, sleep=sleep_cancelled):
        self.interval = max(0.0, float(interval))
        self._clock = clock
        self._sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self, cancel_event=None) -> None:
        with self._lock:
            delay = self._next - self._clock()
            if delay > 0:
                self._sleep(delay, cancel_event)
            now = self._clock()
            self._next = max(now, self._next) + self.interval

    def penalize(self, seconds: float = 2.0) -> None:
        """Move the next allowed request forward after a server-side 429."""
        with self._lock:
            self._next = max(self._next, self._clock() + max(0.0, float(seconds)))

    def reset(self) -> None:
        with self._lock:
            self._next = 0.0


_S2_LIMITER = S2RateLimiter()


def s2_wait(cancel_event=None) -> None:
    _S2_LIMITER.wait(cancel_event)


def s2_penalize(seconds: float = 2.0) -> None:
    _S2_LIMITER.penalize(seconds)
