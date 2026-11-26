"""Histórico de jogos recentes dos times pela API-Football (times de copa sem jogos no banco).

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("teams", sa.Column("api_football_id", sa.Integer(), nullable=True))
    op.create_index("ix_teams_api_football_id", "teams", ["api_football_id"])
    op.add_column("teams", sa.Column("history_fetched_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "team_games",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("fixture_id", sa.Integer(), nullable=False),
        sa.Column("kickoff_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("goals_for", sa.SmallInteger(), nullable=False),
        sa.Column("goals_against", sa.SmallInteger(), nullable=False),
        sa.Column("ht_for", sa.SmallInteger(), nullable=True),
        sa.Column("ht_against", sa.SmallInteger(), nullable=True),
        sa.Column("competition", sa.String(80), nullable=False),
        sa.Column("opponent", sa.String(100), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("team_id", "fixture_id"),
    )


def downgrade() -> None:
    op.drop_table("team_games")
    op.drop_column("teams", "history_fetched_at")
    op.drop_index("ix_teams_api_football_id", "teams")
    op.drop_column("teams", "api_football_id")
