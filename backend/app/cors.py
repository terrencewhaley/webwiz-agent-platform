"""CORS for the public widget endpoints only.

A widget on acmedental.com calling our API on another domain is a "cross-origin"
request. Browsers block the page from reading the response unless our server says,
via `Access-Control-Allow-Origin`, that that site is allowed. For JSON POSTs the
browser first sends an OPTIONS "preflight" asking permission.

Why custom instead of FastAPI's CORSMiddleware: the allowed list is per client and
lives in the database, and a preflight doesn't say which client it's about, so we
allow any origin that some active client has registered. That is only the first
gate: each endpoint still checks the origin against its own client's list.

Deliberately NOT applied to /v1/admin, /dev or /docs: those are only ever used from
our own pages (same origin), so no outside site should be able to read them.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from app.config import get_settings
from app.origins import is_local_origin, known_origins, normalize_origin

CORS_PATH_PREFIXES = ("/v1/chat", "/v1/widget/")
ALLOWED_METHODS = "GET, POST, OPTIONS"
ALLOWED_HEADERS = "content-type"  # the widget sends nothing else (no admin key, no cookies)


async def _origin_ok(raw_origin: str | None) -> bool:
    origin = normalize_origin(raw_origin)
    if origin is None:
        return False
    if get_settings().debug and is_local_origin(origin):
        return True
    return origin in await known_origins()


async def widget_cors(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    if not request.url.path.startswith(CORS_PATH_PREFIXES):
        return await call_next(request)

    raw_origin = request.headers.get("origin")
    allowed = await _origin_ok(raw_origin)

    is_preflight = request.method == "OPTIONS" and "access-control-request-method" in request.headers
    if is_preflight:
        if not allowed:
            return Response(status_code=403)
        return Response(
            status_code=204,
            headers={
                "Access-Control-Allow-Origin": raw_origin,
                "Access-Control-Allow-Methods": ALLOWED_METHODS,
                "Access-Control-Allow-Headers": ALLOWED_HEADERS,
                "Access-Control-Max-Age": "600",
                "Vary": "Origin",
            },
        )

    response = await call_next(request)
    response.headers["Vary"] = "Origin"
    if allowed:
        response.headers["Access-Control-Allow-Origin"] = raw_origin  # echo the exact origin
    return response
