"""Check that your embeddings setup works (real OpenAI call costs a fraction of a cent).

Run from backend/:   uv run python -m scripts.try_embeddings
"""

import asyncio

from app.config import get_settings
from app.embeddings import get_embedder


async def main() -> None:
    settings = get_settings()
    vectors = await get_embedder().embed(["Are you open on Saturday?", "We are closed on weekends."])
    print(f"Backend: {settings.embedding_backend}")
    print(f"Got {len(vectors)} vectors, {len(vectors[0])} numbers each")
    print(f"First five numbers: {[round(x, 4) for x in vectors[0][:5]]}")
    similarity = sum(a * b for a, b in zip(vectors[0], vectors[1], strict=True))
    print(f"Similarity between the two sentences: {similarity:.3f}")
    if settings.embedding_backend == "fake":
        print("(fake backend: this number is meaningless)")
    else:
        print("(real backend: related sentences score noticeably above 0; unrelated ones near 0)")


if __name__ == "__main__":
    asyncio.run(main())
