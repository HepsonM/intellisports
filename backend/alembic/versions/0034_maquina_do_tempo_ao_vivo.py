"""Máquina do tempo ao vivo: explorações pelo replay (sem teste do Avaliador) e validações em jogos novos.

Revision ID: 0034
Revises: 0033
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("time_machine_runs", "trial_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column("time_machine_runs", sa.Column("kind", sa.String(8), nullable=False, server_default="prelive"))
    op.add_column("time_machine_runs", sa.Column("result", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("time_machine_runs", "result")
    op.drop_column("time_machine_runs", "kind")
    op.alter_column("time_machine_runs", "trial_id", existing_type=sa.Uuid(), nullable=False)
