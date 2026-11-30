"""Liveness/readiness probe for Docker healthchecks and ALB target groups."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(response: Response, session: AsyncSession = Depends(get_session)) -> dict:
    """Returns 200 when the DB is reachable and pgvector is installed, else 503.

    A 503 makes the ALB pull the task out of rotation instead of serving errors.
    """
    try:
        pgvector = await session.scalar(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        )
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "error", "database": "unreachable"}

    if pgvector is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "error", "database": "ok", "pgvector": "missing"}

    return {"status": "ok", "database": "ok", "pgvector": pgvector}
