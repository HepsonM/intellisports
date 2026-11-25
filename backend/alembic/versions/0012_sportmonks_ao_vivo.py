"""Ao vivo pela Sportmonks (grátis: Premier League e Bundesliga): fonte em cada foto, evento e acompanhamento, id do
jogo na Sportmonks e estatísticas por jogador.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("matches", sa.Column("sportmonks_id", sa.Integer(), nullable=True, unique=True))
    for table in ("live_tracks", "live_snapshots", "live_events"):
        op.add_column(table, sa.Column("source", sa.String(20), nullable=False, server_default="api_football"))
    op.drop_constraint("live_events_match_id_minute_extra_side_type_detail_player_key", "live_events", type_="unique")
    op.create_unique_constraint(
        "uq_live_events_source",
        "live_events",
        ["match_id", "source", "minute", "extra", "side", "type", "detail", "player"],
    )
    op.create_table(
        "live_players",
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("player_id", sa.Integer(), primary_key=True),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("number", sa.SmallInteger(), nullable=True),
        sa.Column("starter", sa.Boolean(), nullable=False),
        sa.Column("formation_field", sa.String(10), nullable=True),
        sa.Column("stats", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("live_players")
    op.drop_constraint("uq_live_events_source", "live_events", type_="unique")
    op.create_unique_constraint(
        "live_events_match_id_minute_extra_side_type_detail_player_key",
        "live_events",
        ["match_id", "minute", "extra", "side", "type", "detail", "player"],
    )
    for table in ("live_tracks", "live_snapshots", "live_events"):
        op.drop_column(table, "source")
    op.drop_column("matches", "sportmonks_id")
