"""Alertas com o mercado ao vivo do momento do disparo (time em foco, mercado-alvo, linha, odd e chance sem margem).

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = (
    ("side", sa.String(4)),
    ("market", sa.String(16)),
    ("line", sa.Double()),
    ("odd", sa.Double()),
    ("fair", sa.Double()),
)


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column("alert_events", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(COLUMNS):
        op.drop_column("alert_events", name)
