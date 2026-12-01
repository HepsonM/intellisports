"""Estatísticas por jogador em cada jogo (mercado de jogadores).

Revision ID: 0037
Revises: 0036
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COUNTS = ("minutes", "shots", "shots_on", "goals", "assists", "fouls_committed", "fouls_drawn", "yellow", "red",
          "tackles", "interceptions", "saves", "key_passes")  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "player_match_stats",
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("player_id", sa.Integer(), primary_key=True),
        sa.Column("kickoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("league", sa.String(20), nullable=False),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("team_api_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("position", sa.String(2), nullable=True),
        sa.Column("starter", sa.Boolean(), nullable=False),
        *[sa.Column(c, sa.SmallInteger(), nullable=True) for c in COUNTS],
        sa.Column("rating", sa.Double(), nullable=True),
    )
    op.create_index("ix_player_match_stats_player_kickoff", "player_match_stats", ["player_id", "kickoff"])


def downgrade() -> None:
    op.drop_index("ix_player_match_stats_player_kickoff", table_name="player_match_stats")
    op.drop_table("player_match_stats")
