"""Test harness: isolated `webwiz_test` database, fake embeddings, temp storage.

Env vars are set BEFORE importing the app because settings and the DB engine are
created at import time. Real environment variables take precedence over .env,
so these overrides win even with a local .env present.
"""

import asyncio
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from alembic import command
from alembic.config import Config

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_STORAGE_DIR = tempfile.mkdtemp(prefix="webwiz-test-storage-")


def _with_db(url: str, db: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{db}"))


_BASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+asyncpg://webwiz:webwiz_local_pw@localhost:5432/webwiz"
)
TEST_DB = "webwiz_test"
TEST_DATABASE_URL = _with_db(_BASE_URL, TEST_DB)

os.environ.update(
    APP_ENV="test",
    DATABASE_URL=TEST_DATABASE_URL,
    EMBEDDING_BACKEND="fake",
    STORAGE_BACKEND="local",
    LOCAL_STORAGE_DIR=_STORAGE_DIR,
    ADMIN_API_KEY="test-admin-key",
    # Pinned so a developer's own .env (DEBUG=true, a real model, real keys) can't
    # change test behavior or let a test call a real API.
    DEBUG="false",
    ENABLE_TOOLS="false",
    MAX_AGENT_TURNS="4",
    CHAT_RATE_LIMIT_PER_MINUTE="1000",  # tests that exercise the limit set a low value themselves
    WIDGET_CONFIG_RATE_LIMIT_PER_MINUTE="1000",
    TRUSTED_PROXY_COUNT="0",
    ADMIN_AUTH_FAILURES_PER_MINUTE="1000",  # the lockout tests set a low value themselves
    CHAT_MODEL="claude-opus-5-5",
    NOTIFY_BACKEND="console",
    ANTHROPIC_API_KEY="",
    OPENAI_API_KEY="",
)

ADMIN_HEADERS = {"X-Admin-Key": "test-admin-key"}


async def _ensure_test_db() -> None:
    admin_dsn = _with_db(_BASE_URL, "postgres").replace("postgresql+asyncpg", "postgresql")
    conn = await asyncpg.connect(admin_dsn)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{TEST_DB}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
def _migrated_test_db() -> None:
    """Create webwiz_test (if needed) and run real Alembic migrations against it.

    Synchronous on purpose: Alembic's env.py calls asyncio.run(), which can't run
    inside pytest-asyncio's already-running event loop.
    """
    asyncio.run(_ensure_test_db())
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
async def _clean_tables(_migrated_test_db):
    """Start every test from empty tables (CASCADE clears child rows too)."""
    from sqlalchemy import text

    from app.db import engine

    from app.origins import clear_origin_cache

    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE tenants, sources, knowledge_chunks, leads CASCADE"))
    clear_origin_cache()  # the allowed-origins cache would otherwise outlive the truncate
    from app.ratelimit import reset_limiters

    reset_limiters()  # counters are in memory and would leak between tests
    yield


@pytest.fixture
async def client():
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def storage_dir() -> Path:
    return Path(_STORAGE_DIR)


async def create_tenant(client, slug: str = "acme-dental", **overrides) -> dict:
    body = {
        "slug": slug,
        "business_name": slug.replace("-", " ").title(),
        "alert_email": f"owner@{slug}.example",
        "allowed_origins": [f"https://{slug}.example"],
        **overrides,
    }
    resp = await client.post("/v1/admin/tenants", json=body, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture(autouse=True)
def _no_real_backoff_waits(monkeypatch):
    """Retries (app/retry.py) back off for real in production; tests must not sleep."""

    async def instant(_seconds: float) -> None:
        return None

    monkeypatch.setattr("app.retry._sleep", instant)
