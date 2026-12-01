"""Estudo dos chutes do jogador contra a Bet365: odds lidas, nomes pareados e liquidação (devolve se não jogou)."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, PlayerMatchStat, ProtocolRegistration, Team, User
from intellisports.services import live_feed
from intellisports.services import player_props_protocol as ppp

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def test_player_shots_odds_are_read_per_book():
    items = [{"bookmakers": [{"name": "Bet365", "bets": [
        {"name": "Home Player Shots", "values": [{"value": "Bukayo Saka - 1", "odd": "1.10"},
                                                 {"value": "Bukayo Saka - 2", "odd": "1.62"}]},
        {"name": "Away Player Shots", "values": [{"value": "Cole Palmer - 3", "odd": "2.75"}]},
        {"name": "Goalkeeper Saves", "values": [{"value": "David Raya - 2", "odd": "1.50"}]},
    ]}]}]  # fmt: skip
    _, prices = live_feed.parse_odds(items)
    shots = prices["player_shots_books"]["bet365"]
    assert shots["Bukayo Saka"] == {"1": 1.10, "2": 1.62} and shots["Cole Palmer"] == {"3": 2.75}
    assert prices["player_saves_books"]["bet365"]["David Raya"] == {"2": 1.50}


def test_same_player_by_surname_and_initial():
    assert ppp.same_player("A. Ouattara", "Ali Ouattara")
    assert ppp.same_player("Bukayo Saka", "Bukayo Saka")
    assert ppp.same_player("Ł. Fabiański", "Lukasz Fabianski")
    assert not ppp.same_player("A. Ouattara", "Dango Ouattara")
    assert not ppp.same_player("B. Saka", "B. Silva")


def test_settles_by_player_shots_and_voids_when_he_did_not_play(session_factory):
    with session_factory() as db:
        user = User(email="p@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        home, away = Team(country="England", name="A"), Team(country="England", name="B")
        db.add_all([user, home, away])
        db.flush()
        kickoff = NOW - timedelta(hours=5)
        match = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id,
                      away_team_id=away.id, status="finished", source="api_football")  # fmt: skip
        db.add(match)
        db.flush()

        def stat(pid, shots):
            return PlayerMatchStat(match_id=match.id, player_id=pid, kickoff=kickoff, league="EPL", side="home",
                                   name=f"P{pid}", starter=True, minutes=90, shots=shots)  # fmt: skip

        db.add_all([stat(1, 3), stat(2, None)])
        entry = {"match_id": match.id, "kickoff": kickoff.isoformat(), "market": "player_shots", "odd": 2.5,
                 "book_name": "X", "threshold": 2}  # fmt: skip
        entries = [{**entry, "player_id": pid} for pid in (1, 2, 9)]
        reg = ProtocolRegistration(user_id=user.id, key=ppp.PROTOCOL_KEY, registered_at=kickoff - timedelta(days=1),
                                   protocol=ppp.PROTOCOL, protocol_hash="h",
                                   result={"decided": {}, "entries": entries})  # fmt: skip
        db.add(reg)
        db.commit()
        assert ppp.settle(db, reg, NOW) == 3
        got = {e["player_id"]: e for e in reg.result["entries"]}
        assert got[1]["profit"] == 1.5 and got[1]["total"] == 3  # 3 chutes: 2 ou mais
        assert got[2]["profit"] == -1.0  # vazio com outros medidos no jogo = 0 chutes
        assert "não entrou" in got[9]["void"]
