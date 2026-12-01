"""Estudo dos chutes do jogador contra a Bet365: odds lidas, nomes pareados e liquidação (devolve se não jogou)."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, PlayerMatchStat, PrematchOdds, ProtocolRegistration, Team, User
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


def test_find_in_book_cases_seen_in_coventry_ipswich():
    book = {n: {} for n in ("Emersonn Silva", "Issahaku Fatawu", "Jaden Philogene-Bidace", "Abdoul Ouattara",
                            "Bobby Thomas", "Brandon Thomas-Asante")}  # fmt: skip
    assert ppp.find_in_book(["Emersonn"], book, True) == "Emersonn Silva"
    assert ppp.find_in_book(["J. Philogene"], book, True) == "Jaden Philogene-Bidace"
    assert ppp.find_in_book(["A. Fatawu"], book, True) == "Issahaku Fatawu"
    assert ppp.find_in_book(["A. Fatawu"], book, False) is None  # outro titular com o mesmo sobrenome: não arrisca
    assert ppp.find_in_book(["B. Thomas"], book, True) == "Bobby Thomas"
    assert ppp.find_in_book(["C. Walton"], book, True) is None  # goleiro: não há linha de chutes


def _world(db, status="finished"):
    user = User(email="p@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
    home, away = Team(country="England", name="A"), Team(country="England", name="B")
    db.add_all([user, home, away])
    db.flush()
    kickoff = NOW - timedelta(hours=5) if status == "finished" else NOW + timedelta(minutes=30)
    match = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id,
                  away_team_id=away.id, status=status, source="api_football")  # fmt: skip
    db.add(match)
    db.flush()
    return user, match, kickoff


def test_settles_by_the_slot_and_voids_when_he_did_not_start(session_factory):
    with session_factory() as db:
        user, match, kickoff = _world(db)

        def stat(pid, shots, starter=True, minutes=90, red=0):
            return PlayerMatchStat(match_id=match.id, player_id=pid, kickoff=kickoff, league="EPL", side="home",
                                   team_api_id=10, name=f"P{pid}", starter=starter, minutes=minutes, shots=shots,
                                   red=red)  # fmt: skip

        # 1 saiu aos 70 e o 5 entrou (23 min); 3 foi expulso aos 40 (sem substituto); 4 veio do banco.
        db.add_all([stat(1, 1, minutes=70), stat(5, 2, starter=False, minutes=23), stat(2, None),
                    stat(3, 0, minutes=40, red=1), stat(4, 3, starter=False, minutes=60)])  # fmt: skip
        entry = {"match_id": match.id, "kickoff": kickoff.isoformat(), "market": "player_shots", "odd": 2.5,
                 "book_name": "X", "threshold": 2}  # fmt: skip
        entries = [{**entry, "player_id": pid} for pid in (1, 2, 3, 4, 9)]
        reg = ProtocolRegistration(user_id=user.id, key=ppp.PROTOCOL_KEY, registered_at=kickoff - timedelta(days=1),
                                   protocol=ppp.PROTOCOL, protocol_hash="h",
                                   result={"decided": {}, "entries": entries})  # fmt: skip
        db.add(reg)
        db.commit()
        assert ppp.settle(db, reg, NOW) == 5
        got = {e["player_id"]: e for e in reg.result["entries"]}
        assert got[1]["total"] == 3 and got[1]["sub_player_id"] == 5 and got[1]["profit"] == 1.5  # 1 + 2 da vaga
        assert got[2]["profit"] == -1.0  # vazio com outros medidos no jogo = 0 chutes
        assert got[3]["total"] == 0 and got[3]["sub_player_id"] is None  # expulso: ninguém entra no lugar
        assert "não começou" in got[4]["void"] and "não começou" in got[9]["void"]


def test_decides_only_starters_by_the_slot_after_the_lineup(session_factory, monkeypatch):
    from intellisports.services import player_props

    def proj(chance2):
        return {"lines": {"0.5": 0.8, "1.5": chance2, "2.5": 0.2, "3.5": 0.05}}

    players = [
        {"player_id": 1, "name": "A. Ouattara", "side": "home", "slot": {"shots": proj(0.50)}},  # 0,50 × 2,40 = +20%
        {"player_id": 2, "name": "B. Saka", "side": "home", "slot": {"shots": proj(0.70)}},  # banco: fica de fora
        {"player_id": 3, "name": "C. Palmer", "side": "away", "slot": {"shots": proj(0.45)}},  # 0,45 × 2,30 = +3,5%
    ]
    monkeypatch.setattr(player_props, "match_players", lambda db, mid: {"players": players})
    with session_factory() as db:
        user, match, kickoff = _world(db, status="scheduled")
        reg = ppp.register(db, user, NOW - timedelta(hours=1))
        lineup = {"home": [1] + list(range(100, 110)), "away": [3] + list(range(200, 210)),
                  "names": {"1": "Ali Ouattara"}}  # fmt: skip
        book = {"Ali Ouattara": {"2": 2.40}, "Bukayo Saka": {"2": 3.0}, "Cole Palmer": {"2": 2.30}}
        db.add(PrematchOdds(match_id=match.id, source=ppp.DECISION_SOURCE, captured_at=NOW, books=1,
                            prices={"player_shots_books": {"bet365": book}, "lineup": lineup}))  # fmt: skip
        db.commit()
        ppp.decide_safely(db, match, NOW)
        entries = reg.result["entries"]
        assert len(entries) == 1 and entries[0]["player_id"] == 1 and entries[0]["threshold"] == 2
        assert entries[0]["edge"] == 0.2 and reg.result["decided"] == {str(match.id): 1}
        # Decidido uma vez só; depois do apito, nada.
        ppp.decide_safely(db, match, NOW + timedelta(minutes=5))
        assert ppp.run(db, NOW + timedelta(minutes=5)).startswith("0 jogos decididos")
        assert len(reg.result["entries"]) == 1


def test_house_view_hides_odds_before_kickoff_and_settles_by_the_slot(session_factory):
    from intellisports.services import player_props

    with session_factory() as db:
        _, match, kickoff = _world(db)
        lineup = {"home": [1] + list(range(100, 110)), "away": list(range(200, 211)), "names": {"1": "Ali Ouattara"}}
        db.add(PrematchOdds(match_id=match.id, source="api_football_lineup", captured_at=kickoff, books=1,
                            prices={"lineup": lineup}))  # fmt: skip
        book = {"Ali Ouattara": {"1": 1.5, "2": 3.0}}
        db.add(PrematchOdds(match_id=match.id, source="api_football_close", captured_at=kickoff, books=1,
                            prices={"player_shots_books": {"bet365": book}}))  # fmt: skip
        db.add_all([
            PlayerMatchStat(match_id=match.id, player_id=1, kickoff=kickoff, league="EPL", side="home",
                            team_api_id=10, name="A. Ouattara", starter=True, minutes=70, shots=1),
            PlayerMatchStat(match_id=match.id, player_id=5, kickoff=kickoff, league="EPL", side="home",
                            team_api_id=10, name="Reserva", starter=False, minutes=23, shots=1),
        ])  # fmt: skip
        db.commit()
        players = [{"player_id": 1, "name": "A. Ouattara"}]
        before = player_props.house_view(db, match, players, kickoff - timedelta(minutes=1))
        assert before["starters"][0] == 1 and before["players"] == {} and not before["after_kickoff"]
        after = player_props.house_view(db, match, players, NOW)
        shots = after["players"]["1"]["shots"]
        assert after["source"] == "api_football_close" and shots["odds"] == {"1": 1.5, "2": 3.0}
        assert shots["actual"] == 2  # 1 dele + 1 de quem entrou no lugar
