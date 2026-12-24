"""Per-client starter questions: the tap-to-ask chips on the widget's opening screen.

An empty list means "use the widget's built-in three" (hours, prices, booking).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column("starter_prompts", ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'::text[]")),
    )


def downgrade() -> None:
    op.drop_column("tenants", "starter_prompts")
