"""Per-client widget settings: greeting message and theme color.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column(
            "welcome_message",
            sa.String(500),
            nullable=False,
            server_default="Hi! How can I help you today?",
        ),
    )
    op.add_column(
        "tenants",
        sa.Column("theme_color", sa.String(7), nullable=False, server_default="#2563eb"),
    )


def downgrade() -> None:
    op.drop_column("tenants", "theme_color")
    op.drop_column("tenants", "welcome_message")
