"""Casa lenta contra a Pinnacle daqui para frente: escolhe a melhor odd nomeada 2% acima da chance justa da Pinnacle,
uma por mercado, decide uma vez por jogo, liquida e mede o CLV contra a Pinnacle de 1 h antes; soma no N."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import LiveSnapshot, Match, PrematchOdds, Team, User
from intellisports.services import slow_book_protocol as sb

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(hours=30)

EARLY = {
    "goals_1x2_books": {
        "pinnacle": {"home": 2.00, "draw": 3.60, "away": 4.20},  # justa ~48,7% no mandante
        "bet365": {"home": 2.15, "draw": 3.40, "away": 3.90},  # 2,15 × 0,487 − 1 = +4,7%
        "betano": {"home": 2.60, "draw": 3.0, "away": 3.0},  # casa fora da lista: não conta
    },
    "goals_ou_books": {
        "pinnacle": {"2.5": {"over": 1.90, "under": 1.95}},
        "william hill": {"2.5": {"over": 1.91, "under": 1.96}},  # quase igual: sem valor
    },
}


def test_picks_only_named_books_above_the_sharp_fair_price():
    chosen = sb.picks(EARLY)
    assert len(chosen) == 1
    (p,) = chosen
    assert p["market"] == "goals_1x2" and p["side"] == "home" and p["odd"] == 2.15 and p["book"] == "bet365"
    assert p["edge"] > 0.02 and p["selection_label"] == "Mandante"


def test_register_freeze_settle_and_clv(session_factory):
    with session_factory() as db:
        user = User(email="s@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        home, away = Team(country="England", name="A"), Team(country="England", name="B")
        db.add_all([user, home, away])
        db.flush()
        match = Match(
            league="EPL", season="2026/27", kickoff_utc=KICKOFF, home_team_id=home.id, away_team_id=away.id,
            status="scheduled", source="football_data_org",
        )  # fmt: skip
        db.add(match)
        db.add(PrematchOdds(match_id=1, source="api_football_early", captured_at=NOW, books=5, prices=EARLY))
        db.commit()
        before = trial_count(db, user.id)
        reg = sb.register(db, user, NOW - timedelta(minutes=5))
        assert trial_count(db, user.id) == before + 1
        assert sb.freeze(db, reg, NOW) == 1 and sb.freeze(db, reg, NOW + timedelta(hours=1)) == 0
        closing = {
            "goals_1x2_books": {
                "pinnacle": {"home": 1.85, "draw": 3.8, "away": 4.8},
                "bet365": EARLY["goals_1x2_books"]["bet365"],
            }
        }
        db.add(PrematchOdds(match_id=match.id, source="api_football", captured_at=KICKOFF - timedelta(hours=1), books=5,
                            prices=closing))  # fmt: skip
        end = KICKOFF + timedelta(minutes=112)
        db.add(LiveSnapshot(source="api_football", match_id=match.id, captured_at=end, status="FT", minute=90,
                            extra=None, home_goals=2, away_goals=0, stats={}))  # fmt: skip
        db.commit()
        assert sb.settle(db, reg, end + timedelta(minutes=16)) == 1
        (entry,) = reg.result["entries"]
        fair = (1 / 1.85) / (1 / 1.85 + 1 / 3.8 + 1 / 4.8)
        assert entry["profit"] == pytest.approx(1.15) and entry["clv"] == pytest.approx(2.15 * fair - 1, abs=1e-3)
        assert sb.section(db, user.id, end)["collected"] == 1
