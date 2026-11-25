"""Fase 8: notificações, Modo Automático (no papel) e estado dos componentes em operação.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("bankrolls", sa.Column("auto_mode", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("bankrolls", sa.Column("auto_mode_changed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("link", sa.String(200), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])
    op.create_table(
        "notification_settings",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("muted_kinds", sa.JSON(), nullable=False),
        sa.Column("browser", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "component_status",
        sa.Column("trial_id", sa.Uuid(), sa.ForeignKey("trials.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worse_streak", sa.SmallInteger(), nullable=False),
        sa.Column("last_report", sa.JSON(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("component_status")
    op.drop_table("notification_settings")
    op.drop_table("notifications")
    op.drop_column("bankrolls", "auto_mode_changed_at")
    op.drop_column("bankrolls", "auto_mode")
