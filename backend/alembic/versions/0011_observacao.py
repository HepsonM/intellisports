"""Fase 9: observação no papel (protocolo congelado, relatório final) e saúde da coleta automática.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "observations",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("min_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("protocol", sa.JSON(), nullable=False),
        sa.Column("protocol_hash", sa.String(64), nullable=False),
        sa.Column("auto_track", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("final_report", sa.JSON(), nullable=True),
    )
    op.create_table(
        "job_runs",
        sa.Column("name", sa.String(30), primary_key=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_table("job_runs")
    op.drop_table("observations")
