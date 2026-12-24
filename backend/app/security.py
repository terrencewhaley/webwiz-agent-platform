"""Admin auth and input sanitization helpers."""

import re
import secrets
import unicodedata
from pathlib import PurePosixPath, PureWindowsPath

from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.config import get_settings
from app.ratelimit import admin_failure_limiter, client_ip

INSECURE_ADMIN_KEYS = {"", "change-me"}

# Declaring the header as a security scheme adds an "Authorize" button to the
# /docs page, so you paste the key once instead of on every endpoint.
_admin_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)


def is_valid_admin_key(candidate: str | None) -> bool:
    """True if `candidate` is the configured admin key.

    `secrets.compare_digest` takes the same time whether the first or last
    character differs, so attackers can't guess the key byte-by-byte by
    measuring response times (a plain `==` short-circuits).
    """
    if not candidate:
        return False
    settings = get_settings()
    # Both keys are always compared (no early exit), so timing never reveals which one matched.
    matches = [
        secrets.compare_digest(candidate.encode(), key.encode())
        for key in (settings.admin_api_key, settings.admin_api_key_previous)
        if key  # an unset previous key must never match anything
    ]
    return any(matches)


async def require_admin_key(request: Request, x_admin_key: str | None = Security(_admin_key_header)) -> None:
    """FastAPI dependency guarding /v1/admin/*.

    Guessing the key is slowed to a crawl: after too many WRONG keys from one address, that
    address is locked out for the rest of the minute. The lockout is checked first, so a
    correct key is refused too while it lasts (otherwise a guesser could just keep going).
    Correct requests are never counted.
    """
    settings = get_settings()
    ip = client_ip(request, settings.trusted_proxy_count)
    limit = settings.admin_auth_failures_per_minute
    failures, retry_after = admin_failure_limiter.count(ip)
    if failures >= limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many wrong admin keys. Try again in a minute.",
            headers={"Retry-After": str(retry_after)},
        )
    if not is_valid_admin_key(x_admin_key):
        admin_failure_limiter.check(ip, limit)  # remember this failure
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing X-Admin-Key")


_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._ -]+")


def sanitize_filename(name: str | None, default: str = "upload") -> str:
    """Reduce an uploaded filename to a safe display title.

    Strips directory components (both / and \\ styles), control/unicode
    trickery, and leading dots. Note: storage keys never use this value —
    they're built from generated IDs — so this is defense in depth.
    """
    if not name:
        return default
    name = PureWindowsPath(PurePosixPath(name).name).name  # drop any path parts
    name = unicodedata.normalize("NFKC", name)
    name = _UNSAFE_CHARS.sub("_", name)
    name = re.sub(r"_+", "_", name).strip(" ._")
    return name[:255] or default
