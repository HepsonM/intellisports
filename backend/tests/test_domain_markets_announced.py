"""Famílias avisadas no WhatsApp e no sininho (decisão do usuário, 31/12/2026)."""

from intellisports.domain import markets


def test_only_goal_entries_are_announced() -> None:
    assert markets.announced("goals_limit_ft")
    assert markets.announced("goals_limit_ht")
    for silent in ("corners_asian_main", "corner_race", "corners_asian_main_ht", "cards_ah", "home_corners", None):
        assert not markets.announced(silent)
    for family in ("over15", "over25", "team_scores", "goals"):
        assert markets.announced_multiple(family)
    for family in ("value", "corners", "wins"):
        assert not markets.announced_multiple(family)
