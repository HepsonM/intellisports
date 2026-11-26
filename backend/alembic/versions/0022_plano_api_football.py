"""Plano e fim da assinatura da API-Football (aviso antes de vencer).

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("source_quotas", sa.Column("plan_name", sa.String(40), nullable=True))
    op.add_column("source_quotas", sa.Column("plan_end", sa.DateTime(timezone=True), nullable=True))
    op.add_column("source_quotas", sa.Column("plan_checked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("source_quotas", "plan_checked_at")
    op.drop_column("source_quotas", "plan_end")
    op.drop_column("source_quotas", "plan_name")
