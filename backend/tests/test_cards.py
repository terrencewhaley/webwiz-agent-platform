"""Answer cards: what Claude may put under a reply, and what the server refuses to pass on.

Claude only supplies words. Every card is re-validated, prices must come from this
tenant's own documents, and the only link is the tenant's own https booking URL.
"""

import uuid

import pytest
from pydantic import ValidationError

from app.chat_schemas import ChatResponse
from app.db import SessionLocal
from app.llm import FALLBACK_REPLY
from app.models import Tenant
from app.tools import TurnContext, price_is_documented, run_tool
from tests.conftest import create_tenant
from tests.fakes import make_response, text_block, tool_use_block
from tests.test_agent_loop import add_rule, answer, ask, chat, script

LATTE = "Latte costs $4.50 and a croissant costs $3.25"


async def run(client, tenant: dict, name: str, arguments: object, ctx: TurnContext | None = None) -> dict:
    async with SessionLocal() as s:
        return await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), name, arguments, ctx)


def with_text(text: str, tool_blocks):
    """Claude writes a message AND asks for tools in the same turn."""
    return make_response([text_block(text), *tool_blocks], stop_reason="tool_use")


# --- each card type ----------------------------------------------------------------


async def test_each_card_type_is_built_from_claudes_words(client) -> None:
    tenant = await create_tenant(client, calendar_url="https://cal.example/acme")
    ctx = TurnContext(known_text=[LATTE])

    await run(client, tenant, "offer_choices", {"options": [{"label": "Latte", "price": "$4.50", "detail": "12 oz", "quantity": 1}], "quantity": True}, ctx)
    await run(client, tenant, "offer_times", {"times": [{"day": "Tuesday", "time": "2:00 PM"}]}, ctx)
    assert ctx.cards == [
        {"type": "choices", "options": [{"label": "Latte", "detail": "12 oz", "price": "$4.50", "quantity": 1}], "quantity": True},
        {"type": "times", "times": [{"day": "Tuesday", "time": "2:00 PM"}]},
    ]

    ctx = TurnContext()
    await run(client, tenant, "ask_contact_details", {}, ctx)
    assert ctx.cards == [{"type": "contact"}]


async def test_the_card_tool_result_tells_claude_not_to_repeat_it(client) -> None:
    tenant = await create_tenant(client)
    result = await run(client, tenant, "offer_times", {"times": [{"day": "Mon", "time": "9 AM"}]}, TurnContext())
    assert result["shown"] is True


# --- limits ------------------------------------------------------------------------

OPT = {"label": "Latte"}


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("offer_choices", {"options": [OPT] * 9}),
        ("offer_choices", {"options": []}),
        ("offer_choices", {"options": [{"label": "x" * 81}]}),
        ("offer_choices", {"options": [{"label": "ok", "detail": "x" * 161}]}),
        ("offer_choices", {"options": [{"label": "ok", "price": "x" * 21}]}),
        ("offer_choices", {"options": [{"label": "ok", "quantity": 21}]}),
        ("offer_choices", {"options": [{"label": "ok", "quantity": -1}]}),
        ("offer_times", {"times": [{"day": "Mon", "time": "9 AM"}] * 13}),
        ("offer_times", {"times": []}),
    ],
)
async def test_limits_are_enforced(client, tool, arguments) -> None:
    from app.tools import ToolError

    tenant = await create_tenant(client)
    ctx = TurnContext()
    with pytest.raises(ToolError, match="Invalid arguments"):
        await run(client, tenant, tool, arguments, ctx)
    assert ctx.cards == []


async def test_the_limits_exactly_at_the_edge_are_fine(client) -> None:
    tenant = await create_tenant(client)
    ctx = TurnContext()
    await run(client, tenant, "offer_choices", {"options": [{"label": "x" * 80, "detail": "d" * 160, "quantity": 20}] * 8}, ctx)
    await run(client, tenant, "offer_times", {"times": [{"day": "Mon", "time": "9 AM"}] * 12}, ctx)
    assert len(ctx.cards) == 2


async def test_a_third_card_in_one_reply_is_refused(client) -> None:
    from app.tools import ToolError

    tenant = await create_tenant(client)
    ctx = TurnContext()
    await run(client, tenant, "ask_contact_details", {}, ctx)
    await run(client, tenant, "ask_contact_details", {}, ctx)
    with pytest.raises(ToolError, match="At most 2 cards"):
        await run(client, tenant, "ask_contact_details", {}, ctx)
    assert len(ctx.cards) == 2


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("offer_choices", {"options": [OPT], "tenant_id": "x"}),
        ("offer_choices", {"options": [{"label": "ok", "url": "https://evil.example"}]}),
        ("offer_times", {"times": [{"day": "Mon", "time": "9", "link": "https://evil.example"}]}),
        ("offer_times", {"times": [{"day": "Mon", "time": "9"}], "url": "https://evil.example"}),
        ("ask_contact_details", {"url": "https://evil.example"}),
    ],
)
async def test_extra_arguments_are_rejected_so_claude_cannot_add_links_or_tenants(client, tool, arguments) -> None:
    from app.tools import ToolError

    tenant = await create_tenant(client)
    with pytest.raises(ToolError, match="Invalid arguments"):
        await run(client, tenant, tool, arguments, TurnContext())


def test_the_response_model_refuses_a_card_it_does_not_know() -> None:
    with pytest.raises(ValidationError):
        ChatResponse(reply="x", lead_captured=False, cards=[{"type": "video", "url": "https://x.example"}])


# --- the price check -----------------------------------------------------------------


async def test_a_real_price_is_kept_and_an_invented_one_is_dropped_but_the_option_stays(client) -> None:
    tenant = await create_tenant(client)
    ctx = TurnContext(known_text=[LATTE])
    options = [{"label": "Latte", "price": "$4.50"}, {"label": "Mocha", "price": "$9.99"}, {"label": "Tea", "price": "free"}]
    result = await run(client, tenant, "offer_choices", {"options": options}, ctx)
    assert ctx.cards[0]["options"] == [{"label": "Latte", "price": "$4.50"}, {"label": "Mocha"}, {"label": "Tea"}]
    assert "2 price(s) were removed" in result["note"]


@pytest.mark.parametrize(
    ("price", "ok"),
    [("$4.50", True), ("4.5", True), ("USD 4.50", True), ("$3.25", True), ("$3.25-$4.50", True), ("$3.25-$5", False), ("$45", False), ("free", False), ("", False)],
)
def test_price_matching_rules(price, ok) -> None:
    assert price_is_documented(price, [LATTE]) is ok


async def test_a_price_from_a_search_this_turn_counts(client, monkeypatch) -> None:
    tenant = await create_tenant(client)
    await add_rule(client, tenant["id"], "Menu", LATTE)
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "search_tenant_docs", {"query": LATTE})]),
        with_text("We have a latte.", [tool_use_block("t2", "offer_choices", {"options": [{"label": "Latte", "price": "$4.50"}]})]),
    )
    resp = await chat(client, "What drinks do you have?")
    assert resp.json()["cards"][0]["options"] == [{"label": "Latte", "price": "$4.50"}]
    assert len(fake.messages.calls) == 2


async def test_another_tenants_price_is_dropped(client, monkeypatch) -> None:
    a = await create_tenant(client, "tenant-a")
    await create_tenant(client, "tenant-b")
    await add_rule(client, a["id"], "Secret menu", "Truffle costs $88.88")
    script(
        monkeypatch,
        ask([tool_use_block("t1", "search_tenant_docs", {"query": "Truffle costs $88.88"})]),
        with_text("Here you go.", [tool_use_block("t2", "offer_choices", {"options": [{"label": "Truffle", "price": "$88.88"}]})]),
    )
    resp = await chat(client, "Truffle costs $88.88", slug="tenant-b", origin="https://tenant-b.example")
    assert resp.status_code == 200
    assert resp.json()["cards"][0]["options"] == [{"label": "Truffle"}]  # B has no such document


# --- the link card ---------------------------------------------------------------------


async def test_the_link_card_comes_only_from_the_tenants_own_https_address(client) -> None:
    from app.tools import ToolError

    tenant = await create_tenant(client, calendar_url="https://cal.example/acme")
    ctx = TurnContext()
    await run(client, tenant, "get_booking_link", {}, ctx)
    assert ctx.cards == [{"type": "link", "label": "Book online", "url": "https://cal.example/acme"}]

    plain = await create_tenant(client, "plain", calendar_url="http://cal.example/plain")
    ctx = TurnContext()
    with pytest.raises(ToolError, match="no booking link"):
        await run(client, plain, "get_booking_link", {}, ctx)
    assert ctx.cards == []

    none = await create_tenant(client, "none")
    with pytest.raises(ToolError):
        await run(client, none, "get_booking_link", {}, ctx)
    assert ctx.cards == []


async def test_the_link_card_reaches_the_visitor(client, monkeypatch) -> None:
    await create_tenant(client, calendar_url="https://cal.example/acme")
    script(
        monkeypatch,
        ask([tool_use_block("t1", "get_booking_link", {})]),
        answer("You can book with the button below."),
    )
    body = (await chat(client, "Can I book?")).json()
    assert body["cards"] == [{"type": "link", "label": "Book online", "url": "https://cal.example/acme"}]


# --- the reply itself ------------------------------------------------------------------


async def test_no_cards_key_when_there_are_none(client, monkeypatch) -> None:
    await create_tenant(client)
    script(monkeypatch, answer("Hello!"))
    body = (await chat(client)).json()
    assert "cards" not in body and set(body) == {"reply", "lead_captured"}


async def test_message_plus_a_card_tool_is_one_claude_call(client, monkeypatch) -> None:
    await create_tenant(client)
    fake = script(
        monkeypatch,
        with_text("We have a latte or a mocha. Which would you like?", [tool_use_block("t1", "offer_choices", {"options": [{"label": "Latte"}, {"label": "Mocha"}]})]),
        answer("SHOULD NEVER BE ASKED FOR"),
    )
    body = (await chat(client)).json()
    assert len(fake.messages.calls) == 1
    assert body["reply"] == "We have a latte or a mocha. Which would you like?"
    assert [o["label"] for o in body["cards"][0]["options"]] == ["Latte", "Mocha"]


async def test_a_card_tool_with_no_message_still_gets_the_follow_up_call(client, monkeypatch) -> None:
    await create_tenant(client)
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "ask_contact_details", {})]),
        answer("Please leave your details below."),
    )
    body = (await chat(client)).json()
    assert len(fake.messages.calls) == 2
    assert body["reply"] == "Please leave your details below." and body["cards"] == [{"type": "contact"}]


async def test_message_plus_a_non_card_tool_keeps_going(client, monkeypatch) -> None:
    await create_tenant(client)
    fake = script(
        monkeypatch,
        with_text("Let me check.", [tool_use_block("t1", "search_tenant_docs", {"query": "hours"})]),
        answer("We open at 9."),
    )
    assert (await chat(client)).json()["reply"] == "We open at 9."
    assert len(fake.messages.calls) == 2


async def test_a_failed_card_tool_never_breaks_the_reply(client, monkeypatch) -> None:
    await create_tenant(client)
    fake = script(
        monkeypatch,
        with_text("We have a latte.", [tool_use_block("t1", "offer_choices", {"options": "not a list"})]),
    )
    resp = await chat(client)
    assert resp.status_code == 200
    body = resp.json()
    assert body["reply"] == "We have a latte." and "cards" not in body
    assert len(fake.messages.calls) == 1


async def test_cards_are_dropped_when_the_reply_is_only_the_fallback(client, monkeypatch) -> None:
    await create_tenant(client)
    script(monkeypatch, ask([tool_use_block("t1", "ask_contact_details", {})]))  # never answers
    body = (await chat(client)).json()
    assert body["reply"] == FALLBACK_REPLY and "cards" not in body


async def test_cards_do_not_leak_between_messages(client, monkeypatch) -> None:
    await create_tenant(client)
    script(
        monkeypatch,
        with_text("Which?", [tool_use_block("t1", "offer_choices", {"options": [OPT]})]),
        answer("Fine."),
    )
    assert "cards" in (await chat(client)).json()
    assert "cards" not in (await chat(client, "thanks")).json()
