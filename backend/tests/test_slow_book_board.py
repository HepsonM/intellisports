"""Tela da casa lenta: casa comum acima do preço justo da Pinnacle, só jogos das próximas 48 h."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, PrematchOdds, Team, User
from intellisports.services import slow_book_board

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _game(db, kickoff, prices):
    tag = f"{kickoff:%d%H}"
    home, away = Team(country="England", name=f"Casa{tag}"), Team(country="England", name=f"Fora{tag}")
    db.add_all([home, away])
    db.flush()
    match = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
                  status="scheduled", source="football_data_org")  # fmt: skip
    db.add(match)
    db.flush()
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=NOW - timedelta(hours=1), books=4,
                        prices=prices))  # fmt: skip
    db.commit()
    return match


def test_board_shows_a_common_book_paying_above_the_pinnacle_fair_price(session_factory):
    prices = {"goals_1x2_books": {"pinnacle": {"home": 2.00, "draw": 3.60, "away": 4.00},
                                  "bet365": {"home": 2.15, "draw": 3.40, "away": 3.80}}}  # fmt: skip
    with session_factory() as db:
        user = User(email="c@x.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.commit()
        match = _game(db, NOW + timedelta(hours=5), prices)
        _game(db, NOW + timedelta(hours=60), prices)  # fora das 48 h
        out = slow_book_board.board(db, user.id, NOW)
        assert [g["match_id"] for g in out["games"]] == [match.id]
        option = out["games"][0]["options"][0]
        assert option["market"] == "goals_1x2" and option["book"] == "bet365"
        assert option["selection"] == match_home(db, match)
        assert option["above"] and option["edge"] > 0.02 and option["sharp_odd"] == 2.00
        assert not out["study"]["registered"]


def match_home(db, match):
    return db.get(Team, match.home_team_id).name
