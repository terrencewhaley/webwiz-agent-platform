"""Lead triage: the assistant records what the visitor wants (intent) and how soon (urgency)."""

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from tests.conftest import ADMIN_HEADERS, create_tenant
from tests.fakes import tool_use_block
from tests.test_agent_loop import SAM, all_leads, answer, ask, chat, script

from app.db import SessionLocal
from app.models import Tenant
from app.notify import SUBJECT, SUBJECT_URGENT, format_alert, subject_for
from app.tools import TOOL_DEFINITIONS, ToolError, run_tool


async def capture(client, **extra):
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        return await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "capture_lead", {**SAM, **extra})


async def test_the_triage_fields_are_saved(client) -> None:
    result = await capture(client, intent="quote", urgency="urgent")
    assert (result["intent"], result["urgency"]) == ("quote", "urgent")
    [lead] = await all_leads()
    assert (lead.intent, lead.urgency) == ("quote", "urgent")


async def test_leaving_them_out_gives_neutral_values(client) -> None:
    """A model that forgets still saves the lead (a lost lead is worse than an unsorted one)."""
    await capture(client)
    [lead] = await all_leads()
    assert (lead.intent, lead.urgency) == ("other", "normal")


@pytest.mark.parametrize("bad", [{"intent": "sell-me-something"}, {"urgency": "ASAP"}, {"urgency": "URGENT"}, {"intent": ""}, {"urgency": None}])
async def test_values_outside_the_fixed_lists_are_refused(client, bad) -> None:
    with pytest.raises(ToolError, match="Invalid arguments"):
        await capture(client, **bad)
    assert await all_leads() == []


async def test_the_database_refuses_anything_else_too(client) -> None:
    """Even code that skips the tool can't store a free-form value."""
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        with pytest.raises(IntegrityError):
            await s.execute(
                text("INSERT INTO leads (id, tenant_id, visitor_name, visitor_contact, intent) VALUES (gen_random_uuid(), :t, 'x', 'x@y.co', 'drop table')"),
                {"t": tenant["id"]},
            )
            await s.commit()


def test_claude_is_told_the_allowed_values() -> None:
    schema = next(t for t in TOOL_DEFINITIONS if t["name"] == "capture_lead")["input_schema"]["properties"]
    assert schema["intent"]["enum"] == ["quote", "booking", "question", "other"]
    assert schema["urgency"]["enum"] == ["low", "normal", "urgent"]
    assert "intent" not in next(t for t in TOOL_DEFINITIONS if t["name"] == "capture_lead")["input_schema"]["required"]


async def test_a_lead_flows_through_a_real_chat_and_shows_in_the_dashboard(client, monkeypatch) -> None:
    acme = await create_tenant(client)
    script(
        monkeypatch,
        ask([tool_use_block("t1", "capture_lead", {**SAM, "intent": "booking", "urgency": "urgent"})]),
        answer("Thanks Sam, someone will call you today."),
    )
    assert (await chat(client, "My tooth is broken, call me today, I'm Sam sam@example.com")).json()["lead_captured"] is True
    leads = (await client.get(f"/v1/admin/tenants/{acme['id']}/leads", headers=ADMIN_HEADERS)).json()
    assert (leads[0]["intent"], leads[0]["urgency"]) == ("booking", "urgent")


# --- the alert email ------------------------------------------------------------------------

TENANT = SimpleNamespace(business_name="Acme Dental")


def lead(**kw):
    base = dict(visitor_name="Sam", visitor_contact="sam@example.com", inquiry_summary="Cleaning", intent="quote", urgency="normal")
    return SimpleNamespace(**{**base, **kw})


def test_the_alert_shows_intent_and_urgency() -> None:
    body = format_alert(TENANT, lead(intent="booking", urgency="urgent"))
    assert "Wants: booking" in body and "Urgency: urgent" in body


def test_only_urgent_leads_get_the_urgent_subject() -> None:
    assert subject_for(lead(urgency="urgent")) == SUBJECT_URGENT
    assert subject_for(lead(urgency="normal")) == subject_for(lead(urgency="low")) == SUBJECT


def test_the_subject_comes_from_a_fixed_list_never_from_visitor_text() -> None:
    hostile = lead(visitor_name="Bcc: evil@x.co\r\n", inquiry_summary="Subject: gotcha", urgency="urgent")
    assert subject_for(hostile) in {SUBJECT, SUBJECT_URGENT}
