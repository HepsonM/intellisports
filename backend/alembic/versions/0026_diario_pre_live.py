"""Diário pré-live: candidatos de valor de cada mercado, congelados antes do apito e liquidados depois (estudo).

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "prelive_journal",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("market", sa.String(32), nullable=False),
        sa.Column("line", sa.Float(), nullable=True),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("selection_label", sa.String(80), nullable=False),
        sa.Column("odd", sa.Float(), nullable=False),
        sa.Column("book", sa.String(32), nullable=False),
        sa.Column("model", sa.Float(), nullable=False),
        sa.Column("market_prob", sa.Float(), nullable=False),
        sa.Column("edge", sa.Float(), nullable=False),
        sa.Column("kickoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("price_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("home_n", sa.Integer(), nullable=True),
        sa.Column("away_n", sa.Integer(), nullable=True),
        sa.Column("profit", sa.Float(), nullable=True),
        sa.Column("closing_odd", sa.Float(), nullable=True),
        sa.Column("clv", sa.Float(), nullable=True),
        sa.Column("void", sa.String(80), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("match_id", "market"),
    )
    op.create_index("ix_prelive_journal_match_id", "prelive_journal", ["match_id"])


def downgrade() -> None:
    op.drop_index("ix_prelive_journal_match_id", table_name="prelive_journal")
    op.drop_table("prelive_journal")
