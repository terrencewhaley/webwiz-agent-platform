"""Search must rank by meaning-distance and NEVER cross tenants."""

import uuid

from app.db import SessionLocal
from app.embeddings import FakeEmbedder
from app.retrieval import search_chunks
from tests.conftest import ADMIN_HEADERS, create_tenant


async def add_rule(client, tenant_id: str, title: str, content: str) -> None:
    resp = await client.post(
        f"/v1/admin/tenants/{tenant_id}/sources/rule",
        json={"title": title, "content": content},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 201, resp.text


async def query_vector(text: str) -> list[float]:
    return (await FakeEmbedder(1536).embed([text]))[0]


async def test_closest_chunk_ranks_first(client) -> None:
    tenant = await create_tenant(client)
    await add_rule(client, tenant["id"], "Hours", "Open Monday to Friday")
    await add_rule(client, tenant["id"], "Insurance", "We accept Delta Dental")

    async with SessionLocal() as session:
        results = await search_chunks(
            session, uuid.UUID(tenant["id"]), await query_vector("We accept Delta Dental")
        )
    # The fake embedder gives identical text identical numbers, so distance is 0.
    assert results[0] == "We accept Delta Dental"
    assert len(results) == 2


async def test_search_never_returns_another_tenants_chunks(client) -> None:
    a = await create_tenant(client, "tenant-a")
    b = await create_tenant(client, "tenant-b")
    await add_rule(client, a["id"], "Secret", "Tenant A private pricing")
    await add_rule(client, b["id"], "Secret", "Tenant A private pricing")  # identical text

    async with SessionLocal() as session:
        results = await search_chunks(
            session, uuid.UUID(a["id"]), await query_vector("Tenant A private pricing"), k=10
        )
    assert results == ["Tenant A private pricing"]  # exactly one: A's own, not B's copy


async def test_search_respects_k(client) -> None:
    tenant = await create_tenant(client)
    for i in range(4):
        await add_rule(client, tenant["id"], f"Rule {i}", f"Rule number {i}")
    async with SessionLocal() as session:
        results = await search_chunks(
            session, uuid.UUID(tenant["id"]), await query_vector("Rule number 1"), k=2
        )
    assert len(results) == 2 and results[0] == "Rule number 1"


async def test_hits_carry_scores_and_titles_scoped_to_the_tenant(client) -> None:
    from app.retrieval import search_chunk_hits

    a = await create_tenant(client, "tenant-a")
    b = await create_tenant(client, "tenant-b")
    await add_rule(client, a["id"], "A's hours", "Open Monday to Friday")
    await add_rule(client, b["id"], "B's secret title", "Open Monday to Friday")  # same text

    async with SessionLocal() as session:
        (hit,) = await search_chunk_hits(
            session, uuid.UUID(a["id"]), await query_vector("Open Monday to Friday")
        )
    assert hit.source_title == "A's hours"  # never B's title
    assert hit.content == "Open Monday to Friday"
    assert abs(hit.similarity - 1.0) < 1e-3  # identical text -> identical meaning
    assert hit.chunk_index == 0
