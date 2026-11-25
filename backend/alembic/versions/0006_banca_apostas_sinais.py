"""Fase 5: banca fictícia, apostas no papel, sinais, fotos de odds e eventos do Agente de Risco.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-23
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "odds_snapshot_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("league", sa.String(20), nullable=False),
        sa.Column("events", sa.Integer(), nullable=False),
        sa.Column("linked", sa.Integer(), nullable=False),
        sa.Column("unmatched", sa.JSON(), nullable=False),
        sa.Column("credits_used", sa.Integer(), nullable=True),
        sa.Column("credits_remaining", sa.Integer(), nullable=True),
    )
    op.create_index("ix_odds_snapshot_runs_captured_at", "odds_snapshot_runs", ["captured_at"])
    op.create_table(
        "odds_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("odds_snapshot_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("bookmaker", sa.String(40), nullable=False),
        sa.Column("market", sa.String(12), nullable=False),
        sa.Column("line", sa.Double(), nullable=False),
        sa.Column("selection", sa.String(8), nullable=False),
        sa.Column("price", sa.Double(), nullable=False),
        sa.Column("books", sa.SmallInteger(), nullable=False),
    )
    op.create_index("ix_odds_snapshots_run_id", "odds_snapshots", ["run_id"])
    op.create_index("ix_odds_snapshots_match_time", "odds_snapshots", ["match_id", "captured_at"])
    op.create_table(
        "bankrolls",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("initial", sa.Double(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("peak_balance", sa.Double(), nullable=False),
        sa.Column("limits", sa.JSON(), nullable=False),
        sa.Column("kill_switch", sa.Boolean(), nullable=False),
        sa.Column("kill_switch_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("drawdown_paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "signals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("trial_id", sa.Uuid(), sa.ForeignKey("trials.id", ondelete="CASCADE"), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("market", sa.String(12), nullable=False),
        sa.Column("line", sa.Double(), nullable=False),
        sa.Column("selection", sa.String(8), nullable=False),
        sa.Column("odd", sa.Double(), nullable=False),
        sa.Column("price_source", sa.String(40), nullable=False),
        sa.Column("odds_captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("model_probability", sa.Double(), nullable=True),
        sa.Column("market_probability", sa.Double(), nullable=True),
        sa.Column("expected_profit", sa.Double(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("veto_reasons", sa.JSON(), nullable=False),
        sa.UniqueConstraint("user_id", "trial_id", "match_id", "market"),
    )
    op.create_index("ix_signals_user_id", "signals", ["user_id"])
    op.create_table(
        "paper_bets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin", sa.String(10), nullable=False),
        sa.Column("signal_id", sa.Uuid(), sa.ForeignKey("signals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("market", sa.String(12), nullable=False),
        sa.Column("line", sa.Double(), nullable=False),
        sa.Column("selection", sa.String(8), nullable=False),
        sa.Column("odd", sa.Double(), nullable=False),
        sa.Column("price_source", sa.String(40), nullable=False),
        sa.Column("odds_captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expected_profit", sa.Double(), nullable=True),
        sa.Column("stake", sa.Double(), nullable=False),
        sa.Column("balance_before", sa.Double(), nullable=False),
        sa.Column("risk_checks", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("outcome", sa.String(12), nullable=True),
        sa.Column("profit", sa.Double(), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "match_id", "market"),
    )
    op.create_index("ix_paper_bets_user_id", "paper_bets", ["user_id"])
    op.create_table(
        "risk_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
    )
    op.create_index("ix_risk_events_user_id", "risk_events", ["user_id"])


def downgrade() -> None:
    op.drop_table("risk_events")
    op.drop_table("paper_bets")
    op.drop_table("signals")
    op.drop_table("bankrolls")
    op.drop_table("odds_snapshots")
    op.drop_table("odds_snapshot_runs")
