"""Fase 2: times, apelidos, jogos, odds históricas e registro das importações.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-21
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "teams",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("country", sa.String(40), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.UniqueConstraint("country", "name"),
    )
    op.create_table(
        "team_aliases",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("country", sa.String(40), nullable=False),
        sa.Column("alias", sa.String(100), nullable=False),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("source", "country", "alias"),
    )
    op.create_index("ix_team_aliases_team_id", "team_aliases", ["team_id"])

    stat = sa.SmallInteger
    op.create_table(
        "matches",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("league", sa.String(20), nullable=False),
        sa.Column("season", sa.String(9), nullable=False),
        sa.Column("kickoff_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kickoff_has_time", sa.Boolean(), nullable=False),
        sa.Column("home_team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("away_team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        *[
            sa.Column(name, stat())
            for name in (
                "home_goals",
                "away_goals",
                "home_goals_ht",
                "away_goals_ht",
                "home_shots",
                "away_shots",
                "home_shots_on_target",
                "away_shots_on_target",
                "home_corners",
                "away_corners",
                "home_fouls",
                "away_fouls",
                "home_yellow",
                "away_yellow",
                "home_red",
                "away_red",
            )
        ],
        sa.Column("home_xg", sa.Double()),
        sa.Column("away_xg", sa.Double()),
        sa.Column("referee", sa.String(80)),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("league", "season", "home_team_id", "away_team_id"),
    )
    op.create_index("ix_matches_league_kickoff", "matches", ["league", "kickoff_utc"])
    op.create_index("ix_matches_home_team_id", "matches", ["home_team_id"])
    op.create_index("ix_matches_away_team_id", "matches", ["away_team_id"])

    op.create_table(
        "odds_quotes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("bookmaker", sa.String(40), nullable=False),
        sa.Column("market", sa.String(12), nullable=False),
        sa.Column("line", sa.Double(), nullable=False),
        sa.Column("selection", sa.String(8), nullable=False),
        sa.Column("phase", sa.String(12), nullable=False),
        sa.Column("price", sa.Double(), nullable=False),
        sa.UniqueConstraint("match_id", "source", "bookmaker", "market", "line", "selection", "phase"),
    )
    op.create_index("ix_odds_quotes_match_id", "odds_quotes", ["match_id"])
    op.create_index("ix_odds_quotes_market", "odds_quotes", ["market", "bookmaker", "phase"])

    op.create_table(
        "data_imports",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("league", sa.String(20), nullable=False),
        sa.Column("season", sa.String(9), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("matches", sa.Integer(), nullable=False),
        sa.Column("quotes", sa.Integer(), nullable=False),
        sa.Column("skipped_rows", sa.Integer(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("data_imports")
    op.drop_index("ix_odds_quotes_market", table_name="odds_quotes")
    op.drop_index("ix_odds_quotes_match_id", table_name="odds_quotes")
    op.drop_table("odds_quotes")
    op.drop_index("ix_matches_away_team_id", table_name="matches")
    op.drop_index("ix_matches_home_team_id", table_name="matches")
    op.drop_index("ix_matches_league_kickoff", table_name="matches")
    op.drop_table("matches")
    op.drop_index("ix_team_aliases_team_id", table_name="team_aliases")
    op.drop_table("team_aliases")
    op.drop_table("teams")
