"""The tools Claude can use: lead capture and the booking link."""

import json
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
        with pytest.raises(ToolError, match="Invalid arguments"):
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
        assert ok["booking_url"] == "https://cal.example/acme"
        with pytest.raises(ToolError, match="no booking link"):
            await run_tool(s, await s.get(Tenant, uuid.UUID(without["id"])), "get_booking_link", {})


async def test_unknown_tool_is_an_error(client) -> None:
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        with pytest.raises(ToolError, match="Unknown tool"):
            await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "delete_everything", {})


def test_tool_definitions_are_valid_for_claude() -> None:
    names = {t["name"] for t in TOOL_DEFINITIONS}
    assert names == {"search_tenant_docs", "capture_lead", "get_booking_link", "offer_choices", "offer_times", "ask_contact_details"}
    for tool in TOOL_DEFINITIONS:
        assert tool["description"] and tool["input_schema"]["type"] == "object"


# --- search_tenant_docs and the Pydantic-generated definitions ---------------------


async def _add_rule(client, tenant_id: str, title: str, content: str) -> None:
    from tests.conftest import ADMIN_HEADERS

    resp = await client.post(
        f"/v1/admin/tenants/{tenant_id}/sources/rule",
        json={"title": title, "content": content},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 201, resp.text


async def test_search_tool_is_scoped_to_the_tenant_it_is_given(client) -> None:
    a = await create_tenant(client, "tenant-a")
    b = await create_tenant(client, "tenant-b")
    await _add_rule(client, a["id"], "A prices", "Tenant A charges 50 dollars")
    await _add_rule(client, b["id"], "B prices", "Tenant B secret price is 999 dollars")

    async with SessionLocal() as s:
        result = await run_tool(
            s, await s.get(Tenant, uuid.UUID(a["id"])), "search_tenant_docs", {"query": "Tenant B secret price is 999 dollars"}
        )
    texts = [r["text"] for r in result["results"]]
    assert texts == ["Tenant A charges 50 dollars"]  # B's perfect match is invisible
    assert result["results"][0]["source"] == "A prices"


async def test_search_with_no_documents_returns_an_empty_list_and_a_hint(client) -> None:
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        result = await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "search_tenant_docs", {"query": "hours"})
    assert result["results"] == [] and "contact details" in result["note"]


@pytest.mark.parametrize(
    ("tool", "arguments", "message"),
    [
        ("search_tenant_docs", {"query": "   "}, "Invalid arguments"),
        ("search_tenant_docs", {}, "Invalid arguments"),
        ("search_tenant_docs", {"query": "x" * 501}, "Invalid arguments"),
        ("search_tenant_docs", {"query": "hours", "tenant_id": "someone-else"}, "tenant_id"),
        ("capture_lead", {**LEAD, "tenant_id": "someone-else"}, "tenant_id"),
        ("get_booking_link", {"anything": 1}, "Invalid arguments"),
        ("search_tenant_docs", "hours", "JSON object"),
        ("search_tenant_docs", None, "JSON object"),
    ],
)
async def test_bad_or_smuggled_arguments_are_rejected(client, tool, arguments, message) -> None:
    tenant = await create_tenant(client)
    async with SessionLocal() as s:
        with pytest.raises(ToolError, match=message):
            await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), tool, arguments)


async def test_an_unexpected_failure_becomes_a_safe_tool_error(client, monkeypatch) -> None:
    tenant = await create_tenant(client)

    async def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr("app.tools.search_chunk_hits", boom)
    async with SessionLocal() as s:
        with pytest.raises(ToolError) as caught:
            await run_tool(s, await s.get(Tenant, uuid.UUID(tenant["id"])), "search_tenant_docs", {"query": "hours"})
    assert "secret internal detail" not in str(caught.value)


def test_definitions_come_from_the_validation_models_and_forbid_extras() -> None:
    by_name = {t["name"]: t for t in TOOL_DEFINITIONS}
    assert set(by_name) == {"search_tenant_docs", "capture_lead", "get_booking_link", "offer_choices", "offer_times", "ask_contact_details"}
    for tool in TOOL_DEFINITIONS:
        schema = tool["input_schema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False
        assert "title" not in json.dumps(schema)  # pydantic's noise is stripped
    assert by_name["search_tenant_docs"]["input_schema"]["required"] == ["query"]
    assert set(by_name["capture_lead"]["input_schema"]["required"]) == {
        "visitor_name",
        "visitor_contact",
        "inquiry_summary",
    }
    for name in by_name:
        assert "tenant" not in json.dumps(by_name[name]["input_schema"]["properties"])  # never a parameter
