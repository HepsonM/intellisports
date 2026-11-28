"""Múltiplas simuladas (gols, vitória, escanteios): estudo pré-live, fora da banca e do N.

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "multiples",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("family", sa.String(16), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_kickoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("legs", sa.JSON(), nullable=False),
        sa.Column("odd", sa.Float(), nullable=False),
        sa.Column("model_prob", sa.Float(), nullable=False),
        sa.Column("market_prob", sa.Float(), nullable=False),
        sa.Column("profit", sa.Float(), nullable=True),
        sa.Column("void", sa.String(80), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_multiples_family", "multiples", ["family"])


def downgrade() -> None:
    op.drop_index("ix_multiples_family", table_name="multiples")
    op.drop_table("multiples")
