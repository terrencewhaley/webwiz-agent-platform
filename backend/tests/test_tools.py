"""The tools Claude can use: lead capture and the booking link."""

import uuid

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Lead, Tenant
from app.tools import TOOL_DEFINITIONS, ToolError, run_tool
from tests.conftest import create_tenant

LEAD = {"visitor_name": "Sam Rivera", "visitor_contact": "sam@example.com", "inquiry_summary": "Wants a cleaning"}


async def load_tenant(tenant_id: str) -> Tenant:
    async with SessionLocal() as s:
        return await s.get(Tenant, uuid.UUID(tenant_id))


async def test_capture_lead_saves_for_this_tenant_and_alerts_the_owner(client, capsys) -> None:
    tenant = await create_tenant(client, alert_email="owner@acme.example")
    other = await create_tenant(client, "other-biz")

    async with SessionLocal() as s:
        result = await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "capture_lead", LEAD)

    assert result["notified"] is True and result["channel"] == "console"
    out = capsys.readouterr().out
    assert "owner@acme.example" in out and "Sam Rivera" in out and "sam@example.com" in out

    async with SessionLocal() as s:
        (lead,) = (await s.scalars(select(Lead))).all()
    assert str(lead.tenant_id) == tenant["id"] != other["id"]
    assert lead.visitor_contact == "sam@example.com"
    assert lead.notified_via_aws is False  # console alerts are not AWS


async def test_a_failed_alert_still_saves_the_lead(client, monkeypatch) -> None:
    tenant = await create_tenant(client)

    class BrokenNotifier:
        async def send_lead_alert(self, tenant, lead):
            raise RuntimeError("SES is down")

    monkeypatch.setattr("app.tools.get_notifier", lambda: BrokenNotifier())
    async with SessionLocal() as s:
        result = await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "capture_lead", LEAD)
    assert result["notified"] is False
    async with SessionLocal() as s:
        assert len((await s.scalars(select(Lead))).all()) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {**LEAD, "visitor_contact": "not a contact"},
        {**LEAD, "visitor_name": "  "},
        {"visitor_name": "Sam"},  # missing fields
    ],
)
async def test_bad_lead_details_are_rejected_with_a_message_for_claude(client, bad) -> None:
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        with pytest.raises(ToolError, match="Invalid lead details"):
            await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "capture_lead", bad)
    async with SessionLocal() as s:
        assert (await s.scalars(select(Lead))).all() == []


async def test_phone_numbers_count_as_contacts(client) -> None:
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        result = await run_tool(
            s, await s.get(Tenant, uuid.UUID(tenant["id"])), "capture_lead", {**LEAD, "visitor_contact": "(555) 123-4567"}
        )
    assert result["lead_id"]


async def test_booking_link(client) -> None:
    with_link = await create_tenant(client, "has-link", calendar_url="https://cal.example/acme")
    without = await create_tenant(client, "no-link")
    async with SessionLocal() as s:
        ok = await run_tool(s, await s.get(Tenant, uuid.UUID(with_link["id"])), "get_booking_link", {})
        assert ok == {"booking_url": "https://cal.example/acme"}
        with pytest.raises(ToolError, match="no booking link"):
            await run_tool(s, await s.get(Tenant, uuid.UUID(without["id"])), "get_booking_link", {})


async def test_unknown_tool_is_an_error(client) -> None:
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        with pytest.raises(ToolError, match="Unknown tool"):
            await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "delete_everything", {})


def test_tool_definitions_are_valid_for_claude() -> None:
    names = {t["name"] for t in TOOL_DEFINITIONS}
    assert names == {"capture_lead", "get_booking_link"}
    for tool in TOOL_DEFINITIONS:
        assert tool["description"] and tool["input_schema"]["type"] == "object"
