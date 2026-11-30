"""Async SQLAlchemy engine + session factory.

A single small connection pool per process. On a 0.25 vCPU Fargate task talking
to a db.t4g.micro (max_connections ~80), a modest pool avoids exhausting RDS
connections when the service scales out.
"""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings

engine = create_async_engine(
    get_settings().database_url,
    pool_size=5,
    max_overflow=5,
    pool_pre_ping=True,  # survive RDS restarts / idle connection drops
)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a request-scoped AsyncSession."""
    async with SessionLocal() as session:
        yield session
