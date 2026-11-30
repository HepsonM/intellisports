"""Calibração v2: peso da discordância do modelo com a casa (encolhimento) ao lado do deslocamento da v1.

Revision ID: 0035
Revises: 0034
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("calibration_shifts", sa.Column("slope", sa.Double(), nullable=True))


def downgrade() -> None:
    op.drop_column("calibration_shifts", "slope")
