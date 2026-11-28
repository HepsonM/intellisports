"""Linhas de cartões: escada com valor só acima da folga e na faixa de odds, linha de valor, projeção sem futuro,
médias dos times e do árbitro (nomes unificados)."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import LineProjection, Match, PrematchOdds, Team
from intellisports.services import lines

CARDS = lines.MARKETS["cards"]
CORNERS = lines.MARKETS["corners"]

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


def test_ladder_marks_value_only_with_edge_and_odds_range():
    book = {"4.5": {"over": 2.07, "under": 1.78}, "2.5": {"over": 1.10, "under": 7.0}}
    rows = {r["line"]: r for r in lines.ladder(6.0, 0.06, book, CARDS.lines)}
    assert rows[4.5]["fair"] == pytest.approx((1 / 2.07) / (1 / 2.07 + 1 / 1.78), abs=1e-4)
    assert rows[4.5]["edge"] > 0.05 and rows[4.5]["value"]  # modelo 6 cartões contra casa ~46%
    assert rows[2.5]["edge"] is not None and not rows[2.5]["value"]  # odd 1,10: fora da faixa, nunca valor
    assert rows[6.5]["fair"] is None and not rows[6.5]["value"]  # sem preço, sem valor
    assert lines.value_line(list(rows.values()))["line"] in (2.5, 4.5)
    assert lines.value_line(lines.ladder(4.0, 0.06, None, CARDS.lines)) is None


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
                home_corners=5,
                away_corners=4,
                home_shots=12,
                away_shots=9,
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
        assert lines.project(db, NOW) == (
            "1 jogos; projetados cartões: 1, escanteios: 1, chutes no gol: 0 (histórico insuficiente), "
            "escanteios do mandante: 1, escanteios do visitante: 1, cartões do mandante: 1, cartões do visitante: 1, "
            "gols do mandante: 1, gols do visitante: 1"
        )
        proj = db.get(LineProjection, (upcoming.id, "cards"))
        assert proj is not None and proj.referee == "Bruno Arleu" and 3.0 < proj.lam < 6.0

        view = lines.view(db, CARDS, upcoming.id)
        assert view is not None and view["book"] == "bet365" and view["value_line"]["line"] == 4.5
        ref = view["referee_stats"]
        assert ref["games"] == len([i for i in range(130) if i % 3 == 0])  # "Bruno Arleu" = "Bruno Arleu de Araujo"
        assert ref["avg"] == pytest.approx(4.5, abs=0.1) and len(ref["last"]) == 10
        stats = view["team_stats"]["home"]
        assert stats["last20"]["games"] == 20 and stats["season"]["games"] == 15
        assert stats["last20"]["aux"] == 10.0 and stats["last20"]["aux_drawn"] == 12.0
        labels = [f["label"] for f in view["factors"]]
        assert any(label.startswith("Árbitro Bruno Arleu") for label in labels)
        assert [u["match_id"] for u in lines.upcoming(db, CARDS, NOW)] == [upcoming.id]
        corners = lines.view(db, CORNERS, upcoming.id)
        assert corners is not None and corners["referee_stats"] is None and corners["uses_referee"] is False
        assert corners["team_stats"]["home"]["last20"]["for"] == 5.0  # escanteios do mandante nos jogos
        assert any("escanteios" in f["label"] for f in corners["factors"])


def test_api_lines_requires_login_and_404(client, auth_headers):
    assert client.get("/api/lines/cards").status_code == 401
    assert client.get("/api/lines/passes", headers=auth_headers).status_code == 404
    assert client.get("/api/lines/cards", headers=auth_headers).json() == []
    missing = client.get("/api/lines/cards/999", headers=auth_headers)
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "projection_not_found"


def test_value_on_the_under_side_and_picks():
    book = {"4.5": {"over": 1.60, "under": 2.40}}  # casa: ~60% no mais
    rows = {r["line"]: r for r in lines.ladder(3.0, 0.06, book, CARDS.lines)}
    r = rows[4.5]
    assert r["edge"] < -0.05 and not r["value"] and r["value_under"]  # modelo 3 cartões: valor no menos
    sides = {p["side"]: p for p in lines.picks([r])}
    assert sides["under"]["odd"] == 2.40 and sides["under"]["edge"] == pytest.approx(-r["edge"], abs=1e-4)
    assert sides["under"]["model"] == pytest.approx(1 - r["model"], abs=1e-4) and sides["under"]["value"]
    assert sides["over"]["fair_odd"] == r["fair_odd"] and sides["under"]["fair_odd"] == r["fair_odd_under"]


def test_api_value_board(client, auth_headers):
    response = client.get("/api/lines/value/board", headers=auth_headers)
    assert response.status_code == 200 and response.json() == []


def test_team_corners_view_uses_each_team_side(session_factory):
    with session_factory() as db:
        home, away = Team(country="England", name="A"), Team(country="England", name="B")
        db.add_all([home, away])
        db.flush()
        _games(db, home, away)
        upcoming = Match(
            league="EPL", season="2026/27", kickoff_utc=NOW + timedelta(hours=8), home_team_id=home.id,
            away_team_id=away.id, status="scheduled", source="football_data_org",
        )  # fmt: skip
        db.add(upcoming)
        db.flush()
        db.add(
            PrematchOdds(
                match_id=upcoming.id,
                source="api_football_early",
                captured_at=NOW,
                books=3,
                prices={
                    "market_avg": {
                        "1x2": {"home": 1.5, "draw": 4.0, "away": 7.0},
                        "ou2.5": {"over": 1.8, "under": 2.0},
                    },
                    "home_corners_books": {"bet365": {"4.5": {"over": 1.8, "under": 1.9}}},
                },
            )  # fmt: skip
        )
        db.commit()
        lines.project(db, NOW)
        view = lines.view(db, lines.MARKETS["home_corners"], upcoming.id)
        assert view is not None and view["side"] == "home" and view["book"] == "bet365"
        assert view["series_roles"] == {"home": "for", "away": "against"}
        assert all(g["total"] == 5 for g in view["series"]["home"])  # o mandante fez 5 em cada jogo
        assert all(g["total"] == 5 for g in view["series"]["away"])  # e o visitante (sempre fora) cedeu 5
        assert any("favorito" in f["label"] for f in view["factors"])
        assert lines.view(db, lines.MARKETS["away_corners"], upcoming.id)["series_roles"]["away"] == "for"
