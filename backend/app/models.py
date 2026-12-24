"""ORM models for the multi-tenant schema (PRD §3).

Tenancy invariant: `sources`, `knowledge_chunks`, and `leads` all carry a
denormalized `tenant_id` so every query can (and MUST) filter by tenant
directly — including the pgvector similarity search, which never joins
through `sources` to find its tenant.
"""

import uuid
from datetime import datetime
from typing import Literal, get_args

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIM = 1536  # text-embedding-3-small


class Base(DeclarativeBase):
    pass


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Tenant(Base):
    """A client business and its customization layer (prompt, alerts, CORS)."""

    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = _uuid_pk()
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    business_name: Mapped[str] = mapped_column(String(255), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    alert_email: Mapped[str] = mapped_column(String(255), nullable=False)
    alert_phone: Mapped[str | None] = mapped_column(String(50))
    calendar_url: Mapped[str | None] = mapped_column(String(500))
    allowed_origins: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    # Up to 3 tap-to-ask questions on the widget's opening screen. Empty = the built-in three.
    starter_prompts: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    # What the embeddable widget shows. theme_color is validated as #rrggbb on the way in
    # (see schemas.py), which is what makes it safe to place inside the widget's CSS.
    welcome_message: Mapped[str] = mapped_column(
        String(500), nullable=False, server_default="Hi! How can I help you today?"
    )
    theme_color: Mapped[str] = mapped_column(String(7), nullable=False, server_default="#2563eb")
    # Shows a microphone button. Off by default: some browsers send audio to an online service.
    voice_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # AI replies included in this client's plan per calendar month.
    monthly_reply_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1000")
    )
    created_at: Mapped[datetime] = _created_at()


class Source(Base):
    """One knowledge document. Re-syncing it replaces only its own chunks."""

    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)  # pdf | url | manual_rule
    s3_key: Mapped[str | None] = mapped_column(String(500))
    source_url: Mapped[str | None] = mapped_column(String(500))
    raw_text: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeChunk(Base):
    """A chunk of source text plus its embedding for cosine retrieval."""

    __tablename__ = "knowledge_chunks"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM), nullable=False)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # HNSW gives good recall with no training step (unlike IVFFlat) and
        # stays small at our scale. vector_cosine_ops matches the `<=>` operator.
        Index(
            "ix_knowledge_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


# What a visitor wants and how soon. Fixed lists: the assistant picks one, the database
# refuses anything else, and the dashboard and alert email can rely on them.
LeadIntent = Literal["quote", "booking", "question", "other"]
LeadUrgency = Literal["low", "normal", "urgent"]
LEAD_INTENTS = get_args(LeadIntent)
LEAD_URGENCIES = get_args(LeadUrgency)


class Lead(Base):
    """A lead captured by the agent's `capture_lead` tool."""

    __tablename__ = "leads"
    __table_args__ = (
        CheckConstraint("intent IN ('quote', 'booking', 'question', 'other')", name="ck_leads_intent"),
        CheckConstraint("urgency IN ('low', 'normal', 'urgent')", name="ck_leads_urgency"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    visitor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    visitor_contact: Mapped[str] = mapped_column(String(255), nullable=False)
    inquiry_summary: Mapped[str | None] = mapped_column(Text)
    intent: Mapped[str] = mapped_column(String(20), nullable=False, server_default="other")
    urgency: Mapped[str] = mapped_column(String(20), nullable=False, server_default="normal")
    notified_via_aws: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = _created_at()


class UsageEvent(Base):
    """One AI reply: which model and how many tokens it used.

    Counted per tenant per month to enforce plan limits, and kept as the factual
    basis for billing and for judging which model size is worth its cost.
    """

    __tablename__ = "usage_events"

    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index("ix_usage_events_tenant_created", "tenant_id", "created_at"),)
