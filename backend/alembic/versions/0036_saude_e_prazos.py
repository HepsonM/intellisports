"""Saúde da coleta (falhas seguidas por tarefa) e andamento diário dos estudos (prazos).

Revision ID: 0036
Revises: 0035
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_runs", sa.Column("failures", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "study_progress",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("unit", sa.String(40), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("done", sa.Integer(), nullable=False),
        sa.Column("target", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("study_progress")
    op.drop_column("job_runs", "failures")
