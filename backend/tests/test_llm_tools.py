"""The bounded agent loop (generate_reply_with_tools), driven by a scripted fake Claude.

No network, no cost: FakeClient hands back prepared responses in order and records
every request, so each test can check exactly what was sent on each turn.
"""

import json

import pytest

from app.llm import FALLBACK_REPLY, OUT_OF_TURNS_NOTE, REFUSAL_REPLY, generate_reply_with_tools
from app.tools import TOOL_DEFINITIONS, ToolError
from tests.fakes import FakeClient, make_response, text_block, thinking_block, tool_use_block

LEAD_ARGS = {"visitor_name": "Sam", "visitor_contact": "sam@example.com", "inquiry_summary": "Cleaning"}
HISTORY = [{"role": "user", "content": "I'm Sam, sam@example.com, please call me about a cleaning"}]


def scripted_client():
    """Claude asks for capture_lead first, then (after seeing the result) answers."""
    ask = make_response(
        [thinking_block(), tool_use_block("toolu_1", "capture_lead", LEAD_ARGS)],
        stop_reason="tool_use",
        input_tokens=300,
        output_tokens=50,
    )
    answer = make_response([text_block("Thanks Sam, we'll call you!")], input_tokens=400, output_tokens=30)
    return FakeClient([ask, answer]), ask


async def call(client, run_tool, **kwargs):
    return await generate_reply_with_tools(
        client,
        model="m",
        system_prompt="s",
        messages=HISTORY,
        tools=TOOL_DEFINITIONS,
        run_tool=run_tool,
        **kwargs,
    )


async def ok_tool(name, arguments):
    return {"ok": name}


async def test_runs_the_tool_then_returns_the_final_text() -> None:
    client, _ = scripted_client()
    seen = []

    async def run_tool(name, arguments):
        seen.append((name, arguments))
        return {"lead_id": "L1", "notified": True}

    result = await call(client, run_tool)
    assert result.text == "Thanks Sam, we'll call you!"
    assert seen == [("capture_lead", LEAD_ARGS)]


async def test_records_every_round_trip_with_its_tool_calls() -> None:
    client, _ = scripted_client()

    async def run_tool(name, arguments):
        return {"lead_id": "L1"}

    result = await call(client, run_tool)
    first, second = result.steps
    assert (first.step, first.stop_reason, first.input_tokens, first.output_tokens) == (1, "tool_use", 300, 50)
    assert (second.step, second.stop_reason, second.input_tokens) == (2, "end_turn", 400)
    (tc,) = first.tool_calls
    assert (tc.id, tc.name, tc.arguments, tc.result, tc.error) == ("toolu_1", "capture_lead", LEAD_ARGS, {"lead_id": "L1"}, None)
    assert second.tool_calls == []
    assert all(isinstance(s.duration_ms, int) for s in result.steps)


async def test_token_totals_add_up_across_every_turn() -> None:
    client, _ = scripted_client()
    result = await call(client, ok_tool)
    assert (result.input_tokens, result.output_tokens) == (300 + 400, 50 + 30)


async def test_sends_tools_and_the_tool_result_back_to_claude() -> None:
    client, ask = scripted_client()

    async def run_tool(name, arguments):
        return {"lead_id": "L1"}

    await call(client, run_tool)
    first_call, second_call = client.messages.calls
    assert first_call["tools"] == TOOL_DEFINITIONS and first_call["system"] == "s"
    assert "tool_choice" not in first_call  # Claude is free to choose on early turns

    msgs = second_call["messages"]
    assert msgs[0] == HISTORY[0]
    assert msgs[1] == {"role": "assistant", "content": ask.content}  # thinking block kept
    assert msgs[2]["role"] == "user"
    (result_block,) = msgs[2]["content"]
    assert result_block["type"] == "tool_result" and result_block["tool_use_id"] == "toolu_1"
    assert json.loads(result_block["content"]) == {"lead_id": "L1"}
    assert result_block["is_error"] is False
    assert HISTORY == [HISTORY[0]]  # the caller's list was not modified


async def test_a_failing_tool_is_reported_to_claude_not_raised() -> None:
    client, _ = scripted_client()

    async def run_tool(name, arguments):
        raise ToolError("Invalid arguments for capture_lead (visitor_contact: must be an email)")

    result = await call(client, run_tool)
    assert result.text == "Thanks Sam, we'll call you!"  # the loop carried on
    (tc,) = result.steps[0].tool_calls
    assert tc.result is None and "Invalid arguments" in tc.error
    (block,) = client.messages.calls[1]["messages"][2]["content"]
    assert block["is_error"] is True and "Invalid arguments" in block["content"]


async def test_an_unexpected_tool_crash_does_not_take_down_the_chat() -> None:
    client, _ = scripted_client()

    async def run_tool(name, arguments):
        raise RuntimeError("database exploded: password=hunter2")

    result = await call(client, run_tool)
    assert result.text == "Thanks Sam, we'll call you!"
    (tc,) = result.steps[0].tool_calls
    assert "hunter2" not in tc.error  # internals never go to the model
    (block,) = client.messages.calls[1]["messages"][2]["content"]
    assert block["is_error"] is True and "hunter2" not in block["content"]


@pytest.mark.parametrize("malformed", ["just a string", None, ["a", "list"], 42])
async def test_malformed_tool_arguments_are_handed_to_the_tool_runner_to_reject(malformed) -> None:
    ask = make_response([tool_use_block("t1", "capture_lead", malformed)], stop_reason="tool_use")
    client = FakeClient([ask, make_response([text_block("Sorry, could you repeat your details?")])])
    received = []

    async def run_tool(name, arguments):
        received.append(arguments)
        raise ToolError("Arguments for capture_lead must be a JSON object. Try again.")

    result = await call(client, run_tool)
    assert received == [malformed]  # the raw value reaches validation; nothing is silently fixed
    assert result.text == "Sorry, could you repeat your details?"
    (tc,) = result.steps[0].tool_calls
    assert isinstance(tc.arguments, dict) and tc.error  # trace-safe even for junk input


async def test_parallel_tool_calls_come_back_in_a_single_user_message() -> None:
    ask = make_response(
        [tool_use_block("t1", "get_booking_link", {}), tool_use_block("t2", "capture_lead", LEAD_ARGS)],
        stop_reason="tool_use",
    )
    client = FakeClient([ask, make_response([text_block("Done")])])
    result = await call(client, ok_tool)
    blocks = client.messages.calls[1]["messages"][2]["content"]
    assert [b["tool_use_id"] for b in blocks] == ["t1", "t2"]
    assert [tc.name for tc in result.steps[0].tool_calls] == ["get_booking_link", "capture_lead"]


async def test_a_plain_answer_needs_no_tools() -> None:
    client = FakeClient(make_response([text_block("We open at 9.")]))

    async def run_tool(name, arguments):
        raise AssertionError("should not be called")

    result = await call(client, run_tool)
    assert result.text == "We open at 9." and len(result.steps) == 1 and result.steps[0].tool_calls == []


# --- The turn cap ---------------------------------------------------------------


async def test_the_loop_stops_at_max_turns_and_never_runs_tools_it_cannot_answer() -> None:
    forever = make_response(
        [tool_use_block("t", "get_booking_link", {})], stop_reason="tool_use", input_tokens=100, output_tokens=10
    )
    client = FakeClient(forever)  # Claude keeps asking for a tool, endlessly
    runs = []

    async def run_tool(name, arguments):
        runs.append(name)
        return {}

    result = await call(client, run_tool, max_turns=3)
    assert len(client.messages.calls) == 3  # exactly the budget, no more
    assert len(runs) == 2  # the third turn's request was NOT executed
    assert result.text == FALLBACK_REPLY
    assert (result.input_tokens, result.output_tokens) == (300, 30)  # every spent turn is counted


async def test_the_last_turn_tells_claude_to_answer_without_tools() -> None:
    ask = make_response([tool_use_block("t", "get_booking_link", {})], stop_reason="tool_use")
    client = FakeClient([ask, make_response([text_block("Here you go: https://cal.example")])])
    result = await call(client, ok_tool, max_turns=2)
    first, last = client.messages.calls
    assert first["system"] == "s"  # early turns: untouched
    assert last["system"] == "s" + OUT_OF_TURNS_NOTE  # budget spent: answer now
    assert last["tools"] == TOOL_DEFINITIONS  # still defined: earlier tool blocks need them
    assert result.text == "Here you go: https://cal.example"  # a real answer, not the fallback


async def test_never_uses_tool_choice_none() -> None:
    """Regression: against the live model, tool_choice={"type": "none"} returned only a
    hidden thinking block (an empty reply), so the loop must not send it."""
    ask = make_response([tool_use_block("t", "get_booking_link", {})], stop_reason="tool_use")
    client = FakeClient([ask, ask, make_response([text_block("ok")])])
    await call(client, ok_tool, max_turns=3)
    assert all("tool_choice" not in c for c in client.messages.calls)


async def test_max_turns_of_one_is_a_single_call_told_not_to_use_tools() -> None:
    client = FakeClient(make_response([text_block("Hello!")]))
    result = await call(client, ok_tool, max_turns=1)
    (only,) = client.messages.calls
    assert only["system"].endswith(OUT_OF_TURNS_NOTE) and result.text == "Hello!"


async def test_max_turns_must_be_positive() -> None:
    with pytest.raises(ValueError):
        await call(FakeClient(make_response([text_block("x")])), ok_tool, max_turns=0)


# --- Odd endings ----------------------------------------------------------------


async def test_a_refusal_mid_loop_returns_the_polite_message() -> None:
    ask = make_response([tool_use_block("t", "get_booking_link", {})], stop_reason="tool_use")
    client = FakeClient([ask, make_response([], stop_reason="refusal")])
    result = await call(client, ok_tool)
    assert result.text == REFUSAL_REPLY and len(result.steps) == 2


async def test_an_empty_final_answer_becomes_the_fallback() -> None:
    client = FakeClient(make_response([thinking_block()]))  # no text block at all
    result = await call(client, ok_tool)
    assert result.text == FALLBACK_REPLY


async def test_tool_use_stop_with_nothing_to_run_does_not_send_an_empty_message() -> None:
    client = FakeClient(make_response([thinking_block()], stop_reason="tool_use"))
    result = await call(client, ok_tool)
    assert result.text == FALLBACK_REPLY
    assert len(client.messages.calls) == 1  # we stopped instead of sending an invalid request
