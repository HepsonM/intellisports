"""Múltiplas pré-live: pernas que passam nas regras, até 3 jogos em 3 h, congelada 70 min antes do primeiro apito,
perde com uma perna perdida e ganha com todas (odd total), prévia antes disso."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import LineProjection, LiveSnapshot, Match, MultipleEntry, PrematchOdds, Team
from intellisports.services import multiples

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _game(db, n, kickoff, over15=1.25):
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
    prices = {"goals_ou_books": {"pinnacle": {"1.5": {"over": over15, "under": 4.0}}}}
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=NOW, books=5, prices=prices))
    db.commit()
    return match


def test_three_close_games_frozen_70_minutes_before_and_settled(session_factory):
    with session_factory() as db:
        games = [_game(db, i, NOW + timedelta(minutes=60 + 30 * i)) for i in range(3)]
        _game(db, 9, NOW + timedelta(hours=6))  # fora da janela de 3 h
        _game(db, 8, NOW + timedelta(minutes=80), over15=1.05)  # odd abaixo de 1,15: fora
        view = multiples.view(db, NOW - timedelta(hours=1))
        goals = next(p for p in view["previews"] if p["family"] == "goals")
        assert [leg["match_id"] for leg in goals["legs"]] == [g.id for g in games]
        assert goals["odd"] == pytest.approx(1.25**3, abs=1e-3) and goals["model_prob"] > 0.5
        assert multiples.freeze(db, NOW - timedelta(hours=1)) == 0  # ainda prévia
        assert multiples.freeze(db, NOW) == 1
        assert multiples.freeze(db, NOW + timedelta(minutes=5)) == 0  # jogos já usados
        row = db.query(MultipleEntry).one()
        assert row.family == "goals" and len(row.legs) == 3
        # Primeira perna: 0 × 1 no fim (perdeu "mais de 1,5") → a múltipla perde na hora.
        end = games[0].kickoff_utc + timedelta(minutes=112)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=games[0].id,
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
        assert row.profit == -1.0 and row.settled_at is not None
        assert multiples.view(db, end)["evaluation"][0]["settled"] == 1


def test_all_legs_won_pays_the_total_odd(session_factory):
    with session_factory() as db:
        games = [_game(db, i, NOW + timedelta(minutes=60 + 30 * i)) for i in range(2)]
        multiples.freeze(db, NOW)
        row = db.query(MultipleEntry).one()
        assert len(row.legs) == 2  # só 2 jogos na janela
        for g in games:
            live = g.kickoff_utc + timedelta(minutes=30)
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=g.id,
                    captured_at=live,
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
        assert row.profit == pytest.approx(1.25**2 - 1, abs=1e-3)
