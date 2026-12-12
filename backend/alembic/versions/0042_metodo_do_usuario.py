"""Diário pré-live: coluna do método (o do sistema ou o do usuário, histórico jogo a jogo).

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("prelive_journal", sa.Column("method", sa.String(16), nullable=False, server_default="system"))
    op.drop_constraint("prelive_journal_match_id_market_key", "prelive_journal", type_="unique")
    op.create_unique_constraint(
        "prelive_journal_match_id_market_method_key", "prelive_journal", ["match_id", "market", "method"]
    )


def downgrade() -> None:
    op.drop_constraint("prelive_journal_match_id_market_method_key", "prelive_journal", type_="unique")
    op.create_unique_constraint("prelive_journal_match_id_market_key", "prelive_journal", ["match_id", "market"])
    op.drop_column("prelive_journal", "method")
