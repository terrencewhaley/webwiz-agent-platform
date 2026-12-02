"""Source-scoped wipe & replace of knowledge chunks.

The ordering here is deliberate:
  1. chunk + embed FIRST (slow, network, may fail) — nothing touched yet
  2. then, inside the caller's transaction: DELETE this source's chunks,
     INSERT the new ones
  3. caller commits once

If embedding fails, the old chunks are untouched. Because delete + insert
commit together, concurrent chat requests see either the full old set or the
full new set, never a half-written source.

Every statement filters on BOTH tenant_id and source_id (tenancy invariant
#1, source-scoped invariant #2).
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.embeddings import get_embedder
from app.ingestion.chunking import chunk_text
from app.models import KnowledgeChunk, Source


async def replace_source_chunks(session: AsyncSession, source: Source, text: str) -> int:
    """Replace all chunks of `source` with fresh ones built from `text`.

    Does not commit; the caller owns the transaction. Returns the chunk count.
    """
    chunks = chunk_text(text)
    vectors = await get_embedder().embed(chunks) if chunks else []

    await session.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.tenant_id == source.tenant_id,
            KnowledgeChunk.source_id == source.id,
        )
    )
    if chunks:
        await session.execute(
            insert(KnowledgeChunk),
            [
                {
                    "id": uuid.uuid4(),
                    "tenant_id": source.tenant_id,
                    "source_id": source.id,
                    "chunk_index": i,
                    "content": content,
                    "embedding": vector,
                }
                for i, (content, vector) in enumerate(zip(chunks, vectors, strict=True))
            ],
        )

    source.raw_text = text
    source.last_synced_at = datetime.now(UTC)
    return len(chunks)
