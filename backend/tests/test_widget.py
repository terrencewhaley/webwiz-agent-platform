"""Public widget endpoints: config, origin rules, and CORS (browser access)."""

import pytest

from app.config import get_settings
from tests.conftest import ADMIN_HEADERS, create_tenant
from tests.fakes import FakeClient, make_response, text_block

ORIGIN = "https://acme-dental.example"  # what create_tenant("acme-dental") allows
PREFLIGHT = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}


def cors_headers(response) -> dict[str, str]:
    return {k: v for k, v in response.headers.items() if k.startswith("access-control")}


# --- /v1/widget/config ---------------------------------------------------------------


async def test_config_returns_only_what_the_widget_needs(client) -> None:
    await create_tenant(client, welcome_message="Welcome to Acme!", theme_color="#ff6600")
    resp = await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})
    assert resp.status_code == 200
    assert resp.json() == {  # exactly this: no email, prompt, limits or origins
        "business_name": "Acme Dental",
        "welcome_message": "Welcome to Acme!",
        "theme_color": "#ff6600",
        "voice_enabled": False,
        "starter_prompts": [],
    }
    assert "max-age" in resp.headers["cache-control"]


async def test_starter_questions_are_tidied_limited_and_served_to_the_widget(client) -> None:
    await create_tenant(client, starter_prompts=["  Do you take walk-ins?  ", "", "do you take WALK-INS?", "Where do I park?"])
    body = (await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})).json()
    assert body["starter_prompts"] == ["Do you take walk-ins?", "Where do I park?"]  # trimmed, no blanks or repeats


@pytest.mark.parametrize(
    "bad",
    [["a", "b", "c", "d"], ["x" * 61], ["two\nlines"], ["tab\there"], ["<script>" + "x" * 60]],
)
async def test_bad_starter_questions_are_refused(client, bad) -> None:
    body = {"slug": "acme-dental", "business_name": "Acme", "alert_email": "a@b.co", "starter_prompts": bad}
    assert (await client.post("/v1/admin/tenants", json=body, headers=ADMIN_HEADERS)).status_code == 422


async def test_starter_questions_are_replaced_as_a_whole_and_can_be_cleared(client) -> None:
    await create_tenant(client, starter_prompts=["One?"])
    await create_tenant(client)  # an update that leaves them out clears them (the dashboard sends the whole record)
    body = (await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})).json()
    assert body["starter_prompts"] == []


async def test_new_clients_get_a_friendly_default_look(client) -> None:
    await create_tenant(client)
    body = (await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})).json()
    assert body["welcome_message"] == "Hi! How can I help you today?"
    assert body["theme_color"] == "#2563eb"


async def test_the_microphone_is_off_until_the_admin_turns_it_on(client) -> None:
    async def offered() -> bool:
        return (await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})).json()["voice_enabled"]

    assert (await create_tenant(client))["voice_enabled"] is False
    assert await offered() is False
    assert (await create_tenant(client, voice_enabled=True))["voice_enabled"] is True
    assert await offered() is True


async def test_config_refuses_other_websites_and_non_browsers(client) -> None:
    await create_tenant(client)
    assert (await client.get("/v1/widget/config/acme-dental", headers={"Origin": "https://evil.example"})).status_code == 403
    assert (await client.get("/v1/widget/config/acme-dental")).status_code == 403  # curl: no Origin
    assert (await client.get("/v1/widget/config/acme-dental", headers={"Origin": "http://localhost:5173"})).status_code == 403


async def test_unknown_and_inactive_clients_look_the_same(client) -> None:
    await create_tenant(client, is_active=False)
    assert (await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})).status_code == 404
    assert (await client.get("/v1/widget/config/nobody", headers={"Origin": ORIGIN})).status_code == 404


async def test_localhost_is_allowed_only_in_debug(client, monkeypatch) -> None:
    await create_tenant(client)
    monkeypatch.setattr(get_settings(), "debug", True)
    resp = await client.get("/v1/widget/config/acme-dental", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200


@pytest.mark.parametrize(
    "bad_color",
    ["red", "#fff", "#12345g", "2563eb", "#2563eb;background:url(//evil.example/x)", "url(javascript:alert(1))", "</style><script>"],
)
async def test_theme_color_must_be_a_plain_hex_color(client, bad_color) -> None:
    """The widget puts this value inside CSS, so anything but #rrggbb is refused."""
    body = {"slug": "acme-dental", "business_name": "Acme", "alert_email": "a@b.co", "theme_color": bad_color}
    assert (await client.post("/v1/admin/tenants", json=body, headers=ADMIN_HEADERS)).status_code == 422


async def test_welcome_message_has_a_sane_length(client) -> None:
    body = {"slug": "acme-dental", "business_name": "Acme", "alert_email": "a@b.co"}
    for message in ("", "x" * 501):
        resp = await client.post("/v1/admin/tenants", json={**body, "welcome_message": message}, headers=ADMIN_HEADERS)
        assert resp.status_code == 422


# --- CORS ----------------------------------------------------------------------------


async def test_preflight_is_approved_for_a_registered_website(client) -> None:
    await create_tenant(client)
    resp = await client.options("/v1/chat", headers={"Origin": ORIGIN, **PREFLIGHT})
    assert resp.status_code == 204
    assert resp.headers["access-control-allow-origin"] == ORIGIN  # the exact origin, never "*"
    assert "POST" in resp.headers["access-control-allow-methods"]
    assert "content-type" in resp.headers["access-control-allow-headers"]
    assert "access-control-allow-credentials" not in resp.headers  # no cookies, ever


async def test_preflight_is_refused_for_an_unregistered_website(client) -> None:
    await create_tenant(client)
    resp = await client.options("/v1/chat", headers={"Origin": "https://evil.example", **PREFLIGHT})
    assert resp.status_code == 403 and cors_headers(resp) == {}
    assert (await client.options("/v1/chat", headers=PREFLIGHT)).status_code == 403  # no Origin at all


async def test_responses_carry_cors_headers_only_for_registered_websites(client) -> None:
    await create_tenant(client)
    allowed = await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})
    assert allowed.headers["access-control-allow-origin"] == ORIGIN
    assert allowed.headers["vary"] == "Origin"

    refused = await client.get("/v1/widget/config/acme-dental", headers={"Origin": "https://evil.example"})
    assert refused.status_code == 403
    assert "access-control-allow-origin" not in refused.headers  # the evil page can't read even the error


async def test_chat_responses_are_readable_from_the_clients_website(client, monkeypatch) -> None:
    await create_tenant(client)
    monkeypatch.setattr("app.api.chat.get_anthropic_client", lambda: FakeClient(make_response([text_block("Hi!")])))
    resp = await client.post(
        "/v1/chat",
        json={"tenant_slug": "acme-dental", "messages": [{"role": "user", "content": "Hello"}]},
        headers={"Origin": ORIGIN},
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == ORIGIN


async def test_a_registered_site_can_pass_the_browser_check_but_not_another_clients_endpoint(client, monkeypatch) -> None:
    """CORS only decides what the browser may READ. Each endpoint still enforces that
    client's own list, so site B can't use client A's assistant."""
    await create_tenant(client, "client-a")
    await create_tenant(client, "client-b")
    resp = await client.get("/v1/widget/config/client-a", headers={"Origin": "https://client-b.example"})
    assert resp.status_code == 403


async def test_admin_and_dev_routes_never_get_cors_headers(client) -> None:
    await create_tenant(client)
    resp = await client.get("/v1/admin/tenants", headers={**ADMIN_HEADERS, "Origin": ORIGIN})
    assert resp.status_code == 200 and cors_headers(resp) == {}
    preflight = await client.options("/v1/admin/tenants", headers={"Origin": ORIGIN, **PREFLIGHT})
    assert cors_headers(preflight) == {}  # an outside site can't be granted admin access


async def test_changing_a_clients_websites_applies_immediately(client) -> None:
    await create_tenant(client, allowed_origins=["https://old.example"])
    assert (await client.options("/v1/chat", headers={"Origin": "https://old.example", **PREFLIGHT})).status_code == 204
    assert (await client.options("/v1/chat", headers={"Origin": "https://new.example", **PREFLIGHT})).status_code == 403

    await create_tenant(client, allowed_origins=["https://new.example"])  # same slug: update
    assert (await client.options("/v1/chat", headers={"Origin": "https://new.example", **PREFLIGHT})).status_code == 204
    assert (await client.options("/v1/chat", headers={"Origin": "https://old.example", **PREFLIGHT})).status_code == 403


async def test_switching_a_client_off_removes_its_browser_access(client) -> None:
    await create_tenant(client)
    assert (await client.options("/v1/chat", headers={"Origin": ORIGIN, **PREFLIGHT})).status_code == 204
    await create_tenant(client, is_active=False)  # e.g. unpaid invoice
    assert (await client.options("/v1/chat", headers={"Origin": ORIGIN, **PREFLIGHT})).status_code == 403


async def test_localhost_preflight_only_in_debug(client, monkeypatch) -> None:
    headers = {"Origin": "http://localhost:5173", **PREFLIGHT}
    assert (await client.options("/v1/chat", headers=headers)).status_code == 403
    monkeypatch.setattr(get_settings(), "debug", True)
    assert (await client.options("/v1/chat", headers=headers)).status_code == 204


# --- /widget.js (the script clients paste into their site) ---------------------------------


async def test_widget_script_is_served_as_javascript_that_browsers_may_not_reinterpret(client, monkeypatch, tmp_path) -> None:
    bundle = tmp_path / "widget.js"
    bundle.write_text("var WebWizWidget=1;")
    monkeypatch.setattr("app.api.widget.WIDGET_BUNDLE", bundle)

    resp = await client.get("/widget.js")
    assert resp.status_code == 200 and resp.text == "var WebWizWidget=1;"
    assert resp.headers["content-type"].startswith("text/javascript")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in resp.headers["cache-control"]


async def test_widget_script_says_what_to_do_when_it_has_not_been_built(client, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("app.api.widget.WIDGET_BUNDLE", tmp_path / "missing.js")
    resp = await client.get("/widget.js")
    assert resp.status_code == 404 and "npm run build" in resp.json()["detail"]


async def test_widget_script_is_not_listed_in_the_api_docs(client) -> None:
    assert "/widget.js" not in (await client.get("/openapi.json")).json()["paths"]
