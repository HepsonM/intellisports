"""Projeções por mercado (cartões, escanteios...): `line_projections` substitui `card_projections`.

As projeções são recalculadas a cada 6 horas pela tarefa `line_projections`, então a tabela antiga pode sair sem
perda.

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "line_projections",
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("market", sa.String(16), primary_key=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lam", sa.Float(), nullable=False),
        sa.Column("alpha", sa.Float(), nullable=False),
        sa.Column("league_mean", sa.Float(), nullable=False),
        sa.Column("referee", sa.String(80), nullable=True),
        sa.Column("referee_games", sa.Integer(), nullable=False),
        sa.Column("h2h_games", sa.Integer(), nullable=False),
        sa.Column("factors", sa.JSON(), nullable=False),
    )
    op.drop_table("card_projections")


def downgrade() -> None:
    op.create_table(
        "card_projections",
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lam", sa.Float(), nullable=False),
        sa.Column("alpha", sa.Float(), nullable=False),
        sa.Column("league_mean", sa.Float(), nullable=False),
        sa.Column("referee", sa.String(80), nullable=True),
        sa.Column("referee_games", sa.Integer(), nullable=False),
        sa.Column("h2h_games", sa.Integer(), nullable=False),
        sa.Column("factors", sa.JSON(), nullable=False),
    )
    op.drop_table("line_projections")
