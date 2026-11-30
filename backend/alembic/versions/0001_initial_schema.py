"""Initial multi-tenant schema: tenants, sources, knowledge_chunks, leads.

Enables the pgvector extension (available on RDS PostgreSQL 16 and the
pgvector/pgvector:pg16 image) and creates an HNSW cosine index on embeddings.

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def _tenant_fk() -> sa.Column:
    return sa.Column(
        "tenant_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "tenants",
        _uuid_pk(),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("business_name", sa.String(255), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False, server_default=""),
        sa.Column("alert_email", sa.String(255), nullable=False),
        sa.Column("alert_phone", sa.String(50)),
        sa.Column("calendar_url", sa.String(500)),
        sa.Column(
            "allowed_origins",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _created_at(),
    )
    op.create_index("ix_tenants_slug", "tenants", ["slug"], unique=True)

    op.create_table(
        "sources",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("source_type", sa.String(50), nullable=False),
        sa.Column("s3_key", sa.String(500)),
        sa.Column("source_url", sa.String(500)),
        sa.Column("raw_text", sa.Text()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_sources_tenant_id", "sources", ["tenant_id"])

    op.create_table(
        "knowledge_chunks",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(1536), nullable=False),
        _created_at(),
    )
    op.create_index("ix_knowledge_chunks_tenant_id", "knowledge_chunks", ["tenant_id"])
    op.create_index("ix_knowledge_chunks_source_id", "knowledge_chunks", ["source_id"])
    op.create_index(
        "ix_knowledge_chunks_embedding_hnsw",
        "knowledge_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "leads",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column("visitor_name", sa.String(255), nullable=False),
        sa.Column("visitor_contact", sa.String(255), nullable=False),
        sa.Column("inquiry_summary", sa.Text()),
        sa.Column(
            "notified_via_aws", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        _created_at(),
    )
    op.create_index("ix_leads_tenant_id", "leads", ["tenant_id"])


def downgrade() -> None:
    op.drop_table("leads")
    op.drop_table("knowledge_chunks")
    op.drop_table("sources")
    op.drop_table("tenants")
    # Leave the `vector` extension installed; other objects may depend on it.
