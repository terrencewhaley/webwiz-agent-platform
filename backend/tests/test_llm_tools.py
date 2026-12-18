"""Tests for YOUR second exercise: generate_reply_with_tools() in app/llm.py.

Until you start, these show as "xfailed" (expected failure), so the suite stays
green. Once your function works they pass ("xpassed"). A WRONG implementation
fails loudly, since only NotImplementedError is expected.
"""

import json

import pytest

from app.llm import generate_reply_with_tools
from app.tools import TOOL_DEFINITIONS, ToolError
from tests.fakes import FakeClient, make_response, text_block, thinking_block, tool_use_block

pytestmark = pytest.mark.xfail(
    raises=NotImplementedError, reason="Your turn: write generate_reply_with_tools()"
)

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


async def test_sends_tools_and_the_tool_result_back_to_claude() -> None:
    client, ask = scripted_client()

    async def run_tool(name, arguments):
        return {"lead_id": "L1"}

    await call(client, run_tool)
    first_call, second_call = client.messages.calls
    assert first_call["tools"] == TOOL_DEFINITIONS and first_call["system"] == "s"

    # The follow-up carries: the original message, Claude's turn UNCHANGED, then ONE user
    # message holding the tool result.
    msgs = second_call["messages"]
    assert msgs[0] == HISTORY[0]
    assert msgs[1] == {"role": "assistant", "content": ask.content}  # thinking block kept
    assert msgs[2]["role"] == "user"
    (result_block,) = msgs[2]["content"]
    assert result_block["type"] == "tool_result" and result_block["tool_use_id"] == "toolu_1"
    assert json.loads(result_block["content"]) == {"lead_id": "L1"}
    assert not result_block.get("is_error")
    assert HISTORY == [HISTORY[0]]  # the caller's list was not modified


async def test_a_failing_tool_is_reported_to_claude_not_raised() -> None:
    client, _ = scripted_client()

    async def run_tool(name, arguments):
        raise ToolError("Invalid lead details (visitor_contact: must be an email or phone)")

    result = await call(client, run_tool)
    assert result.text == "Thanks Sam, we'll call you!"  # the loop carried on
    (tc,) = result.steps[0].tool_calls
    assert tc.result is None and "Invalid lead details" in tc.error
    (block,) = client.messages.calls[1]["messages"][2]["content"]
    assert block["is_error"] is True and "Invalid lead details" in block["content"]


async def test_parallel_tool_calls_come_back_in_a_single_user_message() -> None:
    ask = make_response(
        [tool_use_block("t1", "get_booking_link", {}), tool_use_block("t2", "capture_lead", LEAD_ARGS)],
        stop_reason="tool_use",
    )
    client = FakeClient([ask, make_response([text_block("Done")])])

    async def run_tool(name, arguments):
        return {"ok": name}

    result = await call(client, run_tool)
    blocks = client.messages.calls[1]["messages"][2]["content"]
    assert [b["tool_use_id"] for b in blocks] == ["t1", "t2"]
    assert [tc.name for tc in result.steps[0].tool_calls] == ["get_booking_link", "capture_lead"]


async def test_a_plain_answer_needs_no_tools() -> None:
    client = FakeClient(make_response([text_block("We open at 9.")]))

    async def run_tool(name, arguments):
        raise AssertionError("should not be called")

    result = await call(client, run_tool)
    assert result.text == "We open at 9." and len(result.steps) == 1 and result.steps[0].tool_calls == []


async def test_gives_up_politely_after_max_steps() -> None:
    forever = make_response([tool_use_block("t", "get_booking_link", {})], stop_reason="tool_use")
    client = FakeClient(forever)  # Claude keeps asking for a tool, endlessly

    async def run_tool(name, arguments):
        return {}

    result = await call(client, run_tool, max_steps=3)
    assert len(client.messages.calls) == 3 and len(result.steps) == 3
    assert result.text  # a non-empty fallback message for the visitor
