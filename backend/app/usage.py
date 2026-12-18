"""Per-tenant AI usage: record each reply, count replies in the current month.

A tenant's plan includes `monthly_reply_limit` replies per calendar month (UTC).
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageEvent


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def replies_this_month(session: AsyncSession, tenant_id: uuid.UUID) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(UsageEvent)
        .where(UsageEvent.tenant_id == tenant_id, UsageEvent.created_at >= month_start())
    )
    return count or 0


async def record_reply(
    session: AsyncSession, tenant_id: uuid.UUID, model: str, input_tokens: int, output_tokens: int
) -> None:
    """Add one usage row. The caller commits."""
    session.add(
        UsageEvent(
            tenant_id=tenant_id,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    )
