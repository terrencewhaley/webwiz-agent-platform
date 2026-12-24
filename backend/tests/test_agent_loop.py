"""POST /v1/chat with tools ON: the real loop + real tools + real Postgres, scripted Claude.

Only Claude is faked. Embeddings use the deterministic fake backend, so a search for
a chunk's exact text scores a perfect 1.0, which makes any cross-tenant leak obvious.
"""

import json
import uuid

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.llm import FALLBACK_REPLY, OUT_OF_TURNS_NOTE
from app.models import Lead, UsageEvent
from tests.conftest import ADMIN_HEADERS, create_tenant
from tests.fakes import FakeClient, make_response, text_block, thinking_block, tool_use_block

ORIGIN = "https://acme-dental.example"
SAM = {"visitor_name": "Sam Rivera", "visitor_contact": "sam@example.com", "inquiry_summary": "Wants a cleaning"}


async def add_rule(client, tenant_id: str, title: str, content: str) -> None:
    resp = await client.post(
        f"/v1/admin/tenants/{tenant_id}/sources/rule",
        json={"title": title, "content": content},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 201, resp.text


def script(monkeypatch, *responses) -> FakeClient:
    """Install a scripted Claude, with tools switched on."""
    fake = FakeClient(list(responses))
    monkeypatch.setattr(get_settings(), "enable_tools", True)
    monkeypatch.setattr("app.api.chat.get_anthropic_client", lambda: fake)
    return fake


def ask(tool_blocks, in_tokens=100, out_tokens=10):
    return make_response([thinking_block(), *tool_blocks], stop_reason="tool_use", input_tokens=in_tokens, output_tokens=out_tokens)


def answer(text, in_tokens=100, out_tokens=10):
    return make_response([text_block(text)], input_tokens=in_tokens, output_tokens=out_tokens)


async def chat(client, text="Hi", slug="acme-dental", origin=ORIGIN, admin_key=None):
    headers = {"Origin": origin}
    if admin_key:
        headers["X-Admin-Key"] = admin_key
    return await client.post(
        "/v1/chat",
        json={"tenant_slug": slug, "messages": [{"role": "user", "content": text}]},
        headers=headers,
    )


def tool_results_sent(fake: FakeClient, call_index: int) -> list[dict]:
    """The tool_result blocks Claude was shown at the start of request #call_index."""
    return fake.messages.calls[call_index]["messages"][-1]["content"]


async def all_leads() -> list[Lead]:
    async with SessionLocal() as s:
        return list((await s.scalars(select(Lead))).all())


# --- Multi-step: search docs -> save lead -> answer ------------------------------


async def test_search_then_capture_lead_then_answer(client, monkeypatch, capsys) -> None:
    acme = await create_tenant(client)
    await add_rule(client, acme["id"], "Insurance", "We accept Delta Dental and Cigna")
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "search_tenant_docs", {"query": "We accept Delta Dental and Cigna"})], 300, 40),
        ask([tool_use_block("t2", "capture_lead", SAM)], 500, 60),
        answer("Thanks Sam! We accept Delta Dental, and the team will email you.", 650, 45),
    )

    resp = await chat(client, "Do you take Delta Dental? I'm Sam, sam@example.com, I'd like a cleaning.")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "reply": "Thanks Sam! We accept Delta Dental, and the team will email you.",
        "lead_captured": True,
    }
    assert len(fake.messages.calls) == 3

    # Step 1's search result reached Claude, with the real chunk text.
    (search_result,) = tool_results_sent(fake, 1)
    assert search_result["is_error"] is False
    hits = json.loads(search_result["content"])["results"]
    assert hits[0]["text"] == "We accept Delta Dental and Cigna" and hits[0]["source"] == "Insurance"

    # Step 2 saved the lead for this tenant and alerted the owner (console strategy).
    (lead,) = await all_leads()
    assert str(lead.tenant_id) == acme["id"] and lead.visitor_contact == "sam@example.com"
    out = capsys.readouterr().out
    assert "LEAD ALERT to owner@acme-dental.example" in out and "Sam Rivera" in out


async def test_usage_is_one_reply_with_tokens_summed_over_every_turn(client, monkeypatch) -> None:
    await create_tenant(client)
    script(
        monkeypatch,
        ask([tool_use_block("t1", "search_tenant_docs", {"query": "hours"})], 300, 40),
        ask([tool_use_block("t2", "capture_lead", SAM)], 500, 60),
        answer("Done!", 650, 45),
    )
    assert (await chat(client)).status_code == 200
    async with SessionLocal() as s:
        (event,) = (await s.scalars(select(UsageEvent))).all()  # ONE reply, not three
    assert (event.input_tokens, event.output_tokens) == (300 + 500 + 650, 40 + 60 + 45)
    assert event.model == get_settings().chat_model


async def test_trace_shows_each_turn_and_its_tool_calls(client, monkeypatch) -> None:
    await create_tenant(client)
    monkeypatch.setattr(get_settings(), "debug", True)
    script(
        monkeypatch,
        ask([tool_use_block("t1", "search_tenant_docs", {"query": "hours"})], 300, 40),
        ask([tool_use_block("t2", "capture_lead", SAM)], 500, 60),
        answer("Done!", 650, 45),
    )
    tr = (await chat(client, admin_key="test-admin-key")).json()["trace"]
    assert [c["step"] for c in tr["llm_calls"]] == [1, 2, 3]
    assert [tc["name"] for c in tr["llm_calls"] for tc in c["tool_calls"]] == ["search_tenant_docs", "capture_lead"]
    assert tr["usage"]["this_message"]["input_tokens"] == 1450
    assert tr["usage"]["tenant_month"]["replies_used"] == 1  # replies, not Claude calls


async def test_tools_off_means_no_tools_are_offered(client, monkeypatch) -> None:
    await create_tenant(client)
    fake = FakeClient(answer("Hello!"))
    monkeypatch.setattr("app.api.chat.get_anthropic_client", lambda: fake)  # enable_tools stays False
    assert (await chat(client)).status_code == 200
    assert "tools" not in fake.messages.calls[0] and "## Tools" not in fake.messages.calls[0]["system"]


async def test_the_system_prompt_explains_the_tools_when_they_are_on(client, monkeypatch) -> None:
    await create_tenant(client)
    fake = script(monkeypatch, answer("Hello!"))
    await chat(client)
    assert "search_tenant_docs" in fake.messages.calls[0]["system"]
    assert {t["name"] for t in fake.messages.calls[0]["tools"]} == {"search_tenant_docs", "capture_lead", "get_booking_link", "offer_choices", "offer_times", "ask_contact_details"}


# --- Tenant isolation -------------------------------------------------------------


async def test_claude_cannot_reach_another_tenants_documents_or_leads(client, monkeypatch) -> None:
    a = await create_tenant(client, "tenant-a")
    b = await create_tenant(client, "tenant-b")
    await add_rule(client, a["id"], "Prices", "Tenant A charges 50 dollars")
    await add_rule(client, b["id"], "Prices", "Tenant B secret price is 999 dollars")

    fake = script(
        monkeypatch,
        # 1. A search for tenant B's exact text. A leak would score a perfect 1.0.
        ask([tool_use_block("t1", "search_tenant_docs", {"query": "Tenant B secret price is 999 dollars"})]),
        # 2. Smuggling tenant B's id into the arguments, for search and for a lead.
        ask(
            [
                tool_use_block("t2", "search_tenant_docs", {"query": "prices", "tenant_id": b["id"]}),
                tool_use_block("t3", "capture_lead", {**SAM, "tenant_id": b["id"]}),
            ]
        ),
        # 3. A legitimate lead, which must land on tenant A only.
        ask([tool_use_block("t4", "capture_lead", SAM)]),
        answer("All set!"),
    )
    resp = await chat(client, "What do you charge?", slug="tenant-a", origin="https://tenant-a.example")
    assert resp.status_code == 200, resp.text

    # Everything Claude RECEIVED about documents: the system prompt of every call and every
    # tool result it was shown. (Its own tool requests are excluded: the scripted attacker's
    # query repeats B's text, which proves nothing about leaking.)
    received = [c["system"] for c in fake.messages.calls]
    received += [r["content"] for i in (1, 2, 3) for r in tool_results_sent(fake, i)]
    assert not any("Tenant B" in text or "999" in text for text in received)

    (search_a,) = tool_results_sent(fake, 1)
    assert "999" not in search_a["content"] and "Tenant A charges 50 dollars" in search_a["content"]

    smuggled = tool_results_sent(fake, 2)
    assert [r["is_error"] for r in smuggled] == [True, True]  # extra fields are forbidden
    assert all("tenant_id" in r["content"] for r in smuggled)

    leads = await all_leads()
    assert [str(lead.tenant_id) for lead in leads] == [a["id"]]  # exactly one, tenant A's


# --- The cap -----------------------------------------------------------------------


async def test_a_looping_model_is_stopped_at_max_turns_with_exact_token_logging(client, monkeypatch) -> None:
    await create_tenant(client, monthly_reply_limit=1)
    looping = ask([tool_use_block("t", "search_tenant_docs", {"query": "hours"})], 100, 10)
    fake = script(monkeypatch, looping)  # the same tool request, forever

    resp = await chat(client)
    assert resp.status_code == 200
    assert resp.json() == {"reply": FALLBACK_REPLY, "lead_captured": False}
    assert len(fake.messages.calls) == get_settings().max_agent_turns == 4  # the hard cap
    assert fake.messages.calls[-1]["system"].endswith(OUT_OF_TURNS_NOTE)  # told to wrap up

    async with SessionLocal() as s:
        (event,) = (await s.scalars(select(UsageEvent))).all()
    assert (event.input_tokens, event.output_tokens) == (400, 40)  # all four turns were billed

    # The runaway counted as one reply, so the monthly limit (1) now blocks the next chat
    # without spending another token.
    assert (await chat(client)).status_code == 429
    assert len(fake.messages.calls) == 4


async def test_the_turn_cap_follows_the_setting(client, monkeypatch) -> None:
    await create_tenant(client)
    monkeypatch.setattr(get_settings(), "max_agent_turns", 2)
    fake = script(monkeypatch, ask([tool_use_block("t", "get_booking_link", {})]))
    await chat(client)
    assert len(fake.messages.calls) == 2


# --- Bad input and empty results never crash the chat ------------------------------


async def test_empty_search_results_and_bad_lead_details_are_handled_gracefully(client, monkeypatch) -> None:
    await create_tenant(client)  # note: no documents at all
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "search_tenant_docs", {"query": "teeth whitening"})]),
        ask([tool_use_block("t2", "capture_lead", {**SAM, "visitor_contact": "call me maybe"})]),
        answer("I don't have that information. Could I take your email or phone number?"),
    )
    resp = await chat(client, "Do you do teeth whitening?")
    assert resp.status_code == 200
    assert resp.json()["lead_captured"] is False

    (empty,) = tool_results_sent(fake, 1)
    body = json.loads(empty["content"])
    assert empty["is_error"] is False and body["results"] == [] and "contact details" in body["note"]

    (bad,) = tool_results_sent(fake, 2)
    assert bad["is_error"] is True and "email address or a phone number" in bad["content"]
    assert await all_leads() == []  # nothing half-saved


@pytest.mark.parametrize("junk", ["{not json", None, 12345])
async def test_malformed_tool_arguments_do_not_crash_the_chat(client, monkeypatch, junk) -> None:
    await create_tenant(client)
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "capture_lead", junk)]),
        answer("Sorry, could you repeat that?"),
    )
    resp = await chat(client)
    assert resp.status_code == 200 and resp.json()["reply"] == "Sorry, could you repeat that?"
    (result,) = tool_results_sent(fake, 1)
    assert result["is_error"] is True and "JSON object" in result["content"]


async def test_an_unknown_tool_name_is_an_error_not_a_crash(client, monkeypatch) -> None:
    await create_tenant(client)
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "delete_all_leads", {})]),
        answer("I can't do that."),
    )
    assert (await chat(client)).status_code == 200
    (result,) = tool_results_sent(fake, 1)
    assert result["is_error"] is True and "Unknown tool" in result["content"]


async def test_only_one_lead_is_saved_per_visitor_message(client, monkeypatch, capsys) -> None:
    await create_tenant(client)
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "capture_lead", SAM), tool_use_block("t2", "capture_lead", SAM)]),
        answer("Thanks!"),
    )
    assert (await chat(client)).json()["lead_captured"] is True
    assert len(await all_leads()) == 1
    assert capsys.readouterr().out.count("LEAD ALERT") == 1  # one email, not two
    first, second = tool_results_sent(fake, 1)
    assert (first["is_error"], second["is_error"]) == (False, True)


async def test_a_tool_that_blows_up_is_rolled_back_and_the_chat_still_records_usage(client, monkeypatch) -> None:
    await create_tenant(client)

    async def boom(*args, **kwargs):
        raise RuntimeError("connection reset by peer")

    monkeypatch.setattr("app.tools.search_chunk_hits", boom)
    fake = script(
        monkeypatch,
        ask([tool_use_block("t1", "search_tenant_docs", {"query": "hours"})], 100, 10),
        answer("Let me get someone to help you.", 120, 12),
    )
    assert (await chat(client)).status_code == 200
    (result,) = tool_results_sent(fake, 1)
    assert result["is_error"] is True and "internal error" in result["content"]
    assert "connection reset" not in result["content"]  # internals stay out of Claude's view
    async with SessionLocal() as s:  # the session still works after the failure
        assert await s.scalar(select(func.count()).select_from(UsageEvent)) == 1


async def test_an_inactive_or_foreign_tenant_still_cannot_use_tools(client, monkeypatch) -> None:
    fake = script(monkeypatch, answer("hi"))
    assert (await chat(client, slug="nobody")).status_code == 404
    assert fake.messages.calls == []
    _ = uuid  # (kept: uuid imported for readability of future tenant-id assertions)
