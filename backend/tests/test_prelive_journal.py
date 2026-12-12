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


def test_freeze_once_with_value_and_settle_with_clv(session_factory, monkeypatch):
    monkeypatch.setattr(prelive_journal, "REJECTED", {})  # a mecânica, com os mercados de gols do cenário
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


def test_extra_time_is_void(session_factory, monkeypatch):
    monkeypatch.setattr(prelive_journal, "REJECTED", {})  # a mecânica, com os mercados de gols do cenário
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


def test_shift_recovers_a_known_bias_and_adjust_keeps_both_sides_consistent():
    from types import SimpleNamespace

    from intellisports.services import calibration

    rng = np.random.default_rng(7)
    true = rng.uniform(0.3, 0.7, 4000)
    # Modelo 6 pontos acima da realidade (no logit, ~0,25): a correção precisa trazer a média de volta.
    model = 1 / (1 + np.exp(-(np.log(true / (1 - true)) + 0.25)))
    won = (rng.uniform(size=4000) < true).astype(float)
    rows = [SimpleNamespace(model=m, won=w, lost=1 - w) for m, w in zip(model, won, strict=True)]
    shift = calibration.fit_shift(rows)  # type: ignore[arg-type]
    assert shift == pytest.approx(-0.25, abs=0.08)
    picks = [
        {"line": 2.5, "side": "over", "odd": 2.0, "model": 0.6, "market_prob": 0.5, "edge": 0.1, "value": True},
        {"line": 2.5, "side": "under", "odd": 1.9, "model": 0.4, "market_prob": 0.5, "edge": -0.1, "value": False},
    ]
    fixed = calibration.adjust("goals_ou", picks, -0.5)
    assert fixed[0]["model"] + fixed[1]["model"] == pytest.approx(1.0)
    assert fixed[0]["model"] < 0.6 and fixed[0]["value"] is False  # a correção tirou o valor
    assert calibration.adjust("goals_1x2", picks, -0.5) == picks  # 1x2 não é corrigido por deslocamento


def test_predictions_are_logged_once_and_settled(session_factory):
    from intellisports.models import PredictionLog
    from intellisports.services import calibration

    with session_factory() as db:
        match = _setup(db)
        prelive_journal.freeze(db, NOW)
        prelive_journal.freeze(db, NOW + timedelta(minutes=5))
        rows = db.query(PredictionLog).all()
        assert {(r.market, r.side) for r in rows} >= {("goals_1x2", "home"), ("goals_ou", "over")}
        assert not any(r.market == "goals_ou" and r.side == "under" for r in rows)  # só o lado canônico
        assert len(rows) == len({(r.market, r.line, r.side) for r in rows})  # uma vez por jogo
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
                away_goals=1,
                stats={},
            )  # fmt: skip
        )
        match.status, match.home_goals, match.away_goals = "finished", 2, 1
        db.commit()
        assert calibration.settle(db, final + timedelta(minutes=16)) == len(rows)
        over = next(r for r in db.query(PredictionLog) if r.market == "goals_ou" and r.side == "over")
        assert (over.won, over.lost) == (1.0, 0.0)  # 3 gols: mais de 2,5
        home = next(r for r in db.query(PredictionLog) if r.market == "goals_1x2" and r.side == "home")
        assert (home.won, home.lost) == (1.0, 0.0)
        assert calibration.fit(db, final + timedelta(days=1)).startswith("0 ajustes")  # amostra pequena
        report = {r["market"]: r for r in calibration.report(db)}
        assert report["goals_ou"]["status"] == "small" and report["goals_ou"]["settled"] == 1


def test_settles_from_the_final_live_snapshot_before_the_calendar(session_factory, monkeypatch):
    monkeypatch.setattr(prelive_journal, "REJECTED", {})  # a mecânica, com os mercados de gols do cenário
    with session_factory() as db:
        match = _setup(db)
        prelive_journal.freeze(db, NOW)
        final = KICKOFF + timedelta(minutes=112)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=final,
                status="FT",
                minute=90,
                extra=None,
                home_goals=0,
                away_goals=1,
                stats={},
            )  # fmt: skip
        )
        match.status = "live"  # o calendário ainda não soube
        db.commit()
        assert prelive_journal.settle(db, final + timedelta(minutes=16)) == 2
        got = {e.market: e for e in db.query(PreliveJournalEntry)}
        assert got["goals_1x2"].profit == -1.0 and (got["goals_1x2"].home_n, got["goals_1x2"].away_n) == (0, 1)


def test_decided_live_when_the_outcome_is_already_certain_and_checked_again_at_the_end(session_factory, monkeypatch):
    monkeypatch.setattr(prelive_journal, "REJECTED", {})  # a mecânica, com os mercados de gols do cenário
    with session_factory() as db:
        match = _setup(db)
        prelive_journal.freeze(db, NOW)  # goals_1x2 (mandante) e away_goals (menos de 0,5)
        live = KICKOFF + timedelta(minutes=40)

        def snap(at, status, minute, home, away):
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match.id,
                    captured_at=at,
                    status=status,
                    minute=minute,
                    extra=None,
                    home_goals=home,
                    away_goals=away,
                    stats={},
                )  # fmt: skip
            )
            db.commit()

        match.status = "live"
        snap(live, "1H", 35, 1, 0)
        assert prelive_journal.settle(db, live + timedelta(minutes=1)) == 0  # nada garantido ainda
        snap(live + timedelta(minutes=30), "2H", 67, 1, 1)  # o visitante marcou: "menos de 0,5" já perdeu
        assert prelive_journal.settle(db, live + timedelta(minutes=31)) == 1
        away = next(e for e in db.query(PreliveJournalEntry) if e.market == "away_goals")
        assert away.profit == -1.0 and away.decided_minute == 67 and away.settled_at is None
        row = next(r for r in entries.listing(db, __import__("uuid").uuid4(), origin="journal")["entries"]
                   if r["market"] == "away_goals")  # fmt: skip
        assert row["status"] == "settled" and "decidida aos 67'" in row["result_text"]
        assert prelive_journal.evaluation(db)["total"]["decided_live"] == 1
        # VAR: o gol do visitante foi retirado; o apito final confere e corrige.
        final = live + timedelta(minutes=75)
        snap(final, "FT", 90, 2, 0)
        assert prelive_journal.settle(db, final + timedelta(minutes=16)) == 2
        away = next(e for e in db.query(PreliveJournalEntry) if e.market == "away_goals")
        assert away.profit == pytest.approx(1.9) and away.settled_at is not None


def test_neutral_venue_has_no_home_advantage():
    from datetime import date

    from intellisports.forecasting import team_counts
    from intellisports.forecasting.counts import CountGame
    from intellisports.services.live_feed import is_neutral

    assert is_neutral("LIBERTADORES", "Final") and is_neutral("UCL", " final ")
    assert not is_neutral("LIBERTADORES", "Semi-finals") and not is_neutral("COPA_DO_BRASIL", "Final")
    games = []
    for i in range(120):  # liga com mandante bem mais forte: 6 × 3 escanteios
        games.append(CountGame(i, "L", date(2026, 1, 1 + i % 28), 1 + i % 6, 7 + i % 6, 6, 3, 10, 8, None))
    games.append(CountGame(999, "L", date(2026, 3, 1), 1, 7, -1, -1, None, None, None, True))
    rows = [r for r in team_counts.build_rows(games, {}) if r.game.match_id == 999]
    home, away = (next(r for r in rows if r.side == s) for s in ("home", "away"))
    assert home.league_mean == away.league_mean == pytest.approx(4.5)
    assert home.x["venue_for"] == away.x["venue_for"] == 0.0


def test_rejected_goal_model_stays_out_of_the_journal(session_factory):
    with session_factory() as db:
        _setup(db)
        assert prelive_journal.freeze(db, NOW) == 0  # o cenário só tem mercados de gols, do modelo reprovado
        assert db.query(PreliveJournalEntry).count() == 0
        assert {r["market"] for r in prelive_journal.evaluation(db)["rejected"]} >= {"goals_ou", "goals_1x2"}


def test_one_entry_per_family_per_game(session_factory, monkeypatch):
    monkeypatch.setattr(prelive_journal, "REJECTED", {})
    with session_factory() as db:
        match = _setup(db)
        row = db.get(PrematchOdds, (match.id, "api_football_early"))
        # Gols do mandante: mais de 1,5 com o modelo (~65%) bem acima da casa (~45%) → mesma família dos gols do
        # visitante: só a de maior diferença entra.
        row.prices = {**row.prices, "home_goals_books": {"pinnacle": {"1.5": {"over": 2.1, "under": 1.75}}}}
        db.commit()
        prelive_journal.freeze(db, NOW)
        got = [e.market for e in db.query(PreliveJournalEntry)]
        assert "goals_1x2" in got  # família resultado
        assert len([m for m in got if m in ("home_goals", "away_goals")]) == 1


def test_v2_never_amplifies_the_disagreement_with_the_market():
    from types import SimpleNamespace

    from intellisports.services import calibration

    rng = np.random.default_rng(5)
    n = 20000
    market = rng.uniform(0.3, 0.7, n)
    zm = np.log(market / (1 - market))
    signal = rng.normal(0, 0.5, n)
    true = 1 / (1 + np.exp(-(zm + 1.5 * signal)))  # modelo tímido: a discordância real é maior
    model = 1 / (1 + np.exp(-(zm + signal)))
    won = (rng.uniform(size=n) < true).astype(float)
    rows = [
        SimpleNamespace(model=m, market_prob=k, won=w, lost=1 - w) for m, k, w in zip(model, market, won, strict=True)
    ]
    _, b = calibration.fit_v2(rows)  # type: ignore[arg-type]
    assert b <= 1.0  # teto: a calibração só encolhe a diferença (08/12/2026)


def test_v2_recovers_overconfidence_and_shrinks_toward_the_market():
    from types import SimpleNamespace

    from intellisports.services import calibration

    rng = np.random.default_rng(11)
    n = 20000
    market = rng.uniform(0.3, 0.7, n)
    zm = np.log(market / (1 - market))
    signal = rng.normal(0, 1.0, n)
    true = 1 / (1 + np.exp(-(zm + 0.4 * signal)))  # só 40% da discordância é real
    model = 1 / (1 + np.exp(-(zm + signal)))
    won = (rng.uniform(size=n) < true).astype(float)
    rows = [
        SimpleNamespace(model=m, market_prob=k, won=w, lost=1 - w) for m, k, w in zip(model, market, won, strict=True)
    ]
    c, b = calibration.fit_v2(rows)  # type: ignore[arg-type]
    assert b == pytest.approx(0.4, abs=0.08) and abs(c) < 0.1
    picks = [
        {"line": 9.5, "side": "over", "odd": 2.0, "model": 0.65, "market_prob": 0.5, "edge": 0.15, "value": True},
        {"line": 9.5, "side": "under", "odd": 1.9, "model": 0.35, "market_prob": 0.5, "edge": -0.15, "value": False},
    ]
    table = {"_pooled:escanteios": (0.0, 0.3)}
    fixed = calibration.correct("corners", picks, table)  # sem peso próprio: usa o da família
    assert fixed[0]["model"] + fixed[1]["model"] == pytest.approx(1.0)
    assert 0.5 < fixed[0]["model"] < 0.56 and fixed[0]["value"] is False
    assert calibration.correct("corners", picks, {}) == picks  # sem correção ajustada, nada muda
    assert calibration.correct("corners", picks, {"corners": (0.0, 1.0)}) == picks
    three = [
        {"line": None, "side": s, "odd": 3.0, "model": m, "market_prob": k, "edge": m - k, "value": False}
        for s, m, k in (("home", 0.5, 0.4), ("draw", 0.2, 0.3), ("away", 0.3, 0.3))
    ]
    out = calibration.correct("corners_1x2", three, {"_pooled:escanteios": (0.0, 0.0)})
    assert sum(p["model"] for p in out) == pytest.approx(1.0)
    assert [p["model"] for p in out] == pytest.approx([0.4, 0.3, 0.3], abs=1e-3)  # peso 0: vale a casa


def test_no_shift_when_model_has_no_weight(session_factory):
    """b no piso: o deslocamento c não vale sozinho (virava "sempre mais escanteios"); fica a chance da casa."""
    from intellisports.models import CalibrationShift
    from intellisports.services import calibration

    with session_factory() as db:
        now = datetime(2026, 12, 12, tzinfo=UTC)
        common = {"fitted_at": now, "samples": 427, "model_mean": 0.5, "real_mean": 0.56, "market_mean": 0.5,
                  "brier_model": 0.25, "brier_fixed": 0.24, "brier_market": 0.25}  # fmt: skip
        db.add(CalibrationShift(market="corners", shift=0.26, slope=0.0, **common))
        db.add(CalibrationShift(market="corners_ah", shift=0.12, slope=0.37, **common))
        db.commit()
        table = calibration.corrections(db)
        assert table["corners"] == (0.0, 0.0) and table["corners_ah"] == pytest.approx((0.12, 0.37))
    picks = [
        {"line": 9.5, "side": "over", "odd": 1.9, "model": 0.62, "market_prob": 0.5, "edge": 0.12, "value": True},
        {"line": 9.5, "side": "under", "odd": 1.9, "model": 0.38, "market_prob": 0.5, "edge": -0.12, "value": False},
    ]
    fixed = calibration.correct("corners", picks, table)
    assert [p["model"] for p in fixed] == pytest.approx([0.5, 0.5]) and not any(p["value"] for p in fixed)
