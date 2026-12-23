"""Public widget endpoints (called from the browser on a client's own website)."""

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import Tenant
from app.origins import origin_allowed
from app.ratelimit import limit_widget_config
from app.schemas import WidgetConfig

router = APIRouter(tags=["widget"])


@router.get(
    "/v1/widget/config/{tenant_slug}",
    response_model=WidgetConfig,
    dependencies=[Depends(limit_widget_config)],
)
async def widget_config(
    tenant_slug: str,
    response: Response,
    session: AsyncSession = Depends(get_session),
    origin: str | None = Header(default=None),
) -> WidgetConfig:
    """What the widget needs to draw itself: name, greeting and brand color.

    Only the client's own listed websites may ask. Unknown and inactive clients look
    identical (404) so nobody can probe which slugs exist.
    """
    tenant = await session.scalar(
        select(Tenant).where(Tenant.slug == tenant_slug, Tenant.is_active.is_(True))
    )
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown assistant")
    if not origin_allowed(origin, tenant, get_settings().debug):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This website is not allowed to use this assistant")

    response.headers["Cache-Control"] = "private, max-age=60"  # a greeting rarely changes
    return WidgetConfig(
        business_name=tenant.business_name,
        welcome_message=tenant.welcome_message,
        theme_color=tenant.theme_color,
    )
