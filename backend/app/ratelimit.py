"""Per-visitor rate limits for the public endpoints.

Why: /v1/chat is open to the internet (any page can call it once its site is
registered), and every reply costs money and counts against the client's monthly
allowance. Without a limit, one script could burn a client's whole month in minutes.

How: a sliding window per client IP address, held in memory. That's deliberately
simple and free (no Redis, which the cost rules rule out). The honest limitation:
each running server keeps its own counters, so with N servers behind the load
balancer the effective limit is up to N times higher. That is fine for abuse
protection at this size; revisit if we ever scale out a lot.

Two design points that matter for security:
  * The key is the IP address ONLY. Keying on (IP, client name) would let an attacker
    dodge the limit by sending made-up client names.
  * Behind the AWS load balancer every request's TCP peer is the balancer itself, so the
    real visitor IP comes from the X-Forwarded-For header. That header is only trustworthy
    when WE know how many proxies sit in front (TRUSTED_PROXY_COUNT); the balancer appends
    the visitor's real IP at the END, so we read from the right and ignore anything a
    visitor wrote on the left.
"""

import ipaddress
import logging
import math
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.config import get_settings

log = logging.getLogger(__name__)

WINDOW_SECONDS = 60.0
MAX_TRACKED_IPS = 10_000  # memory cap: bounds what a flood of distinct IPs can make us hold


class SlidingWindowLimiter:
    """Allow at most `limit` events per key in any rolling `window` seconds."""

    def __init__(
        self,
        window: float = WINDOW_SECONDS,
        max_keys: int = MAX_TRACKED_IPS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.window = window
        self.max_keys = max_keys
        self.clock = clock
        self._events: dict[str, deque[float]] = {}

    def check(self, key: str, limit: int) -> tuple[bool, int]:
        """Record one event if allowed. Returns (allowed, seconds_until_retry_is_possible).

        Only ALLOWED events are recorded, so a blocked visitor is released as soon as
        their old requests age out, however hard they keep knocking.
        """
        now = self.clock()
        events = self._events.get(key)
        if events is None:
            self._make_room()
            events = self._events[key] = deque()
        while events and now - events[0] >= self.window:
            events.popleft()
        if len(events) >= limit:
            retry_after = math.ceil(self.window - (now - events[0]))
            return False, max(retry_after, 1)
        events.append(now)
        return True, 0

    def count(self, key: str) -> tuple[int, int]:
        """(events in the current window, seconds until the oldest one expires). Records nothing."""
        events = self._events.get(key)
        if not events:
            return 0, 0
        now = self.clock()
        recent = [t for t in events if now - t < self.window]
        if not recent:
            return 0, 0
        return len(recent), max(math.ceil(self.window - (now - recent[0])), 1)

    def _make_room(self) -> None:
        """Keep memory bounded: drop idle keys first, then the oldest if still full."""
        if len(self._events) < self.max_keys:
            return
        now = self.clock()
        for key in [k for k, v in self._events.items() if not v or now - v[-1] >= self.window]:
            del self._events[key]
        while len(self._events) >= self.max_keys:  # a real flood: evict oldest-seen
            del self._events[next(iter(self._events))]

    def reset(self) -> None:
        self._events.clear()


chat_limiter = SlidingWindowLimiter()
widget_config_limiter = SlidingWindowLimiter()
admin_failure_limiter = SlidingWindowLimiter()  # counts only WRONG admin keys


def reset_limiters() -> None:
    chat_limiter.reset()
    widget_config_limiter.reset()
    admin_failure_limiter.reset()


def client_ip(request: Request, trusted_proxies: int) -> str:
    """The visitor's IP address, as far as we can trust it.

    With no trusted proxy we use the TCP peer and ignore X-Forwarded-For entirely (a
    visitor could write anything in it). With N trusted proxies we take the entry the
    outermost of them added, which is the Nth from the right.
    """
    peer = request.client.host if request.client else "unknown"
    if trusted_proxies <= 0:
        return peer
    forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if len(forwarded) < trusted_proxies:
        return peer  # header missing or shorter than expected: don't guess
    candidate = forwarded[-trusted_proxies]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return peer


def _enforce(limiter: SlidingWindowLimiter, request: Request, limit: int, what: str) -> None:
    ip = client_ip(request, get_settings().trusted_proxy_count)
    allowed, retry_after = limiter.check(ip, limit)
    if not allowed:
        log.warning("Rate limit hit on %s", what)  # no IP in the log: it is personal data
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many messages. Please wait a moment and try again.",
            headers={"Retry-After": str(retry_after)},
        )


async def limit_chat(request: Request) -> None:
    """FastAPI dependency for /v1/chat."""
    _enforce(chat_limiter, request, get_settings().chat_rate_limit_per_minute, "chat")


async def limit_widget_config(request: Request) -> None:
    """FastAPI dependency for /v1/widget/config (cheap, so a higher limit)."""
    _enforce(widget_config_limiter, request, get_settings().widget_config_rate_limit_per_minute, "widget config")
