"""Tests for app/llm.py. No real API calls: a fake client stands in for Claude.

The fake returns a response shaped like the real one, including the gotcha that
newer Claude models put a "thinking" block BEFORE the text block.
"""

from types import SimpleNamespace

from app.llm import REFUSAL_REPLY, build_system_prompt, generate_reply


def make_response(blocks, *, stop_reason="end_turn", input_tokens=120, output_tokens=15):
    return SimpleNamespace(
        content=blocks,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakeClient:
    def __init__(self, response):
        self.messages = FakeMessages(response)


THINKING = SimpleNamespace(type="thinking", thinking="")  # note: no .text attribute
HELLO = SimpleNamespace(type="text", text="We're open 9 to 5.")


# --- Already written for you: these should pass right now ----------------------


def test_system_prompt_includes_rules_instructions_and_numbered_slices() -> None:
    prompt = build_system_prompt("Be warm.", ["Open 9-5.", "We take Delta Dental."])
    assert "Be warm." in prompt
    assert "[1] Open 9-5." in prompt and "[2] We take Delta Dental." in prompt
    assert "ONLY from the business information" in prompt


def test_system_prompt_handles_no_slices() -> None:
    assert "(no business information found)" in build_system_prompt("Be warm.", [])


# --- Yours: red until generate_reply() is written -----------------------------


async def test_returns_text_and_token_counts() -> None:
    client = FakeClient(make_response([HELLO], input_tokens=120, output_tokens=15))
    reply = await generate_reply(
        client, model="m", system_prompt="s", messages=[{"role": "user", "content": "Hours?"}]
    )
    assert reply.text == "We're open 9 to 5."
    assert reply.input_tokens == 120
    assert reply.output_tokens == 15
    assert reply.stop_reason == "end_turn"


async def test_skips_thinking_blocks() -> None:
    client = FakeClient(make_response([THINKING, HELLO]))
    reply = await generate_reply(
        client, model="m", system_prompt="s", messages=[{"role": "user", "content": "Hours?"}]
    )
    assert reply.text == "We're open 9 to 5."


async def test_joins_multiple_text_blocks() -> None:
    parts = [SimpleNamespace(type="text", text="Hello "), SimpleNamespace(type="text", text="there!")]
    client = FakeClient(make_response([THINKING, *parts]))
    reply = await generate_reply(
        client, model="m", system_prompt="s", messages=[{"role": "user", "content": "Hi"}]
    )
    assert reply.text == "Hello there!"


async def test_sends_the_right_request_to_claude() -> None:
    client = FakeClient(make_response([HELLO]))
    history = [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello! How can I help?"},
        {"role": "user", "content": "Hours?"},
    ]
    await generate_reply(
        client, model="claude-test", system_prompt="BE NICE", messages=history, max_tokens=500
    )
    (call,) = client.messages.calls
    assert call["model"] == "claude-test"
    assert call["system"] == "BE NICE"  # the system prompt is its own field, not a message
    assert call["messages"] == history
    assert call["max_tokens"] == 500


async def test_refusal_returns_a_polite_message() -> None:
    client = FakeClient(make_response([], stop_reason="refusal"))
    reply = await generate_reply(
        client, model="m", system_prompt="s", messages=[{"role": "user", "content": "x"}]
    )
    assert reply.text == REFUSAL_REPLY
    assert reply.stop_reason == "refusal"


def test_the_shared_claude_client_has_a_short_timeout_and_leaves_retries_to_our_backoff(monkeypatch) -> None:
    """The SDK default is a 10-minute timeout, which would leave a visitor's chat hanging."""
    from app.llm import get_anthropic_client

    get_anthropic_client.cache_clear()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    client = get_anthropic_client()
    assert client.timeout == 60.0 and client.max_retries == 0  # app/retry.py does the retrying
    get_anthropic_client.cache_clear()


def test_replies_are_requested_as_plain_text() -> None:
    """The chat window shows text exactly as written, so markdown would appear as literal asterisks."""
    from app.llm import RULES

    assert "plain text only" in RULES and "no markdown" in RULES
