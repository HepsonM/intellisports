"""Pré-registro do CLV 24 a 48 h antes: soma no N, decide só na janela (uma vez por jogo), só Pinnacle e só com
valor, CLV contra a Pinnacle sem margem de 1 h antes, total guardado até 300 e resultado congelado."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import LineProjection, LiveSnapshot, Match, PrematchOdds, Team, User
from intellisports.services import clv_protocol as clv
from intellisports.services import entries
from intellisports.services.observation import ObservationError

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(hours=40)


def _setup(db, kickoff=KICKOFF, taken=NOW - timedelta(minutes=30)):
    user = User(email="c@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
    home, away = Team(country="England", name="A"), Team(country="England", name="B")
    db.add_all([user, home, away])
    db.flush()
    match = Match(
        league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
        status="scheduled", source="football_data_org",
    )  # fmt: skip
    db.add(match)
    db.flush()
    for market, lam in (("home_goals", 2.2), ("away_goals", 0.6)):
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
    prices = {
        "goals_1x2_books": {"pinnacle": {"home": 2.05, "draw": 3.5, "away": 3.9}},  # valor no mandante
        "btts_books": {"bet365": {"yes": 1.4, "no": 2.9}},  # outra casa: fora
    }
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=taken, books=5, prices=prices))
    db.commit()
    return user, match


def test_register_counts_in_n_and_only_once(session_factory):
    with session_factory() as db:
        user, _ = _setup(db)
        before = trial_count(db, user.id)
        clv.register(db, user, NOW - timedelta(days=1))
        assert trial_count(db, user.id) == before + 1
        with pytest.raises(ObservationError):
            clv.register(db, user, NOW)


def test_decides_only_inside_the_window_and_measures_clv(session_factory):
    with session_factory() as db:
        user, match = _setup(db)
        reg = clv.register(db, user, NOW - timedelta(days=1))
        assert clv.freeze(db, reg, KICKOFF - timedelta(hours=50)) == 0  # antes da janela
        assert clv.freeze(db, reg, NOW) == 1
        assert clv.freeze(db, reg, NOW + timedelta(hours=1)) == 0  # uma vez por jogo
        (entry,) = reg.result["entries"]
        assert entry["market"] == "goals_1x2" and entry["side"] == "home" and entry["odd"] == 2.05
        db.add(
            PrematchOdds(
                match_id=match.id,
                source="api_football",
                captured_at=KICKOFF - timedelta(hours=1),
                books=5,
                prices={"goals_1x2_books": {"pinnacle": {"home": 1.80, "draw": 3.8, "away": 4.8}}},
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
                home_goals=1,
                away_goals=0,
                stats={},
            )  # fmt: skip
        )
        db.commit()
        assert clv.settle(db, reg, final + timedelta(minutes=16)) == 1
        (entry,) = reg.result["entries"]
        fair = (1 / 1.80) / (1 / 1.80 + 1 / 3.8 + 1 / 4.8)
        assert entry["clv"] == pytest.approx(2.05 * fair - 1, abs=1e-3) and entry["clv"] > 0
        assert entry["profit"] == pytest.approx(1.05)
        listed = entries.listing(db, user.id, origin="study")
        assert listed["entries"][0]["clv"] == entry["clv"] and listed["summary"]["study"]["profit"] is None
        assert clv.section(db, user.id, final)["collected"] == 1


def test_old_snapshot_outside_the_window_is_not_used(session_factory):
    with session_factory() as db:
        user, _ = _setup(db, taken=KICKOFF - timedelta(hours=60))
        reg = clv.register(db, user, NOW - timedelta(days=1))
        assert clv.freeze(db, reg, NOW) == 0
