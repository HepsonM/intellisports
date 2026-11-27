"""Linhas de cartões: escada com valor só acima da folga e na faixa de odds, linha de valor, projeção sem futuro,
médias dos times e do árbitro (nomes unificados)."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import CardProjection, Match, PrematchOdds, Team
from intellisports.services import card_lines

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


def test_ladder_marks_value_only_with_edge_and_odds_range():
    book = {"4.5": {"over": 2.07, "under": 1.78}, "2.5": {"over": 1.10, "under": 7.0}}
    rows = {r["line"]: r for r in card_lines.ladder(6.0, 0.06, book)}
    assert rows[4.5]["fair"] == pytest.approx((1 / 2.07) / (1 / 2.07 + 1 / 1.78), abs=1e-4)
    assert rows[4.5]["edge"] > 0.05 and rows[4.5]["value"]  # modelo 6 cartões contra casa ~46%
    assert rows[2.5]["edge"] is not None and not rows[2.5]["value"]  # odd 1,10: fora da faixa, nunca valor
    assert rows[6.5]["fair"] is None and not rows[6.5]["value"]  # sem preço, sem valor
    assert card_lines.value_line(list(rows.values()))["line"] in (2.5, 4.5)
    assert card_lines.value_line(card_lines.ladder(4.0, 0.06, None)) is None


def _games(db, home, away, n=130):
    rivals = [Team(country="England", name=f"R{i}") for i in range(n)]
    db.add_all(rivals)
    db.flush()
    for i, rival in enumerate(rivals):
        db.add(
            Match(
                league="EPL",
                season="2025/26" if i < 100 else "2026/27",
                kickoff_utc=NOW - timedelta(days=n - i),
                home_team_id=(home if i % 2 else rival).id,
                away_team_id=(rival if i % 2 else away).id,
                status="finished",
                source="football_data_co_uk",
                home_goals=1,
                away_goals=0,
                home_yellow=2,
                away_yellow=2 + i % 2,
                home_red=0,
                away_red=0,
                home_fouls=10,
                away_fouls=12,
                referee="Bruno Arleu de Araujo" if i % 3 == 0 else "Outro Juiz",
            )  # fmt: skip
        )


def test_project_view_team_and_referee_stats(session_factory):
    with session_factory() as db:
        home, away = Team(country="England", name="A"), Team(country="England", name="B")
        db.add_all([home, away])
        db.flush()
        _games(db, home, away)
        upcoming = Match(
            league="EPL", season="2026/27", kickoff_utc=NOW + timedelta(hours=8), home_team_id=home.id,
            away_team_id=away.id, status="scheduled", source="football_data_org", referee="Bruno Arleu",
        )  # fmt: skip
        db.add(upcoming)
        db.flush()
        db.add(
            PrematchOdds(
                match_id=upcoming.id,
                source="api_football",
                captured_at=NOW,
                books=3,
                prices={"cards_lines": {"bet365": {"4.5": {"over": 1.83, "under": 1.83}}}},
            )  # fmt: skip
        )
        db.commit()
        assert card_lines.project(db, NOW) == "1 jogos projetados"
        proj = db.get(CardProjection, upcoming.id)
        assert proj is not None and proj.referee == "Bruno Arleu" and 3.0 < proj.lam < 6.0

        view = card_lines.view(db, upcoming.id)
        assert view is not None and view["book"] == "bet365" and view["value_line"]["line"] == 4.5
        ref = view["referee_stats"]
        assert ref["games"] == len([i for i in range(130) if i % 3 == 0])  # "Bruno Arleu" = "Bruno Arleu de Araujo"
        assert ref["avg"] == pytest.approx(4.5, abs=0.1) and len(ref["last"]) == 10
        stats = view["team_stats"]["home"]
        assert stats["last20"]["games"] == 20 and stats["season"]["games"] == 15
        assert stats["last20"]["fouls"] == 10.0 and stats["last20"]["fouls_drawn"] == 12.0
        labels = [f["label"] for f in view["factors"]]
        assert any(label.startswith("Árbitro Bruno Arleu") for label in labels)
        assert [u["match_id"] for u in card_lines.upcoming(db, NOW)] == [upcoming.id]


def test_api_lines_requires_login_and_404(client, auth_headers):
    assert client.get("/api/lines/cards").status_code == 401
    assert client.get("/api/lines/cards", headers=auth_headers).json() == []
    missing = client.get("/api/lines/cards/999", headers=auth_headers)
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "projection_not_found"
