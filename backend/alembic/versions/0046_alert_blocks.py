"""Registro dos alertas: chance do modelo ao vivo v2 em cada disparo e regras bloqueadas pelo preço (30/12/2026).

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("alert_events", sa.Column("model_p", sa.Double(), nullable=True))
    op.create_table(
        "alert_blocks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("rule_id", sa.Integer(), sa.ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(16), nullable=False),
        sa.Column("first_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_minute", sa.SmallInteger(), nullable=False),
        sa.Column("last_minute", sa.SmallInteger(), nullable=False),
        sa.Column("home_goals", sa.SmallInteger(), nullable=False),
        sa.Column("away_goals", sa.SmallInteger(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("side", sa.String(4), nullable=True),
        sa.Column("market", sa.String(32), nullable=True),
        sa.Column("line", sa.Double(), nullable=True),
        sa.Column("odd", sa.Double(), nullable=True),
        sa.Column("fair", sa.Double(), nullable=True),
        sa.Column("model_p", sa.Double(), nullable=True),
        sa.UniqueConstraint("rule_id", "match_id", "reason", name="uq_alert_blocks_rule_match_reason"),
    )


def downgrade() -> None:
    op.drop_table("alert_blocks")
    op.drop_column("alert_events", "model_p")
