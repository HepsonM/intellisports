"""Mercados por placar e diário pré-live: leitura das odds, matriz, chance efetiva com devolução, liquidação (handicap,
dupla chance, ambos marcam, total de um time), decisão congelada uma vez com valor e CLV contra a foto de 1 h antes."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from intellisports.forecasting import grid_markets
from intellisports.models import LineProjection, LiveSnapshot, Match, PreliveJournalEntry, PrematchOdds, Team
from intellisports.services import entries, grid_lines, live_feed, prelive_journal

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(minutes=50)


def test_reads_handicap_three_way_double_chance_and_btts():
    items = [
        {
            "bookmakers": [
                {
                    "name": "Pinnacle",
                    "bets": [
                        {"name": "Corners Asian Handicap", "values": [
                            {"value": "Home -1", "odd": "1.67"}, {"value": "Away -1", "odd": "2.17"},
                            {"value": "Home -2", "odd": "2.01"},
                        ]},
                        {"name": "Match Winner", "values": [
                            {"value": "Home", "odd": "2.1"}, {"value": "Draw", "odd": "3.4"},
                            {"value": "Away", "odd": "3.6"},
                        ]},
                        {"name": "Double Chance", "values": [
                            {"value": "Home/Draw", "odd": "1.28"}, {"value": "Home/Away", "odd": "1.30"},
                            {"value": "Draw/Away", "odd": "1.80"},
                        ]},
                        {"name": "Both Teams Score", "values": [
                            {"value": "Yes", "odd": "1.8"}, {"value": "No", "odd": "1.95"},
                        ]},
                        {"name": "Total - Home", "values": [
                            {"value": "Over 1.5", "odd": "2.11"}, {"value": "Under 1.5", "odd": "1.77"},
                        ]},
                    ],
                }
            ]
        }
    ]  # fmt: skip
    _, prices = live_feed.parse_odds(items)
    assert prices["corners_ah_books"]["pinnacle"] == {"-1": {"home": 1.67, "away": 2.17}}  # linha incompleta fora
    assert prices["goals_1x2_books"]["pinnacle"] == {"home": 2.1, "draw": 3.4, "away": 3.6}
    assert prices["goals_dc_books"]["pinnacle"] == {"1x": 1.28, "12": 1.30, "x2": 1.80}
    assert prices["btts_books"]["pinnacle"] == {"yes": 1.8, "no": 1.95}
    assert prices["home_goals_books"]["pinnacle"] == {"1.5": {"over": 2.11, "under": 1.77}}


def test_matrix_keeps_each_side_mean_and_dependence_sign():
    for sigma in (0.0, 0.2, -0.2):
        grid = grid_markets.matrix(5.5, 0.07, 4.0, 0.08, sigma)
        assert grid.sum() == pytest.approx(1.0)
        i = np.arange(grid.shape[0])
        assert float((grid.sum(axis=1) * i).sum()) == pytest.approx(5.5, abs=0.02)
        assert float((grid.sum(axis=0) * i).sum()) == pytest.approx(4.0, abs=0.02)
    cov = {}
    for s in (0.0, 0.2, -0.2):
        grid = grid_markets.matrix(5.5, 0.07, 4.0, 0.08, s)
        cov[s] = float((grid * np.outer(i, i)).sum()) - 5.5 * 4.0
    assert cov[0.2] < -0.5 and cov[-0.2] > 0.5 and abs(cov[0.0]) < 0.05  # domínio: opostos; jogo aberto: juntos


def test_effective_chance_excludes_the_push():
    grid = np.zeros((4, 4))
    grid[2, 1], grid[1, 1], grid[0, 1] = 0.5, 0.3, 0.2  # mandante +1 (50%), igual (30%), −1 (20%)
    market = grid_lines.GRID_MARKETS["corners_ah"]
    quotes = {"-1": {"home": 1.9, "away": 1.9}}
    home = next(p for p in grid_lines.picks(market, grid, quotes) if p["side"] == "home")
    # Mandante −1: ganha só com +2 ou mais (0%), devolve com +1 (50%), perde no resto (50%): chance efetiva 0.
    assert home["model"] == pytest.approx(0.0)
    zero = next(p for p in grid_lines.picks(market, grid, {"0": {"home": 1.9, "away": 1.9}}) if p["side"] == "home")
    assert zero["model"] == pytest.approx(0.5 / 0.7, abs=1e-4)  # empate devolvido
    assert zero["selection_label"] == "Mandante 0"


def test_profit_for_each_kind():
    gm = grid_lines.GRID_MARKETS
    assert grid_lines.profit(gm["corners_ah"], -1.0, "home", 2.0, 6, 5) == 0.0  # devolvida
    assert grid_lines.profit(gm["corners_ah"], -1.0, "away", 2.0, 5, 5) == 1.0  # visitante +1
    assert grid_lines.profit(gm["goals_dc"], None, "x2", 1.8, 1, 1) == pytest.approx(0.8)
    assert grid_lines.profit(gm["goals_dc"], None, "1x", 1.3, 0, 2) == -1.0
    assert grid_lines.profit(gm["btts"], None, "no", 1.9, 2, 0) == pytest.approx(0.9)
    assert grid_lines.profit(gm["corners_1x2"], None, "draw", 9.0, 4, 4) == 8.0


def _setup(db):
    home, away = Team(country="England", name="A"), Team(country="England", name="B")
    db.add_all([home, away])
    db.flush()
    match = Match(
        league="EPL", season="2026/27", kickoff_utc=KICKOFF, home_team_id=home.id, away_team_id=away.id,
        status="scheduled", source="football_data_org",
    )  # fmt: skip
    db.add(match)
    db.flush()
    for market, lam in (("home_goals", 2.2), ("away_goals", 0.6), ("home_corners", 6.0), ("away_corners", 3.5)):
        db.add(
            LineProjection(
                match_id=match.id,
                market=market,
                computed_at=NOW,
                lam=lam,
                alpha=0.0,
                league_mean=1.4,
                referee=None,
                referee_games=0,
                h2h_games=0,
                factors={},
            )  # fmt: skip
        )
    early = {
        # Modelo: mandante ~70%; a casa sem margem dá ~47% → valor no mandante.
        "goals_1x2_books": {"pinnacle": {"home": 2.05, "draw": 3.5, "away": 3.9}},
        # Mais de 2,5 gols: o modelo dá ~58%, a casa ~57% → sem valor.
        "goals_ou_books": {"pinnacle": {"2.5": {"over": 1.72, "under": 2.2}}},
        # Gols do visitante: menos de 0,5 com 1,40 ou mais e o modelo bem acima da casa.
        "away_goals_books": {"pinnacle": {"0.5": {"over": 1.4, "under": 2.9}}},
    }
    db.add(
        PrematchOdds(
            match_id=match.id,
            source="api_football_early",
            captured_at=NOW - timedelta(hours=2),
            books=5,
            prices=early,
        )  # fmt: skip
    )
    db.commit()
    return match


def test_freeze_once_with_value_and_settle_with_clv(session_factory):
    with session_factory() as db:
        match = _setup(db)
        assert prelive_journal.freeze(db, NOW) == 2
        assert prelive_journal.freeze(db, NOW + timedelta(minutes=5)) == 0  # cada mercado uma vez
        got = {e.market: e for e in db.query(PreliveJournalEntry)}
        assert set(got) == {"goals_1x2", "away_goals"}
        assert got["goals_1x2"].side == "home" and got["goals_1x2"].odd == 2.05
        assert got["away_goals"].selection_label == "Menos de 0,5"
        db.add(
            PrematchOdds(
                match_id=match.id,
                source="api_football",
                captured_at=KICKOFF - timedelta(hours=1),
                books=5,
                prices={"goals_1x2_books": {"pinnacle": {"home": 1.9, "draw": 3.6, "away": 4.3}}},
            )  # fmt: skip
        )
        final = KICKOFF + timedelta(minutes=112)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=final,
                status="FT",
                minute=90,
                extra=None,
                home_goals=2,
                away_goals=0,
                stats={},
            )  # fmt: skip
        )
        match.status, match.home_goals, match.away_goals = "finished", 2, 0
        db.commit()
        assert prelive_journal.settle(db, final + timedelta(minutes=5)) == 0
        assert prelive_journal.settle(db, final + timedelta(minutes=16)) == 2
    with session_factory() as db:
        got = {e.market: e for e in db.query(PreliveJournalEntry)}
        assert got["goals_1x2"].profit == pytest.approx(1.05)
        assert got["goals_1x2"].clv == pytest.approx(2.05 / 1.9 - 1, abs=1e-4)
        assert got["away_goals"].profit == pytest.approx(1.9)  # menos de 0,5 do visitante a 2,90
        assert got["away_goals"].clv is None  # sem a linha na foto de 1 h antes
        ev = prelive_journal.evaluation(db)
        assert ev["total"]["settled"] == 2 and ev["total"]["wins"] == 2
        listed = entries.listing(db, __import__("uuid").uuid4(), origin="journal")["entries"]
        assert len(listed) == 2 and all(not e["result_hidden"] for e in listed)


def test_extra_time_is_void(session_factory):
    with session_factory() as db:
        match = _setup(db)
        prelive_journal.freeze(db, NOW)
        final = KICKOFF + timedelta(minutes=150)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=final,
                status="AET",
                minute=120,
                extra=None,
                home_goals=2,
                away_goals=1,
                stats={},
            )  # fmt: skip
        )
        match.status = "finished"
        db.commit()
        prelive_journal.settle(db, final + timedelta(minutes=20))
        assert all(e.void and "prorrogação" in e.void for e in db.query(PreliveJournalEntry))
