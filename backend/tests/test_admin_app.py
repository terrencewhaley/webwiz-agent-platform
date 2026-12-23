"""The admin dashboard's static files: locked-down headers, and nothing outside the build folder."""

import pytest

from tests.conftest import ADMIN_HEADERS, create_tenant

H = ADMIN_HEADERS


@pytest.fixture
def built_dashboard(monkeypatch, tmp_path):
    """A tiny pretend build: index.html plus one hashed asset, and a secret OUTSIDE the build."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Admin</title>")
    (tmp_path / "assets" / "app-AbC123.js").write_text("console.log('hi')")
    (tmp_path / "assets" / "font-xyz.woff2").write_bytes(b"wOF2")
    (tmp_path / "secret.txt").write_text("not for the web")
    monkeypatch.setattr("app.api.admin_app.ADMIN_DIR", tmp_path)
    return tmp_path


async def test_the_page_is_served_with_a_strict_security_policy(client, built_dashboard) -> None:
    for path in ("/admin", "/admin/"):
        resp = await client.get(path)
        assert resp.status_code == 200 and "<title>Admin</title>" in resp.text
        csp = resp.headers["content-security-policy"]
        assert "default-src 'none'" in csp
        assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "unsafe-eval" not in csp
        assert "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
        assert resp.headers["x-frame-options"] == "DENY"
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["referrer-policy"] == "no-referrer"
        assert resp.headers["cache-control"] == "no-store"
        assert "noindex" in resp.headers["x-robots-tag"]


async def test_page_says_what_to_do_when_it_has_not_been_built(client, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("app.api.admin_app.ADMIN_DIR", tmp_path / "missing")
    resp = await client.get("/admin/")
    assert resp.status_code == 404 and "build:admin" in resp.json()["detail"]


async def test_assets_are_cached_for_good_and_typed_correctly(client, built_dashboard) -> None:
    js = await client.get("/admin/assets/app-AbC123.js")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    assert "immutable" in js.headers["cache-control"] and js.headers["x-content-type-options"] == "nosniff"
    font = await client.get("/admin/assets/font-xyz.woff2")
    assert font.status_code == 200 and "font" in font.headers["content-type"]


@pytest.mark.parametrize(
    "path",
    [
        "/admin/assets/../secret.txt",
        "/admin/assets/%2e%2e/secret.txt",
        "/admin/assets/..%2fsecret.txt",
        "/admin/assets/%2e%2e%2f%2e%2e%2fetc/passwd",
        "/admin/assets/does-not-exist.js",
        "/admin/assets/",
    ],
)
async def test_only_files_inside_the_build_folder_can_be_fetched(client, built_dashboard, path) -> None:
    resp = await client.get(path)
    assert resp.status_code == 404
    assert "not for the web" not in resp.text


async def test_the_page_is_public_but_the_data_is_not(client, built_dashboard) -> None:
    assert (await client.get("/admin/")).status_code == 200  # no key needed to load the app
    assert (await client.get("/v1/admin/tenants")).status_code == 401  # but every data call needs it


async def test_outside_websites_get_no_cors_access_to_the_dashboard(client, built_dashboard) -> None:
    resp = await client.get("/admin/", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in resp.headers


# --- GET /v1/admin/tenants/{id}/sources/{source_id} ------------------------------------------


async def test_source_detail_returns_the_stored_text(client) -> None:
    tenant = await create_tenant(client)
    made = await client.post(
        f"/v1/admin/tenants/{tenant['id']}/sources/rule",
        json={"title": "Hours", "content": "Open 9 to 5."},
        headers=H,
    )
    source_id = made.json()["source"]["id"]
    body = (await client.get(f"/v1/admin/tenants/{tenant['id']}/sources/{source_id}", headers=H)).json()
    assert (body["title"], body["raw_text"], body["chunk_count"], body["source_type"]) == ("Hours", "Open 9 to 5.", 1, "manual_rule")


async def test_source_detail_never_crosses_tenants(client) -> None:
    a = await create_tenant(client, "tenant-a")
    b = await create_tenant(client, "tenant-b")
    made = await client.post(
        f"/v1/admin/tenants/{a['id']}/sources/rule",
        json={"title": "Secret", "content": "Tenant A only"},
        headers=H,
    )
    source_id = made.json()["source"]["id"]
    assert (await client.get(f"/v1/admin/tenants/{b['id']}/sources/{source_id}", headers=H)).status_code == 404
    assert (await client.get(f"/v1/admin/tenants/{a['id']}/sources/{source_id}")).status_code == 401


async def test_one_client_can_be_fetched_by_id(client) -> None:
    tenant = await create_tenant(client, welcome_message="Hello!")
    body = (await client.get(f"/v1/admin/tenants/{tenant['id']}", headers=H)).json()
    assert body["slug"] == "acme-dental" and body["welcome_message"] == "Hello!"
    import uuid

    assert (await client.get(f"/v1/admin/tenants/{uuid.uuid4()}", headers=H)).status_code == 404
    assert (await client.get(f"/v1/admin/tenants/{tenant['id']}")).status_code == 401
