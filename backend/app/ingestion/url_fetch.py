"""Fetch a client web page safely (SSRF protection).

Why this matters: in production this code runs inside AWS. Link-local addresses
like 169.254.170.2 (ECS task credentials endpoint) and 169.254.169.254 (instance
metadata) hand out the task's IAM credentials to anyone who can make the server
request them. A naive `httpx.get(user_url)` would let a leaked admin key turn
URL ingestion into "store my AWS credentials as knowledge chunks".

Defenses:
  - only http/https, default ports implied by scheme or explicit public port
  - every hostname is DNS-resolved and ALL resulting IPs must be public
  - redirects are followed manually so each hop is re-validated
  - timeout + response size cap

Residual risk: DNS rebinding (host resolves public at check time, private at
connect time). Acceptable here because the endpoint is admin-only; the full fix
is pinning the connection to the validated IP.
"""

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

from app.config import get_settings

MAX_REDIRECTS = 5
USER_AGENT = "WebWizAgentBot/1.0 (+https://thewebwiz.us)"


class UnsafeURLError(ValueError):
    pass


class FetchError(ValueError):
    pass


def _is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return addr.is_global and not addr.is_multicast


async def validate_public_url(url: str) -> None:
    """Raise UnsafeURLError unless `url` is http(s) and resolves only to public IPs."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURLError("Only http and https URLs are allowed")
    if not parts.hostname:
        raise UnsafeURLError("URL has no hostname")
    if parts.username or parts.password:
        raise UnsafeURLError("URLs with embedded credentials are not allowed")

    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            parts.hostname, port, type=socket.SOCK_STREAM
        )
    except socket.gaierror as exc:
        raise UnsafeURLError(f"Could not resolve host {parts.hostname!r}") from exc

    ips = {info[4][0] for info in infos}
    if not ips or not all(_is_public_ip(ip) for ip in ips):
        raise UnsafeURLError(f"Host {parts.hostname!r} resolves to a non-public address")


async def fetch_url_html(url: str) -> tuple[str, str]:
    """Fetch an HTML page. Returns (final_url, html)."""
    settings = get_settings()
    max_bytes = settings.url_fetch_max_bytes

    async with httpx.AsyncClient(
        follow_redirects=False,
        timeout=settings.url_fetch_timeout_s,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await validate_public_url(url)
            async with client.stream("GET", url) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers["location"])
                    continue
                if resp.status_code >= 400:
                    raise FetchError(f"Page returned HTTP {resp.status_code}")
                content_type = resp.headers.get("content-type", "")
                if "html" not in content_type and "text/plain" not in content_type:
                    raise FetchError(f"Unsupported content type: {content_type or 'unknown'}")

                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise FetchError(f"Page exceeds {settings.url_fetch_max_mb} MB limit")
                return url, body.decode(resp.encoding or "utf-8", errors="replace")

    raise FetchError(f"Too many redirects (>{MAX_REDIRECTS})")
