"""The /dev console exists only in debug mode."""

from app.config import get_settings


async def test_dev_console_is_a_404_when_debug_is_off(client) -> None:
    assert (await client.get("/dev")).status_code == 404


async def test_dev_console_is_served_in_debug_with_a_strict_csp(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "debug", True)
    resp = await client.get("/dev")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert "Agent X-Ray" in resp.text
    csp = resp.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert resp.headers["cache-control"] == "no-store"


async def test_dev_page_never_renders_text_as_html(client, monkeypatch) -> None:
    """Chunk and reply text comes from client documents, so the page must only use
    text nodes. A stray innerHTML would let an uploaded document run script."""
    monkeypatch.setattr(get_settings(), "debug", True)
    page = (await client.get("/dev")).text
    assert "innerHTML" not in page and "outerHTML" not in page and "insertAdjacentHTML" not in page


async def test_every_element_the_script_looks_up_exists_in_the_page(client, monkeypatch) -> None:
    """A typo'd id makes the page fail silently (the script throws, nothing happens)."""
    import re

    monkeypatch.setattr(get_settings(), "debug", True)
    page = (await client.get("/dev")).text
    used = set(re.findall(r"\$\('([^']+)'\)", page))
    defined = set(re.findall(r'\bid="([^"]+)"', page))
    assert used, "found no lookups; is the regex out of date?"
    assert used <= defined, f"script looks up ids that don't exist: {sorted(used - defined)}"


async def test_the_new_client_form_sends_what_the_api_accepts(client) -> None:
    """Mirrors the request dev.html's 'New client' form makes (no prompt typed in)."""
    from tests.conftest import ADMIN_HEADERS

    body = {"slug": "acme-dental", "business_name": "Acme Dental", "alert_email": "owner@acme.example"}
    resp = await client.post("/v1/admin/tenants", json=body, headers=ADMIN_HEADERS)
    assert resp.status_code == 200
    listed = (await client.get("/v1/admin/tenants", headers=ADMIN_HEADERS)).json()
    assert [t["slug"] for t in listed] == ["acme-dental"]


async def test_dev_page_has_the_new_client_form(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "debug", True)
    page = (await client.get("/dev")).text
    assert 'id="form-tenant"' in page and "No clients yet" in page
