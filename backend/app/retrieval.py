"""Find the knowledge chunks most relevant to a visitor's question.

pgvector's `<=>` operator is cosine distance: 0 means identical meaning,
larger means less related. Ordering by it and taking the top few is the whole
"semantic search": a normal SQL query backed by the HNSW index.

Tenancy invariant: every query here filters by tenant_id, including the lookup
of source titles. Without it, a visitor on one client's site could be answered
from another client's documents.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeChunk, Source

TOP_K = 5


@dataclass
class ChunkHit:
    chunk_id: uuid.UUID
    source_id: uuid.UUID
    source_title: str
    chunk_index: int
    content: str
    similarity: float  # cosine similarity: 1.0 = identical meaning, 0 = unrelated


async def search_chunk_hits(
    session: AsyncSession, tenant_id: uuid.UUID, query_embedding: list[float], k: int = TOP_K
) -> list[ChunkHit]:
    """This tenant's `k` closest chunks with scores and source titles, best first."""
    distance = KnowledgeChunk.embedding.cosine_distance(query_embedding)
    # Step 1: the nearest chunks. No join, so Postgres can use the vector index.
    rows = (
        await session.execute(
            select(
                KnowledgeChunk.id,
                KnowledgeChunk.source_id,
                KnowledgeChunk.chunk_index,
                KnowledgeChunk.content,
                distance.label("distance"),
            )
            .where(KnowledgeChunk.tenant_id == tenant_id)
            .order_by(distance)
            .limit(k)
        )
    ).all()
    if not rows:
        return []

    # Step 2: titles for just those sources (again scoped to the tenant).
    titles = dict(
        (
            await session.execute(
                select(Source.id, Source.title).where(
                    Source.tenant_id == tenant_id,
                    Source.id.in_({row.source_id for row in rows}),
                )
            )
        ).all()
    )
    return [
        ChunkHit(
            chunk_id=row.id,
            source_id=row.source_id,
            source_title=titles.get(row.source_id, "(unknown source)"),
            chunk_index=row.chunk_index,
            content=row.content,
            similarity=1.0 - float(row.distance),
        )
        for row in rows
    ]


async def search_chunks(
    session: AsyncSession, tenant_id: uuid.UUID, query_embedding: list[float], k: int = TOP_K
) -> list[str]:
    """Just the text of the closest chunks (the original, simpler form)."""
    return [hit.content for hit in await search_chunk_hits(session, tenant_id, query_embedding, k)]
