"""Múltiplas pré-live de valor: pernas com valor pelo modelo, 2 ou 3 jogos em 3 h, odd total acima da justa (+10%),
congelada 70 min antes do primeiro apito, perde com uma perna perdida e ganha com todas, prévia antes disso."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import LineProjection, LiveSnapshot, Match, MultipleEntry, PrematchOdds, Team
from intellisports.services import multiples

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _game(db, n, kickoff, over15=(1.40, 2.9)):
    home, away = Team(country="England", name=f"H{n}"), Team(country="England", name=f"A{n}")
    db.add_all([home, away])
    db.flush()
    match = Match(
        league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
        status="scheduled", source="football_data_org",
    )  # fmt: skip
    db.add(match)
    db.flush()
    for market, lam in (("home_goals", 2.0), ("away_goals", 1.4)):  # total esperado 3,4: mais de 1,5 ~85%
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
    over, under = over15
    prices = {"goals_ou_books": {"pinnacle": {"1.5": {"over": over, "under": under}}}}  # casa ~67%: valor no mais
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=NOW, books=5, prices=prices))
    db.commit()
    return match


def test_value_legs_close_in_time_frozen_70_minutes_before_and_settled(session_factory, monkeypatch):
    monkeypatch.setattr(multiples, "ACTIVE", tuple(multiples.FAMILIES))  # a mecânica, com gols
    with session_factory() as db:
        games = [_game(db, i, NOW + timedelta(minutes=60 + 30 * i)) for i in range(3)]
        _game(db, 9, NOW + timedelta(hours=6))  # fora da janela de 3 h
        _game(db, 8, NOW + timedelta(minutes=80), over15=(1.15, 6.0))  # casa ~84%: sem valor e odd baixa
        view = multiples.view(db, NOW - timedelta(hours=1))
        goals = next(p for p in view["previews"] if p["family"] == "goals")
        # 2 pernas têm a maior chance combinada entre as que passam (odd 1,96, valor > +10%).
        assert len(goals["legs"]) == 2 and goals["odd"] == pytest.approx(1.96, abs=1e-3)
        assert goals["value"] >= 0.10 and goals["fair_odd"] < goals["odd"]
        assert multiples.freeze(db, NOW - timedelta(hours=1)) == 0  # ainda prévia
        assert multiples.freeze(db, NOW) == 1
        row = db.query(MultipleEntry).one()
        assert row.family == "goals" and {leg["match_id"] for leg in row.legs} <= {g.id for g in games}
        first = db.get(Match, row.legs[0]["match_id"])
        end = first.kickoff_utc + timedelta(minutes=112)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=first.id,
                captured_at=end,
                status="FT",
                minute=90,
                extra=None,
                home_goals=0,
                away_goals=1,
                stats={},
            )  # fmt: skip
        )
        db.commit()
        multiples.settle(db, end + timedelta(minutes=16))
        db.refresh(row)
        assert row.profit == -1.0 and row.settled_at is not None  # perdeu uma perna: perdeu a múltipla


def test_all_legs_won_pays_the_total_odd(session_factory, monkeypatch):
    monkeypatch.setattr(multiples, "ACTIVE", tuple(multiples.FAMILIES))  # a mecânica, com gols
    with session_factory() as db:
        games = [_game(db, i, NOW + timedelta(minutes=60 + 30 * i)) for i in range(2)]
        multiples.freeze(db, NOW)
        row = db.query(MultipleEntry).one()
        for g in games:
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=g.id,
                    captured_at=g.kickoff_utc + timedelta(minutes=30),
                    status="1H",
                    minute=30,
                    extra=None,
                    home_goals=1,
                    away_goals=1,
                    stats={},
                )  # fmt: skip
            )
        db.commit()
        multiples.settle(db, NOW + timedelta(hours=2))  # "mais de 1,5" já garantido ao vivo nas duas
        db.refresh(row)
        assert row.profit == pytest.approx(1.40**2 - 1, abs=1e-3)


def test_likely_but_badly_priced_combination_is_not_value():
    legs = [
        {"kickoff": "2026-11-29T15:15:00+00:00", "odd": 1.19, "model": 0.79, "market_prob": 0.78},
        {"kickoff": "2026-11-29T17:00:00+00:00", "odd": 1.21, "model": 0.82, "market_prob": 0.80},
    ]
    assert multiples.best_combo(legs) is None  # odd 1,44 contra justa 1,54: valor −6%


def test_only_corner_multiples_while_the_goal_model_is_rejected():
    assert multiples.ACTIVE == ("corners",)
