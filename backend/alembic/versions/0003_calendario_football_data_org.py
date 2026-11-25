"""Fase 2: identificador do jogo no football-data.org (calendário da temporada atual).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("matches", sa.Column("football_data_org_id", sa.Integer(), nullable=True))
    op.create_unique_constraint("uq_matches_football_data_org_id", "matches", ["football_data_org_id"])
    op.add_column("matches", sa.Column("matchday", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("matches", "matchday")
    op.drop_constraint("uq_matches_football_data_org_id", "matches", type_="unique")
    op.drop_column("matches", "football_data_org_id")
