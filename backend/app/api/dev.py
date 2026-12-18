"""The /dev console: a single HTML page for trying the bot in a browser.

Served only when DEBUG=true; otherwise this route 404s as if it didn't exist.
The page is a plain file read from disk (not a public static-files mount), and it
is sent with a strict Content-Security-Policy because it displays text that came
from client documents.
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse

from app.config import get_settings

router = APIRouter(include_in_schema=False)

DEV_PAGE = Path(__file__).resolve().parent.parent / "static" / "dev.html"

CSP = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
    "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


@router.get("/dev")
async def dev_console() -> FileResponse:
    if not get_settings().debug:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return FileResponse(
        DEV_PAGE,
        media_type="text/html",
        headers={"Cache-Control": "no-store", "Content-Security-Policy": CSP},
    )
