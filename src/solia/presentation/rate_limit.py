"""Lightweight thread-safe in-memory sliding-window rate limiter for FastAPI."""

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import Depends, Request

from solia.presentation.auth import AuthenticatedUser, get_current_user

DRAFT_LIMIT_PER_MINUTE = 20
IDENTITY_LIMIT_PER_MINUTE = 30
PUBLIC_PDF_LIMIT_PER_MINUTE = 30
RATE_LIMIT_WINDOW_SECONDS = 60.0


class RateLimitExceededError(Exception):
    """Raised when a caller exceeds an endpoint's sliding-window request quota."""

    def __init__(self, *, retry_after: int, detail: str = "Rate limit exceeded.") -> None:
        super().__init__(detail)
        self.retry_after = max(1, retry_after)
        self.detail = detail


class SlidingWindowRateLimiter:
    """In-memory thread-safe sliding-window rate limiter easily resettable in tests."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        draft_limit: int = DRAFT_LIMIT_PER_MINUTE,
        identity_limit: int = IDENTITY_LIMIT_PER_MINUTE,
        public_pdf_limit: int = PUBLIC_PDF_LIMIT_PER_MINUTE,
        window_seconds: float = RATE_LIMIT_WINDOW_SECONDS,
    ) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self.draft_limit = draft_limit
        self.identity_limit = identity_limit
        self.public_pdf_limit = public_pdf_limit
        self.window_seconds = window_seconds

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: float | None = None,
    ) -> tuple[bool, int]:
        """Record an attempt for ``key`` and return ``(allowed, retry_after_seconds)``."""
        window = self.window_seconds if window_seconds is None else window_seconds
        now = self._clock()
        cutoff = now - window

        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, math.ceil((oldest + window) - now))
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all tracked sliding windows (useful for test isolation)."""
        with self._lock:
            self._buckets.clear()


def _extract_client_ip(request: Request) -> str:
    """Resolve client IP safely from X-Forwarded-For (proxy headers) or peer socket."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_hop = forwarded.split(",", maxsplit=1)[0].strip()
        if first_hop:
            return first_hop
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


def get_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Fetch or lazily initialize the SlidingWindowRateLimiter attached to app.state."""
    limiter: SlidingWindowRateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        limiter = SlidingWindowRateLimiter()
        request.app.state.rate_limiter = limiter
    return limiter


def enforce_draft_rate_limit(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> None:
    """Limit AI drafting requests to 20 req/min per authenticated user."""
    limiter = get_rate_limiter(request)
    allowed, retry_after = limiter.check(f"draft:{user.user_id}", limit=limiter.draft_limit)
    if not allowed:
        raise RateLimitExceededError(
            retry_after=retry_after,
            detail="Too many AI drafting requests. Please wait a moment and try again.",
        )


def enforce_identity_rate_limit(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> None:
    """Limit DNI/RUC identity lookups to 30 req/min per authenticated user."""
    limiter = get_rate_limiter(request)
    allowed, retry_after = limiter.check(f"identity:{user.user_id}", limit=limiter.identity_limit)
    if not allowed:
        raise RateLimitExceededError(
            retry_after=retry_after,
            detail="Too many identity lookup requests. Please wait a moment and try again.",
        )


def enforce_public_pdf_rate_limit(request: Request) -> None:
    """Limit public shared PDF downloads to 30 req/min per client IP."""
    limiter = get_rate_limiter(request)
    client_ip = _extract_client_ip(request)
    allowed, retry_after = limiter.check(
        f"public_pdf:{client_ip}",
        limit=limiter.public_pdf_limit,
    )
    if not allowed:
        raise RateLimitExceededError(
            retry_after=retry_after,
            detail="Too many PDF download requests from this IP. Please try again shortly.",
        )
