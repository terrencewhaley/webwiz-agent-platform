"""Text -> vector embeddings behind a Strategy interface.

EMBEDDING_BACKEND=openai -> text-embedding-3-small via the official async SDK
EMBEDDING_BACKEND=fake   -> deterministic hash-based unit vectors

The fake backend lets tests and offline dev exercise the whole pipeline with
no API key and zero spend. Its vectors carry no meaning, so similarity search
results are arbitrary — use `openai` when you want to judge retrieval quality.
"""

import hashlib
import math
import struct
from functools import lru_cache
from typing import Protocol

from openai import AsyncOpenAI

from app.config import get_settings
from app.retry import with_retries

# OpenAI accepts up to 2,048 inputs per embeddings request; stay well under it
# to keep each request's payload modest.
OPENAI_BATCH_SIZE = 256

# The SDK default is 10 minutes. An embedding call normally takes well under a second and
# runs on every visitor message, so a stalled call should fail fast. Transient failures are
# retried by app/retry.py, so the SDK's own retry is off.
OPENAI_TIMEOUT_S = 20.0


class EmbeddingConfigError(RuntimeError):
    """The selected embedding backend is missing required configuration."""


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIEmbedder:
    def __init__(self, api_key: str, model: str, dim: int) -> None:
        if not api_key:
            raise EmbeddingConfigError(
                "EMBEDDING_BACKEND=openai requires OPENAI_API_KEY "
                "(or set EMBEDDING_BACKEND=fake for offline local dev)"
            )
        self.client = AsyncOpenAI(api_key=api_key, timeout=OPENAI_TIMEOUT_S, max_retries=0)
        self.model = model
        self.dim = dim

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), OPENAI_BATCH_SIZE):
            batch = texts[i : i + OPENAI_BATCH_SIZE]
            resp = await with_retries(
                lambda: self.client.embeddings.create(model=self.model, input=batch, dimensions=self.dim),
                what="Embedding call",
            )
            # Responses carry an index per input; sort to be safe about order.
            vectors.extend(d.embedding for d in sorted(resp.data, key=lambda d: d.index))
        return vectors


class FakeEmbedder:
    def __init__(self, dim: int) -> None:
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        # Stretch a SHA-256 digest into `dim` floats, then L2-normalize.
        out: list[float] = []
        counter = 0
        while len(out) < self.dim:
            digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
            out.extend(b / 127.5 - 1.0 for b in struct.unpack("32B", digest))
            counter += 1
        out = out[: self.dim]
        norm = math.sqrt(sum(x * x for x in out)) or 1.0
        return [x / norm for x in out]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


@lru_cache
def get_embedder() -> Embedder:
    s = get_settings()
    if s.embedding_backend == "openai":
        return OpenAIEmbedder(s.openai_api_key, s.embedding_model, s.embedding_dim)
    return FakeEmbedder(s.embedding_dim)
