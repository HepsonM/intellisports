"""Diário pré-live: odd e CLV contra a foto de ~5 min antes do apito (medição descritiva, 12/12/2026).

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("prelive_journal", sa.Column("close5_odd", sa.Double(), nullable=True))
    op.add_column("prelive_journal", sa.Column("clv5", sa.Double(), nullable=True))


def downgrade() -> None:
    op.drop_column("prelive_journal", "clv5")
    op.drop_column("prelive_journal", "close5_odd")
