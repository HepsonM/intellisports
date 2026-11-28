"""Eventos históricos dos jogos (gols, cartões, substituições, VAR) da API-Football, separados do ao vivo.

Revision ID: 0033
Revises: 0032
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "match_events_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("minute", sa.SmallInteger(), nullable=False),
        sa.Column("extra", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("type", sa.String(12), nullable=False),
        sa.Column("detail", sa.String(60), nullable=False, server_default=""),
        sa.Column("player", sa.String(120), nullable=False, server_default=""),
    )
    op.add_column("matches", sa.Column("history_events_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("matches", "history_events_at")
    op.drop_table("match_events_history")
