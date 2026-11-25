"""Odds pré-jogo dos jogos acompanhados ao vivo (API-Football Pro), só para a força dos times no modelo ao vivo.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "prematch_odds",
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source", sa.String(20), primary_key=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("books", sa.SmallInteger(), nullable=False),
        sa.Column("prices", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("prematch_odds")
