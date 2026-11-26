"""Campo do mercado no alerta com 32 caracteres (corners_asian_next e corners_over_main passavam de 16).

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("alert_events", "market", type_=sa.String(32), existing_nullable=True)


def downgrade() -> None:
    op.alter_column("alert_events", "market", type_=sa.String(16), existing_nullable=True)
