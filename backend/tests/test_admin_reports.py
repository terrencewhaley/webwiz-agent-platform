"""Admin reports: captured leads and monthly usage (the numbers you bill from)."""

import uuid
from datetime import UTC, datetime, timedelta

from app.db import SessionLocal
from app.models import Lead, UsageEvent
from app.pricing import cost_usd
from tests.conftest import ADMIN_HEADERS, create_tenant

H = ADMIN_HEADERS


async def add_lead(tenant_id: str, name: str, minutes_ago: int = 0) -> None:
    async with SessionLocal() as s:
        s.add(
            Lead(
                tenant_id=uuid.UUID(tenant_id),
                visitor_name=name,
                visitor_contact=f"{name.lower()}@example.com",
                inquiry_summary="Wants a cleaning",
                created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
            )
        )
        await s.commit()


async def add_usage(tenant_id: str, model: str, tokens_in: int, tokens_out: int, when: datetime) -> None:
    async with SessionLocal() as s:
        s.add(UsageEvent(tenant_id=uuid.UUID(tenant_id), model=model, input_tokens=tokens_in, output_tokens=tokens_out, created_at=when))
        await s.commit()


# --- Leads ------------------------------------------------------------------------------


async def test_leads_are_listed_newest_first_and_only_for_that_client(client) -> None:
    a = await create_tenant(client, "client-a")
    b = await create_tenant(client, "client-b")
    await add_lead(a["id"], "Older", minutes_ago=30)
    await add_lead(a["id"], "Newer", minutes_ago=1)
    await add_lead(b["id"], "OtherClients")

    leads = (await client.get(f"/v1/admin/tenants/{a['id']}/leads", headers=H)).json()
    assert [lead["visitor_name"] for lead in leads] == ["Newer", "Older"]
    assert set(leads[0]) == {"id", "visitor_name", "visitor_contact", "inquiry_summary", "intent", "urgency", "notified_via_aws", "created_at"}


async def test_leads_limit_and_errors(client) -> None:
    tenant = await create_tenant(client)
    for i in range(3):
        await add_lead(tenant["id"], f"Lead{i}", minutes_ago=i)
    limited = (await client.get(f"/v1/admin/tenants/{tenant['id']}/leads?limit=2", headers=H)).json()
    assert len(limited) == 2
    assert (await client.get(f"/v1/admin/tenants/{tenant['id']}/leads?limit=0", headers=H)).status_code == 422
    assert (await client.get(f"/v1/admin/tenants/{uuid.uuid4()}/leads", headers=H)).status_code == 404
    assert (await client.get(f"/v1/admin/tenants/{tenant['id']}/leads")).status_code == 401


# --- Usage ------------------------------------------------------------------------------


async def test_usage_is_grouped_by_month_with_estimated_cost(client) -> None:
    now = datetime.now(UTC)
    last_month = now.replace(day=1) - timedelta(days=1)
    tenant = await create_tenant(client, monthly_reply_limit=500)
    await add_usage(tenant["id"], "claude-opus-5-5", 1000, 100, now)
    await add_usage(tenant["id"], "claude-opus-5-5", 2000, 300, now)
    await add_usage(tenant["id"], "claude-sonnet-5-5", 1500, 200, last_month)

    body = (await client.get(f"/v1/admin/tenants/{tenant['id']}/usage", headers=H)).json()
    assert body["monthly_reply_limit"] == 500
    this_month, previous = body["months"][0], body["months"][1]

    assert this_month["month"] == now.strftime("%Y-%m")
    assert (this_month["replies"], this_month["input_tokens"], this_month["output_tokens"]) == (2, 3000, 400)
    assert this_month["estimated_cost_usd"] == round(cost_usd("claude-opus-5-5", 3000, 400), 6)
    assert this_month["unpriced_replies"] == 0

    assert previous["month"] == last_month.strftime("%Y-%m")
    assert previous["replies"] == 1
    assert previous["estimated_cost_usd"] == round(cost_usd("claude-sonnet-5-5", 1500, 200), 6)


async def test_the_current_month_is_always_listed_even_with_no_usage(client) -> None:
    tenant = await create_tenant(client)
    (month,) = (await client.get(f"/v1/admin/tenants/{tenant['id']}/usage", headers=H)).json()["months"]
    assert month["month"] == datetime.now(UTC).strftime("%Y-%m")
    assert (month["replies"], month["estimated_cost_usd"]) == (0, 0.0)


async def test_unpriced_models_are_flagged_not_counted_as_free(client) -> None:
    tenant = await create_tenant(client)
    await add_usage(tenant["id"], "claude-brand-new-9", 1000, 100, datetime.now(UTC))
    (month,) = (await client.get(f"/v1/admin/tenants/{tenant['id']}/usage", headers=H)).json()["months"]
    assert month["replies"] == 1 and month["unpriced_replies"] == 1 and month["estimated_cost_usd"] == 0.0


async def test_usage_never_mixes_clients_and_respects_the_months_limit(client) -> None:
    now = datetime.now(UTC)
    a = await create_tenant(client, "client-a")
    b = await create_tenant(client, "client-b")
    await add_usage(a["id"], "claude-opus-5-5", 100, 10, now)
    await add_usage(b["id"], "claude-opus-5-5", 999_999, 999, now)
    await add_usage(a["id"], "claude-opus-5-5", 100, 10, now - timedelta(days=70))

    only_a = (await client.get(f"/v1/admin/tenants/{a['id']}/usage", headers=H)).json()
    assert only_a["months"][0]["input_tokens"] == 100  # B's huge usage is invisible

    one_month = (await client.get(f"/v1/admin/tenants/{a['id']}/usage?months=1", headers=H)).json()
    assert len(one_month["months"]) == 1
    assert (await client.get(f"/v1/admin/tenants/{a['id']}/usage?months=0", headers=H)).status_code == 422
    assert (await client.get(f"/v1/admin/tenants/{uuid.uuid4()}/usage", headers=H)).status_code == 404
    assert (await client.get(f"/v1/admin/tenants/{a['id']}/usage")).status_code == 401
