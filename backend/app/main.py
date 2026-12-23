"""FastAPI application entrypoint.

Run locally from `backend/`:  uv run uvicorn app.main:app --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.admin import router as admin_router
from app.api.admin_app import router as admin_app_router
from app.api.chat import router as chat_router
from app.api.dev import router as dev_router
from app.api.health import router as health_router
from app.api.widget import router as widget_router
from app.config import Settings, get_settings
from app.cors import widget_cors
from app.db import engine
from app.embeddings import get_embedder
from app.security import INSECURE_ADMIN_KEYS

settings = get_settings()
logging.basicConfig(level=settings.log_level)

LOCAL_ENVS = ("local", "test")


def check_startup_settings(s: Settings) -> None:
    """Fail fast on unsafe configuration instead of running with it."""
    is_local = s.app_env in LOCAL_ENVS
    if s.debug and not is_local:
        # Debug exposes the /dev console and per-request traces of client data.
        raise RuntimeError("DEBUG=true is only allowed when APP_ENV is local or test")
    if not is_local and s.admin_api_key in INSECURE_ADMIN_KEYS:
        raise RuntimeError("ADMIN_API_KEY must be set to a strong secret outside local dev")
    if not is_local:
        get_embedder()  # raises EmbeddingConfigError now, not on the first upload


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    check_startup_settings(settings)
    yield
    await engine.dispose()  # close pooled connections cleanly on shutdown


app = FastAPI(title="Web Wiz Agent API", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)
app.include_router(admin_router)
app.include_router(admin_app_router)  # the dashboard's static files (the page is public; its data is not)
app.include_router(chat_router)
app.include_router(widget_router)
app.include_router(dev_router)  # answers 404 unless DEBUG=true
app.middleware("http")(widget_cors)  # browser access for the widget endpoints only
