"""Odds ao vivo dos jogos coletados (API-Football; casa não informada, provável bet365), só para estudo.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "live_odds",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_update", sa.DateTime(timezone=True), nullable=True),
        sa.Column("minute", sa.SmallInteger(), nullable=True),
        sa.Column("home_goals", sa.SmallInteger(), nullable=True),
        sa.Column("away_goals", sa.SmallInteger(), nullable=True),
        sa.Column("blocked", sa.Boolean(), nullable=False),
        sa.Column("markets", sa.JSON(), nullable=False),
    )
    op.create_index("ix_live_odds_match_time", "live_odds", ["match_id", "captured_at"])


def downgrade() -> None:
    op.drop_index("ix_live_odds_match_time", table_name="live_odds")
    op.drop_table("live_odds")
