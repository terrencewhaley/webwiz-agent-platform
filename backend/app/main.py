"""FastAPI application entrypoint.

Run locally from `backend/`:  uv run uvicorn app.main:app --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.admin import router as admin_router
from app.api.health import router as health_router
from app.config import get_settings
from app.db import engine
from app.embeddings import get_embedder
from app.security import INSECURE_ADMIN_KEYS

settings = get_settings()
logging.basicConfig(level=settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Fail fast rather than run a deployed API behind a guessable admin key.
    if settings.app_env not in ("local", "test") and settings.admin_api_key in INSECURE_ADMIN_KEYS:
        raise RuntimeError("ADMIN_API_KEY must be set to a strong secret outside local dev")
    if settings.app_env not in ("local", "test"):
        get_embedder()  # raises EmbeddingConfigError now, not on the first upload
    yield
    await engine.dispose()  # close pooled connections cleanly on shutdown


app = FastAPI(title="Web Wiz Agent API", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)
app.include_router(admin_router)
