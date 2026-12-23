"""Serves the admin dashboard (a static React app) at /admin.

The page itself is public, but it is useless without the admin key: every call it makes goes
to /v1/admin/*, which still requires X-Admin-Key. Because the key lives in the browser tab
while the dashboard is open, the page is locked down hard so injected script has nowhere to run:

  * Content-Security-Policy allows scripts, styles, fonts and requests ONLY from this same
    origin (no inline scripts, no outside hosts, no framing).
  * nosniff, no referrer, no caching of the page, no search-engine indexing.

Built by `npm run build:admin` in frontend/ into app/static/admin (git-ignored).
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse

router = APIRouter(include_in_schema=False)

ADMIN_DIR = Path(__file__).resolve().parent.parent / "static" / "admin"

ADMIN_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

PAGE_HEADERS = {
    "Content-Security-Policy": ADMIN_CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

NOT_BUILT = "The admin dashboard hasn't been built yet. Run `npm run build:admin` in frontend/."


@router.get("/admin")
@router.get("/admin/")
async def admin_index() -> FileResponse:
    index = ADMIN_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_BUILT)
    return FileResponse(index, media_type="text/html", headers=PAGE_HEADERS)


@router.get("/admin/assets/{asset_path:path}")
async def admin_asset(asset_path: str) -> FileResponse:
    """Hashed build files (script, CSS, fonts). Only files inside the assets folder, ever."""
    assets = (ADMIN_DIR / "assets").resolve()
    candidate = (assets / asset_path).resolve()
    if not candidate.is_relative_to(assets) or not candidate.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return FileResponse(
        candidate,
        headers={
            # File names contain a content hash, so they can be cached "forever".
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )
