"""Calibração contínua: registro de previsões e correções por mercado.

Revision ID: 0027
Revises: 0026
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "prediction_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("market", sa.String(32), nullable=False),
        sa.Column("line", sa.Float(), nullable=False, server_default="0"),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("model", sa.Float(), nullable=False),
        sa.Column("market_prob", sa.Float(), nullable=False),
        sa.Column("book", sa.String(32), nullable=False),
        sa.Column("kickoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("logged_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("won", sa.Float(), nullable=True),
        sa.Column("lost", sa.Float(), nullable=True),
        sa.Column("void", sa.String(80), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("match_id", "market", "line", "side"),
    )
    op.create_index("ix_prediction_log_match_id", "prediction_log", ["match_id"])
    op.create_table(
        "calibration_shifts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("market", sa.String(32), nullable=False),
        sa.Column("fitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("samples", sa.Integer(), nullable=False),
        sa.Column("shift", sa.Float(), nullable=False),
        sa.Column("model_mean", sa.Float(), nullable=False),
        sa.Column("real_mean", sa.Float(), nullable=False),
        sa.Column("market_mean", sa.Float(), nullable=False),
        sa.Column("brier_model", sa.Float(), nullable=False),
        sa.Column("brier_fixed", sa.Float(), nullable=False),
        sa.Column("brier_market", sa.Float(), nullable=False),
    )
    op.create_index("ix_calibration_shifts_market", "calibration_shifts", ["market"])


def downgrade() -> None:
    op.drop_index("ix_calibration_shifts_market", table_name="calibration_shifts")
    op.drop_table("calibration_shifts")
    op.drop_index("ix_prediction_log_match_id", table_name="prediction_log")
    op.drop_table("prediction_log")
