"""Integration tests for the admin ingestion API against real Postgres + pgvector.

The most important ones encode the CLAUDE.md invariants:
  - re-syncing one source never touches another source's chunks
  - one tenant can never read, re-sync, or delete another tenant's sources
"""

import uuid

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import KnowledgeChunk
from tests.conftest import ADMIN_HEADERS, create_tenant

H = ADMIN_HEADERS
LONG_TEXT = " ".join(f"word{i}" for i in range(700))  # -> 3 chunks


def minimal_pdf(text: str) -> bytes:
    """Build a tiny valid one-page PDF containing `text` (no PDF library needed)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


async def chunk_count(tenant_id: str, source_id: str | None = None) -> int:
    async with SessionLocal() as s:
        q = select(func.count()).select_from(KnowledgeChunk).where(
            KnowledgeChunk.tenant_id == uuid.UUID(tenant_id)
        )
        if source_id:
            q = q.where(KnowledgeChunk.source_id == uuid.UUID(source_id))
        return await s.scalar(q)


# --- Auth ----------------------------------------------------------------------


async def test_admin_requires_key(client) -> None:
    assert (await client.get("/v1/admin/tenants")).status_code == 401
    assert (await client.get("/v1/admin/tenants", headers={"X-Admin-Key": "nope"})).status_code == 401
    assert (await client.get("/v1/admin/tenants", headers=H)).status_code == 200


# --- Tenants -------------------------------------------------------------------


async def test_tenant_upsert_is_idempotent_and_normalizes_origins(client) -> None:
    t1 = await create_tenant(client, allowed_origins=["https://Acme.example/", "https://acme.example"])
    assert t1["allowed_origins"] == ["https://acme.example"]

    t2 = await create_tenant(client, business_name="Acme Dental Group")
    assert t2["id"] == t1["id"]  # same slug -> updated, not duplicated
    assert t2["business_name"] == "Acme Dental Group"

    bad = await client.post(
        "/v1/admin/tenants",
        json={"slug": "x-y", "business_name": "X", "alert_email": "a@b.co",
              "allowed_origins": ["https://x.example/some/path"]},
        headers=H,
    )
    assert bad.status_code == 422


# --- Ingestion + wipe & replace -----------------------------------------------


async def test_rule_resync_replaces_only_that_source(client) -> None:
    tenant = await create_tenant(client)
    tid = tenant["id"]
    url = f"/v1/admin/tenants/{tid}/sources/rule"

    hours = (await client.post(url, json={"title": "Hours", "content": LONG_TEXT}, headers=H)).json()
    policy = (await client.post(url, json={"title": "Policy", "content": "No refunds."}, headers=H)).json()
    assert hours["chunk_count"] == 3 and hours["created"]
    assert await chunk_count(tid) == 4

    # Re-sync "Hours" with shorter content: only its chunks change.
    resp = await client.post(
        url,
        json={"title": "Hours", "content": "Open 9-5.", "source_id": hours["source"]["id"]},
        headers=H,
    )
    assert resp.status_code == 200 and resp.json()["created"] is False
    assert await chunk_count(tid, hours["source"]["id"]) == 1
    assert await chunk_count(tid, policy["source"]["id"]) == 1  # untouched
    assert await chunk_count(tid) == 2


async def test_upload_txt_and_pdf(client, storage_dir) -> None:
    tenant = await create_tenant(client)
    url = f"/v1/admin/tenants/{tenant['id']}/sources/upload"

    txt = await client.post(url, files={"file": ("../../FAQ.txt", b"We accept insurance.")}, headers=H)
    assert txt.status_code == 201, txt.text
    src = txt.json()["source"]
    assert src["title"] == "FAQ.txt"  # path stripped by sanitizer
    assert src["s3_key"] == f"tenants/acme-dental/{src['id']}.txt"
    assert (storage_dir / src["s3_key"]).read_bytes() == b"We accept insurance."

    pdf = await client.post(
        url, files={"file": ("pricing.pdf", minimal_pdf("Cleaning costs 99 dollars"))}, headers=H
    )
    assert pdf.status_code == 201, pdf.text
    listing = (await client.get(f"/v1/admin/tenants/{tenant['id']}/sources", headers=H)).json()
    pdf_row = next(s for s in listing if s["source_type"] == "pdf")
    assert pdf_row["chunk_count"] == 1


async def test_upload_rejections(client) -> None:
    tenant = await create_tenant(client)
    url = f"/v1/admin/tenants/{tenant['id']}/sources/upload"

    assert (await client.post(url, files={"file": ("x.exe", b"MZ")}, headers=H)).status_code == 415
    fake_pdf = await client.post(url, files={"file": ("x.pdf", b"not a pdf")}, headers=H)
    assert fake_pdf.status_code == 422
    empty = await client.post(url, files={"file": ("x.txt", b"   ")}, headers=H)
    assert empty.status_code == 422


async def test_url_source_rejects_internal_address(client) -> None:
    tenant = await create_tenant(client)
    resp = await client.post(
        f"/v1/admin/tenants/{tenant['id']}/sources/url",
        json={"url": "http://169.254.170.2/v2/credentials"},
        headers=H,
    )
    assert resp.status_code == 400


async def test_url_source_ingests_page(client, monkeypatch) -> None:
    async def fake_fetch(url: str):
        return url, "<html><body><main><p>We are open Saturdays.</p></main></body></html>"

    monkeypatch.setattr("app.api.admin.fetch_url_html", fake_fetch)
    tenant = await create_tenant(client)
    resp = await client.post(
        f"/v1/admin/tenants/{tenant['id']}/sources/url",
        json={"url": "https://acme-dental.example/hours"},
        headers=H,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["source"]["title"] == "acme-dental.example/hours"
    assert body["chunk_count"] == 1


# --- Tenant isolation -----------------------------------------------------------


async def test_cross_tenant_access_is_impossible(client, storage_dir) -> None:
    a = await create_tenant(client, "tenant-a")
    b = await create_tenant(client, "tenant-b")
    a_src = (
        await client.post(
            f"/v1/admin/tenants/{a['id']}/sources/upload",
            files={"file": ("a.txt", b"Tenant A secret pricing")},
            headers=H,
        )
    ).json()["source"]

    # B cannot list, re-sync, or delete A's source.
    assert (await client.get(f"/v1/admin/tenants/{b['id']}/sources", headers=H)).json() == []
    resync = await client.post(
        f"/v1/admin/tenants/{b['id']}/sources/rule",
        json={"title": "hijack", "content": "x", "source_id": a_src["id"]},
        headers=H,
    )
    assert resync.status_code == 404
    delete = await client.delete(f"/v1/admin/tenants/{b['id']}/sources/{a_src['id']}", headers=H)
    assert delete.status_code == 404
    assert await chunk_count(a["id"], a_src["id"]) == 1

    # A can delete its own: row, chunks (cascade), and file all go.
    ok = await client.delete(f"/v1/admin/tenants/{a['id']}/sources/{a_src['id']}", headers=H)
    assert ok.status_code == 204
    assert await chunk_count(a["id"]) == 0
    assert not (storage_dir / a_src["s3_key"]).exists()


async def test_missing_embedding_config_returns_clear_503(client, monkeypatch) -> None:
    from app.embeddings import EmbeddingConfigError

    def broken_embedder():
        raise EmbeddingConfigError("EMBEDDING_BACKEND=openai requires OPENAI_API_KEY")

    monkeypatch.setattr("app.ingestion.service.get_embedder", broken_embedder)
    tenant = await create_tenant(client)
    resp = await client.post(
        f"/v1/admin/tenants/{tenant['id']}/sources/rule",
        json={"title": "Hours", "content": "Open 9-5."},
        headers=H,
    )
    assert resp.status_code == 503
    assert "OPENAI_API_KEY" in resp.json()["detail"]
    assert await chunk_count(tenant["id"]) == 0
    listing = (await client.get(f"/v1/admin/tenants/{tenant['id']}/sources", headers=H)).json()
    assert listing == []  # the half-created source row was rolled back
