"""Which websites may use the public widget endpoints.

Each client lists the sites allowed to embed its widget (`tenant.allowed_origins`,
for example "https://acmedental.com"). A browser always tells the server which
site a request came from in the `Origin` header, and a visitor can't forge it from
inside a normal web page. Two layers use this list:

  * the CORS layer (app/cors.py) decides whether the BROWSER may read our response.
    It accepts an origin if ANY active client lists it, because a preflight request
    doesn't say which client it's for.
  * each endpoint (chat, widget config) then checks the origin against THAT client's
    own list, which is the real gate.

Debug mode additionally accepts localhost, so a widget dev server (Vite on :5173), the
/dev console and /docs can all call the API while you build.
"""

import time
from urllib.parse import urlsplit

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Tenant

LOCAL_HOSTS = {"localhost", "127.0.0.1"}
_CACHE_SECONDS = 30
_cache: tuple[float, frozenset[str]] | None = None


def normalize_origin(origin: str | None) -> str | None:
    """Browsers send `scheme://host[:port]` in lowercase with no trailing slash."""
    if not origin:
        return None
    return origin.strip().rstrip("/").lower() or None


def is_local_origin(origin: str) -> bool:
    return urlsplit(origin).hostname in LOCAL_HOSTS


def origin_allowed(origin: str | None, tenant: Tenant, debug: bool) -> bool:
    """Is this request's site on this client's allowed list? (Missing Origin: no.)

    A missing header means a script or curl, not a browser on a client's site.
    """
    normalized = normalize_origin(origin)
    if normalized is None:
        return False
    if normalized in tenant.allowed_origins:
        return True
    return debug and is_local_origin(normalized)


async def known_origins() -> frozenset[str]:
    """Every origin listed by any active client (cached for a few seconds)."""
    global _cache
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < _CACHE_SECONDS:
        return _cache[1]
    async with SessionLocal() as session:
        rows = await session.scalars(
            select(func.unnest(Tenant.allowed_origins)).where(Tenant.is_active.is_(True))
        )
        origins = frozenset(rows.all())
    _cache = (now, origins)
    return origins


def clear_origin_cache() -> None:
    """Call after a client's origins change so the change applies immediately."""
    global _cache
    _cache = None
