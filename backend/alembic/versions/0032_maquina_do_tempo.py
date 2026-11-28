"""Máquina do tempo: explorações (temporadas de 2016/17 a 2022/23) e validações (temporadas reservadas).

Cada linha aponta para um teste pré-registrado (`trials`), que já soma no N. A validação aponta para a exploração.

Revision ID: 0032
Revises: 0031
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "time_machine_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("trial_id", sa.Uuid(), sa.ForeignKey("trials.id"), nullable=False, unique=True),
        sa.Column("role", sa.String(12), nullable=False),
        sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("time_machine_runs.id"), nullable=True, unique=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("conditions", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("time_machine_runs")
