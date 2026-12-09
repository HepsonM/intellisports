"""Revisão das estratégias: corte automático, ajustes aprovados e revisões dos analistas.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "strategy_states",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("cut_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cut_reason", sa.Text(), nullable=True),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("adjustments", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "strategy_reviews",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("proposals", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("model", sa.String(40), nullable=True),
        sa.Column("cost_usd", sa.Double(), nullable=True),
        sa.Column("llm_error", sa.String(40), nullable=True),
    )
    op.create_index("ix_strategy_reviews_user_id", "strategy_reviews", ["user_id"])
    op.create_index("ix_strategy_reviews_key", "strategy_reviews", ["key"])


def downgrade() -> None:
    op.drop_index("ix_strategy_reviews_key", "strategy_reviews")
    op.drop_index("ix_strategy_reviews_user_id", "strategy_reviews")
    op.drop_table("strategy_reviews")
    op.drop_table("strategy_states")
