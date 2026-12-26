"""Aviso pessoal no WhatsApp (Stevo): registro do que já foi enviado (26/12/2026).

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_sent",
        sa.Column("key", sa.String(60), primary_key=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("detail", sa.String(80), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_table("whatsapp_sent")
