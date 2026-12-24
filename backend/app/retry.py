"""Retry flaky AI-provider calls with exponential backoff and jitter.

Why: Claude and OpenAI sometimes answer "slow down" (429), "overloaded" (529) or fail for a
moment (5xx, dropped connection). Those usually clear within a second or two, so one quiet
retry saves the visitor from an error message. Retrying instantly is worse than useless
(everyone retries at the same moment), so the wait grows each time (0.5s, 1s, 2s...) and
is randomized ("full jitter") so many clients don't stampede together.

Bounded on purpose, because a visitor is staring at a chat bubble and every attempt costs time:
  * at most LLM_MAX_ATTEMPTS tries in total;
  * no NEW attempt starts once LLM_RETRY_BUDGET_S seconds have passed since the first one, so a
    call that hangs until its 60 s timeout is never retried (it would leave the visitor waiting
    minutes);
  * only errors that retrying can fix are retried. A bad request, a wrong key or "out of
    credit" fails immediately.

Billing is unaffected: a failed attempt returns no tokens, and usage is recorded once, from
the attempt that succeeded. The SDKs' own built-in retry is switched off (max_retries=0) so
the two don't multiply.
"""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable

import anthropic
import openai

from app.config import get_settings

log = logging.getLogger(__name__)

_sleep = asyncio.sleep  # swapped out in tests so they don't really wait


def is_transient(exc: BaseException) -> bool:
    """True for failures that are worth trying again."""
    if isinstance(exc, (anthropic.RateLimitError, openai.RateLimitError)):
        # OpenAI uses 429 for "you're out of credit" too, and waiting won't fix that.
        return getattr(exc, "code", None) != "insufficient_quota"
    return isinstance(
        exc,
        (
            anthropic.InternalServerError,  # includes 529 "overloaded"
            anthropic.APIConnectionError,  # includes timeouts
            openai.InternalServerError,
            openai.APIConnectionError,
        ),
    )


async def with_retries[T](call: Callable[[], Awaitable[T]], *, what: str) -> T:
    """Run `call()`; on a transient failure wait (exponential backoff + jitter) and try again."""
    settings = get_settings()
    started = time.monotonic()
    attempt = 1
    while True:
        try:
            return await call()
        except Exception as exc:
            if not is_transient(exc) or attempt >= settings.llm_max_attempts:
                raise
            ceiling = min(settings.llm_retry_max_delay_s, settings.llm_retry_base_delay_s * 2 ** (attempt - 1))
            delay = random.uniform(0, ceiling)
            if time.monotonic() - started + delay > settings.llm_retry_budget_s:
                raise  # out of time: better to show the visitor an error than keep them waiting
            log.warning("%s failed (%s); retry %d in %.1fs", what, type(exc).__name__, attempt, delay)
            await _sleep(delay)
            attempt += 1
