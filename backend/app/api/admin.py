"""Protected admin API: tenant onboarding and knowledge-source ingestion.

Every route here requires `X-Admin-Key` (applied once at the router level), and
every query touching sources/chunks filters by tenant_id.
"""

import logging
import uuid
from datetime import UTC, datetime
from pathlib import PurePath
from urllib.parse import urlsplit

import openai
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.embeddings import EmbeddingConfigError
from app.ingestion.extract import ExtractionError, extract_pdf, extract_txt, html_to_text
from app.ingestion.service import replace_source_chunks
from app.ingestion.url_fetch import FetchError, UnsafeURLError, fetch_url_html
from app.models import KnowledgeChunk, Lead, Source, Tenant, UsageEvent
from app.origins import clear_origin_cache
from app.pricing import cost_usd
from app.schemas import (
    IngestResult,
    LeadOut,
    MonthUsage,
    RuleSourceIn,
    SourceDetail,
    SourceListItem,
    SourceOut,
    TenantOut,
    TenantUpsert,
    UrlSourceIn,
    UsageSummary,
)
from app.security import require_admin_key, sanitize_filename
from app.storage import get_storage

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/v1/admin", tags=["admin"], dependencies=[Depends(require_admin_key)]
)

# extension -> (source_type, content_type)
UPLOAD_TYPES = {
    ".pdf": ("pdf", "application/pdf"),
    ".txt": ("txt", "text/plain; charset=utf-8"),
    ".md": ("txt", "text/markdown; charset=utf-8"),
}


# --- Helpers -------------------------------------------------------------------


async def _get_tenant(session: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tenant not found")
    return tenant


async def _get_source(
    session: AsyncSession, tenant_id: uuid.UUID, source_id: uuid.UUID
) -> Source:
    """Fetch a source ONLY if it belongs to this tenant (404 otherwise, never 403,
    so callers can't probe which source IDs exist for other tenants)."""
    source = await session.scalar(
        select(Source).where(Source.id == source_id, Source.tenant_id == tenant_id)
    )
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found")
    return source


async def _resolve_source(
    session: AsyncSession,
    tenant: Tenant,
    source_id: uuid.UUID | None,
    source_type: str,
    title: str,
) -> tuple[Source, bool]:
    """Return (source, created). Existing sources are re-synced in place."""
    if source_id is None:
        source = Source(id=uuid.uuid4(), tenant_id=tenant.id, source_type=source_type, title=title)
        session.add(source)
        await session.flush()  # INSERT now so chunk FKs can reference it
        return source, True

    source = await _get_source(session, tenant.id, source_id)
    if source.source_type != source_type:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Source is type {source.source_type!r}; cannot re-sync it as {source_type!r}",
        )
    source.title = title
    return source, False


async def _ingest(
    session: AsyncSession, source: Source, text: str, created: bool, response: Response
) -> IngestResult:
    try:
        count = await replace_source_chunks(session, source, text)
    except EmbeddingConfigError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except openai.OpenAIError as exc:
        log.exception("Embedding request failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Embedding failed: {exc}") from exc
    await session.commit()
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return IngestResult(source=SourceOut.model_validate(source), chunk_count=count, created=created)


# --- Tenants -------------------------------------------------------------------


@router.post("/tenants", response_model=TenantOut)
async def upsert_tenant(body: TenantUpsert, session: AsyncSession = Depends(get_session)):
    """Create a tenant, or update it if the slug already exists (idempotent)."""
    values = body.model_dump(mode="json")  # mode=json turns URL objects into str
    stmt = (
        pg_insert(Tenant)
        .values(**values)
        .on_conflict_do_update(index_elements=[Tenant.slug], set_=values)
        .returning(Tenant)
    )
    tenant = await session.scalar(stmt, execution_options={"populate_existing": True})
    await session.commit()
    clear_origin_cache()  # new or changed allowed websites take effect immediately
    return tenant


@router.get("/tenants/{tenant_id}", response_model=TenantOut)
async def get_tenant(tenant_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    return await _get_tenant(session, tenant_id)


@router.get("/tenants", response_model=list[TenantOut])
async def list_tenants(session: AsyncSession = Depends(get_session)):
    return (await session.scalars(select(Tenant).order_by(Tenant.created_at))).all()


# --- Sources -------------------------------------------------------------------


@router.get("/tenants/{tenant_id}/sources", response_model=list[SourceListItem])
async def list_sources(tenant_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    await _get_tenant(session, tenant_id)
    chunk_counts = (
        select(KnowledgeChunk.source_id, func.count().label("n"))
        .where(KnowledgeChunk.tenant_id == tenant_id)
        .group_by(KnowledgeChunk.source_id)
        .subquery()
    )
    rows = await session.execute(
        select(Source, func.coalesce(chunk_counts.c.n, 0))
        .outerjoin(chunk_counts, chunk_counts.c.source_id == Source.id)
        .where(Source.tenant_id == tenant_id)
        .order_by(Source.title)
    )
    return [
        SourceListItem(**SourceOut.model_validate(src).model_dump(), chunk_count=n)
        for src, n in rows.all()
    ]


@router.get("/tenants/{tenant_id}/sources/{source_id}", response_model=SourceDetail)
async def get_source(
    tenant_id: uuid.UUID, source_id: uuid.UUID, session: AsyncSession = Depends(get_session)
):
    """One source with its stored text, so the dashboard can open a rule for editing."""
    source = await _get_source(session, tenant_id, source_id)
    chunk_count = await session.scalar(
        select(func.count())
        .select_from(KnowledgeChunk)
        .where(KnowledgeChunk.tenant_id == tenant_id, KnowledgeChunk.source_id == source_id)
    )
    return SourceDetail(
        **SourceOut.model_validate(source).model_dump(),
        raw_text=source.raw_text or "",
        chunk_count=chunk_count or 0,
    )


@router.post("/tenants/{tenant_id}/sources/upload", response_model=IngestResult)
async def upload_source(
    tenant_id: uuid.UUID,
    response: Response,
    file: UploadFile = File(...),
    source_id: uuid.UUID | None = Form(default=None),
    session: AsyncSession = Depends(get_session),
):
    """Upload a PDF/TXT/MD file -> storage -> extract -> chunk -> embed."""
    settings = get_settings()
    tenant = await _get_tenant(session, tenant_id)

    title = sanitize_filename(file.filename)
    ext = PurePath(title).suffix.lower()
    if ext not in UPLOAD_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Unsupported file type {ext or '(none)'}; allowed: {', '.join(UPLOAD_TYPES)}",
        )
    source_type, content_type = UPLOAD_TYPES[ext]

    # Read at most limit+1 bytes so an oversized upload can't exhaust memory.
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File exceeds {settings.max_upload_mb} MB"
        )

    # Extract BEFORE touching storage or the DB: a bad file leaves no trace.
    try:
        if source_type == "pdf":
            if not data.startswith(b"%PDF-"):  # trust bytes, not the extension
                raise ExtractionError("File does not look like a PDF")
            text = await extract_pdf(data)
        else:
            text = extract_txt(data)
    except ExtractionError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    source, created = await _resolve_source(session, tenant, source_id, source_type, title)
    old_key = source.s3_key
    new_key = f"tenants/{tenant.slug}/{source.id}{ext}"

    storage = get_storage()
    await storage.save(new_key, data, content_type)
    source.s3_key = new_key
    try:
        result = await _ingest(session, source, text, created, response)
    except Exception:
        if created:  # DB rolled back; don't leave an orphaned object behind
            await storage.delete(new_key)
        raise

    if old_key and old_key != new_key:  # e.g. re-synced a .txt source as .md
        await storage.delete(old_key)
    return result


@router.post("/tenants/{tenant_id}/sources/url", response_model=IngestResult)
async def url_source(
    tenant_id: uuid.UUID,
    body: UrlSourceIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    """Fetch a public web page -> strip markup -> chunk -> embed."""
    tenant = await _get_tenant(session, tenant_id)
    url = str(body.url)
    try:
        final_url, html = await fetch_url_html(url)
        text = html_to_text(html)
    except UnsafeURLError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except (FetchError, ExtractionError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except Exception as exc:  # network errors from httpx (timeouts, TLS, DNS)
        log.warning("URL fetch failed for %s: %s", url, exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Could not fetch URL: {exc}") from exc

    parts = urlsplit(final_url)
    title = body.title or f"{parts.hostname}{parts.path}"[:255]
    source, created = await _resolve_source(session, tenant, body.source_id, "url", title)
    source.source_url = url
    return await _ingest(session, source, text, created, response)


@router.post("/tenants/{tenant_id}/sources/rule", response_model=IngestResult)
async def rule_source(
    tenant_id: uuid.UUID,
    body: RuleSourceIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    """Save plain-text business rules (hours, policies, booking rules) as a source."""
    tenant = await _get_tenant(session, tenant_id)
    text = body.content.strip()
    source, created = await _resolve_source(
        session, tenant, body.source_id, "manual_rule", body.title.strip()
    )
    return await _ingest(session, source, text, created, response)


@router.delete(
    "/tenants/{tenant_id}/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_source(
    tenant_id: uuid.UUID, source_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> None:
    """Delete a source (chunks cascade in Postgres) and its stored file.

    DB first, storage second: if the storage delete fails we're left with a
    harmless orphaned file, rather than a DB row pointing at a missing file.
    """
    source = await _get_source(session, tenant_id, source_id)
    key = source.s3_key
    await session.delete(source)
    await session.commit()
    if key:
        try:
            await get_storage().delete(key)
        except Exception:
            log.exception("Source %s deleted but storage object %s was not", source_id, key)


# --- Reports: leads and usage ---------------------------------------------------


@router.get("/tenants/{tenant_id}/leads", response_model=list[LeadOut])
async def list_leads(
    tenant_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
):
    """This client's captured leads, newest first."""
    await _get_tenant(session, tenant_id)
    rows = await session.scalars(
        select(Lead)
        .where(Lead.tenant_id == tenant_id)
        .order_by(Lead.created_at.desc())
        .limit(limit)
    )
    return rows.all()


@router.get("/tenants/{tenant_id}/usage", response_model=UsageSummary)
async def tenant_usage(
    tenant_id: uuid.UUID,
    months: int = Query(default=6, ge=1, le=24),
    session: AsyncSession = Depends(get_session),
):
    """AI replies, tokens and estimated Claude cost per month (UTC), for billing.

    Costs come from list prices in app/pricing.py. Replies from a model that isn't
    priced there are counted in `unpriced_replies` instead of silently costing $0.
    """
    tenant = await _get_tenant(session, tenant_id)
    month = func.date_trunc("month", func.timezone("UTC", UsageEvent.created_at)).label("month")
    rows = await session.execute(
        select(
            month,
            UsageEvent.model,
            func.count().label("replies"),
            func.sum(UsageEvent.input_tokens).label("input_tokens"),
            func.sum(UsageEvent.output_tokens).label("output_tokens"),
        )
        .where(UsageEvent.tenant_id == tenant_id)
        .group_by(month, UsageEvent.model)
    )

    by_month: dict[str, dict] = {}
    current = datetime.now(UTC).strftime("%Y-%m")
    by_month[current] = {"replies": 0, "in": 0, "out": 0, "cost": 0.0, "unpriced": 0}  # always shown
    for row in rows.all():
        bucket = by_month.setdefault(
            row.month.strftime("%Y-%m"), {"replies": 0, "in": 0, "out": 0, "cost": 0.0, "unpriced": 0}
        )
        bucket["replies"] += row.replies
        bucket["in"] += row.input_tokens
        bucket["out"] += row.output_tokens
        cost = cost_usd(row.model, row.input_tokens, row.output_tokens)
        if cost is None:
            bucket["unpriced"] += row.replies
        else:
            bucket["cost"] += cost

    newest_first = sorted(by_month.items(), reverse=True)[:months]
    return UsageSummary(
        tenant_id=tenant.id,
        monthly_reply_limit=tenant.monthly_reply_limit,
        months=[
            MonthUsage(
                month=key,
                replies=b["replies"],
                input_tokens=b["in"],
                output_tokens=b["out"],
                estimated_cost_usd=round(b["cost"], 6),
                unpriced_replies=b["unpriced"],
            )
            for key, b in newest_first
        ],
    )
