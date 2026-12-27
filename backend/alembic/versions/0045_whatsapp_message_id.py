"""Aviso no WhatsApp: id da mensagem enviada, para editar a entrada com o resultado ou citá-la (27/12/2026).

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("whatsapp_sent", sa.Column("message_id", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("whatsapp_sent", "message_id")
