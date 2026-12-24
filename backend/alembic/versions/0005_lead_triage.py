"""Lead triage: what the visitor wants (intent) and how soon (urgency).

Chosen by the assistant when it saves a lead, from short fixed lists (enforced by CHECK
constraints, so nothing free-form is ever stored). Existing leads get the neutral values.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("leads", sa.Column("intent", sa.String(20), nullable=False, server_default="other"))
    op.add_column("leads", sa.Column("urgency", sa.String(20), nullable=False, server_default="normal"))
    op.create_check_constraint("ck_leads_intent", "leads", "intent IN ('quote', 'booking', 'question', 'other')")
    op.create_check_constraint("ck_leads_urgency", "leads", "urgency IN ('low', 'normal', 'urgent')")


def downgrade() -> None:
    op.drop_constraint("ck_leads_urgency", "leads", type_="check")
    op.drop_constraint("ck_leads_intent", "leads", type_="check")
    op.drop_column("leads", "urgency")
    op.drop_column("leads", "intent")
