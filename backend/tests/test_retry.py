"""Retries with exponential backoff for Claude and OpenAI calls (app/retry.py)."""

from types import SimpleNamespace

import anthropic
import httpx
import openai
import pytest
from tests.conftest import create_tenant
from tests.fakes import FakeClient, make_response, text_block

from app import retry
from app.config import get_settings
from app.embeddings import OpenAIEmbedder
from app.llm import FALLBACK_REPLY, generate_reply, generate_reply_with_tools

REQUEST = httpx.Request("POST", "https://api.example/v1")


def response(status: int) -> httpx.Response:
    return httpx.Response(status, request=REQUEST)


def rate_limited() -> Exception:
    return anthropic.RateLimitError("slow down", response=response(429), body=None)


def overloaded() -> Exception:
    return anthropic.InternalServerError("overloaded", response=response(529), body=None)


@pytest.fixture
def waits(monkeypatch) -> list[float]:
    """Record every wait instead of sleeping, and make the jitter pick the longest allowed wait."""
    recorded: list[float] = []

    async def record(seconds: float) -> None:
        recorded.append(seconds)

    monkeypatch.setattr(retry, "_sleep", record)
    monkeypatch.setattr(retry, "random", SimpleNamespace(uniform=lambda low, high: high))
    return recorded


class Flaky:
    """Fails with the given errors in order, then returns "ok"."""

    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.calls = 0

    async def __call__(self) -> str:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


async def test_a_transient_failure_is_retried_with_growing_waits(waits) -> None:
    flaky = Flaky(rate_limited(), overloaded())
    assert await retry.with_retries(flaky, what="test") == "ok"
    assert flaky.calls == 3
    assert waits == [0.5, 1.0]  # doubles each time (the jitter is pinned to its ceiling here)


async def test_the_waits_are_capped(waits, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "llm_max_attempts", 6)
    monkeypatch.setattr(get_settings(), "llm_retry_budget_s", 1000.0)
    await retry.with_retries(Flaky(*[rate_limited() for _ in range(5)]), what="test")
    assert waits == [0.5, 1.0, 2.0, 4.0, 4.0]  # never above llm_retry_max_delay_s


async def test_the_jitter_spreads_waits_below_the_ceiling(monkeypatch) -> None:
    seen: list[tuple[float, float]] = []

    def uniform(low: float, high: float) -> float:
        seen.append((low, high))
        return low

    monkeypatch.setattr(retry, "random", SimpleNamespace(uniform=uniform))
    await retry.with_retries(Flaky(rate_limited()), what="test")
    assert seen == [(0, 0.5)]  # anywhere from 0 to the ceiling, so clients don't retry in lockstep


async def test_gives_up_after_the_attempt_limit_and_raises_the_last_error(waits) -> None:
    flaky = Flaky(*[rate_limited() for _ in range(10)])
    with pytest.raises(anthropic.RateLimitError):
        await retry.with_retries(flaky, what="test")
    assert flaky.calls == get_settings().llm_max_attempts == 3
    assert len(waits) == 2


@pytest.mark.parametrize(
    "error",
    [
        anthropic.BadRequestError("bad", response=response(400), body=None),
        anthropic.AuthenticationError("key", response=response(401), body=None),
        anthropic.NotFoundError("model", response=response(404), body=None),
        openai.AuthenticationError("key", response=response(401), body=None),
        openai.RateLimitError("out of credit", response=response(429), body={"code": "insufficient_quota"}),
        ValueError("a bug is not a network blip"),
    ],
)
async def test_errors_that_waiting_cannot_fix_fail_at_once(waits, error) -> None:
    flaky = Flaky(error)
    with pytest.raises(type(error)):
        await retry.with_retries(flaky, what="test")
    assert flaky.calls == 1 and waits == []


@pytest.mark.parametrize(
    "error",
    [
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.APITimeoutError(request=REQUEST),
        openai.APIConnectionError(request=REQUEST),
        openai.InternalServerError("oops", response=response(503), body=None),
        openai.RateLimitError("slow down", response=response(429), body=None),
    ],
)
async def test_other_flaky_failures_are_retried_too(waits, error) -> None:
    flaky = Flaky(error)
    assert await retry.with_retries(flaky, what="test") == "ok"
    assert flaky.calls == 2


async def test_no_new_attempt_starts_after_the_time_budget(waits, monkeypatch) -> None:
    """A call that hung until its timeout must not be retried: the visitor has waited enough."""
    clock = iter([0.0, 25.0, 25.0, 25.0])  # start, then 25 s later (budget is 20 s)
    monkeypatch.setattr(retry, "time", SimpleNamespace(monotonic=lambda: next(clock)))  # only this module sees it
    flaky = Flaky(rate_limited(), rate_limited())
    with pytest.raises(anthropic.RateLimitError):
        await retry.with_retries(flaky, what="test")
    assert flaky.calls == 1 and waits == []


# --- through the real call sites ---------------------------------------------------------------


async def test_the_agent_loop_survives_a_blip_and_bills_the_answer_once(waits) -> None:
    client = FakeClient([rate_limited(), make_response([text_block("Hello!")], input_tokens=120, output_tokens=15)])
    result = await generate_reply_with_tools(
        client, model="m", system_prompt="s", messages=[{"role": "user", "content": "hi"}], tools=[], run_tool=None  # type: ignore[arg-type]
    )
    assert result.text == "Hello!"
    assert len(client.messages.calls) == 2  # the failed attempt and the good one
    assert len(result.steps) == 1  # but only the good one is a step...
    assert (result.input_tokens, result.output_tokens) == (120, 15)  # ...so it is metered once
    assert len(waits) == 1


async def test_the_single_call_reply_is_retried_too(waits) -> None:
    client = FakeClient([overloaded(), make_response([text_block("Hi")])])
    reply = await generate_reply(client, model="m", system_prompt="s", messages=[{"role": "user", "content": "hi"}])
    assert reply.text == "Hi" and len(client.messages.calls) == 2


async def test_embeddings_are_retried(waits) -> None:
    class Embeddings:
        def __init__(self) -> None:
            self.calls = 0

        async def create(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise openai.RateLimitError("slow down", response=response(429), body=None)
            return type("R", (), {"data": [type("D", (), {"index": 0, "embedding": [0.5]})()]})()

    embedder = OpenAIEmbedder("sk-test-not-real", "text-embedding-3-small", 1)
    embedder.client = type("C", (), {"embeddings": Embeddings()})()  # type: ignore[assignment]
    assert await embedder.embed(["hello"]) == [[0.5]]
    assert embedder.client.embeddings.calls == 2


async def test_the_sdks_own_retry_is_off_so_attempts_do_not_multiply() -> None:
    from app.llm import get_anthropic_client

    assert get_anthropic_client().max_retries == 0
    assert OpenAIEmbedder("sk-test-not-real", "m", 1).client.max_retries == 0


async def test_a_visitor_gets_a_normal_reply_when_claude_blips_once(client, monkeypatch, waits) -> None:
    await create_tenant(client)
    fake = FakeClient([rate_limited(), make_response([text_block("We open at 9.")])])
    monkeypatch.setattr("app.api.chat.get_anthropic_client", lambda: fake)
    resp = await client.post(
        "/v1/chat",
        json={"tenant_slug": "acme-dental", "messages": [{"role": "user", "content": "Hours?"}]},
        headers={"Origin": "https://acme-dental.example"},
    )
    assert resp.status_code == 200 and resp.json()["reply"] == "We open at 9."


async def test_a_long_outage_still_ends_in_the_usual_error_after_bounded_attempts(client, monkeypatch, waits) -> None:
    await create_tenant(client)
    fake = FakeClient([overloaded()])  # fails every time
    monkeypatch.setattr("app.api.chat.get_anthropic_client", lambda: fake)
    resp = await client.post(
        "/v1/chat",
        json={"tenant_slug": "acme-dental", "messages": [{"role": "user", "content": "Hours?"}]},
        headers={"Origin": "https://acme-dental.example"},
    )
    assert resp.status_code == 502
    assert len(fake.messages.calls) == get_settings().llm_max_attempts


def test_fallback_text_is_unchanged() -> None:
    assert "contact the business directly" in FALLBACK_REPLY
