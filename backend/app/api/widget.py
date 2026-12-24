"""Public widget endpoints (called from the browser on a client's own website)."""

from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import Tenant
from app.origins import origin_allowed
from app.ratelimit import limit_widget_config
from app.schemas import WidgetConfig

router = APIRouter(tags=["widget"])

# Written by `npm run build` in frontend/ (the folder is git-ignored; Docker builds it in Milestone 5).
WIDGET_BUNDLE = Path(__file__).resolve().parent.parent / "static" / "widget" / "widget.js"


@router.get("/widget.js", include_in_schema=False)
async def widget_script() -> FileResponse:
    """The one script a client pastes into their site:
    <script src="https://YOUR-API/widget.js" data-tenant="their-slug" defer></script>
    """
    if not WIDGET_BUNDLE.is_file():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "The widget hasn't been built yet. Run `npm run build` in frontend/."
        )
    return FileResponse(
        WIDGET_BUNDLE,
        media_type="text/javascript",
        headers={
            # Short cache while the file name isn't versioned; a fingerprinted name (Milestone 5)
            # would allow a long one.
            "Cache-Control": "public, max-age=300",
            # Browsers must run this as a script and never guess it's something else.
            "X-Content-Type-Options": "nosniff",
        },
    )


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
    """What the widget needs to draw itself: name, greeting, brand color, and whether to offer a mic.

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
        voice_enabled=tenant.voice_enabled,
        starter_prompts=tenant.starter_prompts,
    )
