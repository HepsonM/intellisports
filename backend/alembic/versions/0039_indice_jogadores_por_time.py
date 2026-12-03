"""Índice dos números por jogador por time e data (elenco da tela Clubes).

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_player_match_stats_team_kickoff", "player_match_stats", ["team_api_id", "kickoff"])


def downgrade() -> None:
    op.drop_index("ix_player_match_stats_team_kickoff", table_name="player_match_stats")
