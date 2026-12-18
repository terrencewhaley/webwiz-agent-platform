"""Find the knowledge chunks most relevant to a visitor's question.

pgvector's `<=>` operator is cosine distance: 0 means identical meaning,
larger means less related. Ordering by it and taking the top few is the whole
"semantic search" — it's a normal SQL query backed by the HNSW index.

Tenancy invariant: the WHERE tenant_id filter is mandatory. Without it, a
visitor on one client's site could be answered from another client's documents.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeChunk

TOP_K = 5


async def search_chunks(
    session: AsyncSession, tenant_id: uuid.UUID, query_embedding: list[float], k: int = TOP_K
) -> list[str]:
    """Return the text of this tenant's `k` closest chunks, best match first."""
    stmt = (
        select(KnowledgeChunk.content)
        .where(KnowledgeChunk.tenant_id == tenant_id)
        .order_by(KnowledgeChunk.embedding.cosine_distance(query_embedding))
        .limit(k)
    )
    return list((await session.scalars(stmt)).all())
