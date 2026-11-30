"""FastAPI application entrypoint.

Run locally from `backend/`:  uv run uvicorn app.main:app --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.config import get_settings
from app.db import engine

settings = get_settings()
logging.basicConfig(level=settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()  # close pooled connections cleanly on shutdown


app = FastAPI(title="Web Wiz Agent API", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)
