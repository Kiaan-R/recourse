"""
RECOURSE - A minimal, dependency-free in-memory rate limiter.

WHY NOT A LIBRARY
No accounts anywhere in this app, and one process, same assumption
community_store.py/push_store.py already make with their own
threading.Lock()-guarded JSON stores. A real multi-instance production
deployment would want a shared store (Redis) so limits apply across
instances; this is scoped honestly to what a single-instance CAC-stage
deploy actually needs, not pretended to scale further than it does.

WHY THIS EXISTS (2026-08-23 security pass)
/api/assess and /api/read-letter are real compute (TF-IDF, an ML model,
optionally sentence-embedding inference; PDF parsing) with no cost per
request today -- nothing stopped a script from hammering either one.
Community's write endpoints had the same gap. This is deliberately
generous, not punitive: high enough that a real person retrying a form or
scanning a couple of letters never notices it, low enough that a script
in a loop does.

LIMITS BY CLIENT IP
The only axis available with no accounts. X-Forwarded-For's first hop if
present (Render sits behind a proxy -- the raw socket address there is
Render's edge, not the real client), else the raw socket address.
Imperfect (shared IPs, IPv6 churn, a spoofed X-Forwarded-For from a
client not actually behind Render's proxy) but real, not decorative --
see test_recourse.py for a check that this actually blocks a scripted
loop and lets a normal user through.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import HTTPException, Request

_lock = threading.Lock()
_hits: Dict[str, Deque[float]] = defaultdict(deque)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(max_requests: int, window_seconds: float):
    """FastAPI dependency factory. Sliding window via a per-key deque of
    hit timestamps, trimmed to the window on every check -- accurate
    enough at this scale, and self-cleaning (no separate expiry sweep
    needed, an idle key's deque just stays empty). Keyed by route path +
    client IP, so a limit on one endpoint never counts against another."""

    def dependency(request: Request):
        key = f"{request.url.path}:{client_ip(request)}"
        now = time.monotonic()
        with _lock:
            hits = _hits[key]
            while hits and now - hits[0] > window_seconds:
                hits.popleft()
            if len(hits) >= max_requests:
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Wait a moment and try again.",
                )
            hits.append(now)

    return dependency


def _reset_for_tests() -> None:
    """Test-only: clears all tracked hits so one test's traffic can't
    leak into another's rate-limit budget."""
    with _lock:
        _hits.clear()
