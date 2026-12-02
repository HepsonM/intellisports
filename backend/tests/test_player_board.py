"""Tela Jogadores: projeções pré-calculadas, jogos do dia por time, explorador com taxa de acerto e busca local."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, PlayerMatchStat, PlayerProjection, PrematchOdds, Team
from intellisports.services import player_board, player_props

NOW = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


def _teams(db):
    home = Team(country="England", name="Coventry", api_football_id=10)
    away = Team(country="England", name="Ipswich", api_football_id=11)
    db.add_all([home, away])
    db.flush()
    return home, away


def _match(db, home, away, kickoff, status="scheduled", league="EPL", **kw):
    api_id = kw.pop("api_id", 1)
    m = Match(league=league, season=f"2026/27#{api_id}", kickoff_utc=kickoff, home_team_id=home.id,
              away_team_id=away.id, status=status, source="api_football", api_football_id=api_id, **kw)  # fmt: skip
    db.add(m)
    db.flush()
    return m


def _stat(match, pid, side, shots, minutes=90, starter=True, name=None, kickoff=None, league="EPL", team=10):
    return PlayerMatchStat(match_id=match.id, player_id=pid, kickoff=kickoff or match.kickoff_utc, league=league,
                           side=side, team_api_id=team, name=name or f"P{pid}", position="F", starter=starter,
                           minutes=minutes, shots=shots)  # fmt: skip


def _prop(expected):
    return {"expected": expected, "p_start": 0.9, "p_sub": 0.05, "expected_minutes": 80, "lines": {"0.5": 0.6},
            "low": 0, "high": 3, "rate90": 1.2, "minutes_seen": 900}  # fmt: skip


def test_refresh_projects_only_upcoming_and_stale(session_factory, monkeypatch):
    calls: list[int] = []

    def fake(db, match_id):
        calls.append(match_id)
        return {"players": [{"player_id": 1}]}

    monkeypatch.setattr(player_props, "match_players", fake)
    with session_factory() as db:
        home, away = _teams(db)
        soon = _match(db, home, away, NOW + timedelta(hours=5))
        far = _match(db, home, away, NOW + timedelta(days=5), api_id=2)
        fresh = _match(db, home, away, NOW + timedelta(hours=8), api_id=3)
        db.add(PlayerProjection(match_id=fresh.id, computed_at=NOW - timedelta(hours=1), payload={}))
        db.commit()
        assert player_board.refresh(db, NOW).startswith("1 jogos projetados")
        assert calls == [soon.id] and far.id not in calls
        assert db.get(PlayerProjection, soon.id).payload["players"][0]["player_id"] == 1


def test_games_view_by_match_with_lineup_and_what_they_did(session_factory):
    with session_factory() as db:
        home, away = _teams(db)
        done = _match(db, home, away, NOW - timedelta(hours=3), status="finished", home_goals=2, away_goals=1)
        later = _match(db, home, away, NOW + timedelta(hours=4), api_id=2)
        players = [
            {"player_id": 1, "name": "A", "position": "F", "position_name": "Atacante", "side": "home",
             "props": {"shots": _prop(2.1)}, "slot": {"shots": _prop(2.4)},
             "form": [{"min": 90, "st": True, "shots": 3}, {"min": 20, "st": False, "shots": None}]},
            {"player_id": 2, "name": "B", "position": "D", "position_name": "Defensor", "side": "away",
             "props": {"shots": _prop(0.4)}, "slot": {}, "form": []},
        ]  # fmt: skip
        for m in (done, later):
            db.add(PlayerProjection(match_id=m.id, computed_at=NOW, payload={"players": players}))
        db.add(PrematchOdds(match_id=done.id, source="api_football_lineup", captured_at=NOW, books=0,
                            prices={"lineup": {"home": [1], "away": []}}))  # fmt: skip
        db.add(_stat(done, 1, "home", 4))
        db.commit()
        view = player_board.games_view(db, NOW, "shots")
        assert [m["match_id"] for m in view["matches"]] == [done.id, later.id]
        first = view["matches"][0]
        assert first["home"] == "Coventry" and first["lineup"] and first["players_ready"]
        a, b = first["players"]
        assert a["confirmed"] is True and b["confirmed"] is False
        assert a["actual"] == 4 and b["played"] is False and b["actual"] is None
        assert a["form"] == [3, None] and a["form_starter"] == [True, False] and a["slot"]["expected"] == 2.4
        assert view["matches"][1]["players"][0]["confirmed"] is None  # escalação ainda não saiu
        # Destaques do dia: só jogos por começar e quem deve começar jogando; o maior esperado primeiro.
        leaders = view["leaders"]["shots"]
        assert [r["player_id"] for r in leaders] == [1, 2] and leaders[0]["match_id"] == later.id
        assert leaders[0]["team"] == "Coventry" and leaders[0]["opponent"] == "Ipswich"


def test_explore_hit_rate_period_and_unmeasured_games(session_factory):
    with session_factory() as db:
        home, away = _teams(db)
        games = [_match(db, home, away, NOW - timedelta(days=10 - i), status="finished", api_id=100 + i)
                 for i in range(6)]  # fmt: skip
        shots = [0, 1, 2, 3, None, 2]  # o 5º jogo não foi medido pela fonte (ninguém com chutes)
        for m, s in zip(games, shots, strict=True):
            db.add(_stat(m, 1, "home", s, name="Bukayo Saka"))
        db.commit()
        season = player_board.explore(db, "EPL", "shots", NOW, "season", 1.5, min_minutes=0)
        row = season["players"][0]
        assert row["games"] == 6 and row["measured"] == 5 and row["total"] == 8
        assert row["hits"] == 3 and row["form"][-2] is None  # 2+ chutes em 3 dos 5 medidos
        last5 = player_board.explore(db, "EPL", "shots", NOW, "last5", 1.5)
        assert last5["players"][0]["games"] == 5 and last5["players"][0]["hits"] == 3
        assert player_board.explore(db, "EPL", "shots", NOW, "season", 1.5, min_minutes=900)["players"] == []
        assert season["league"]["name"] == "Premier League"
        assert player_board.leagues(db, NOW)[0]["code"] == "EPL"
        db.add(_stat(games[0], 2, "home", 1, name="A. Wan-Bissaka", kickoff=NOW - timedelta(days=1)))
        db.commit()
        found = player_board.local_search(db, "saka")
        assert [f["player_id"] for f in found] == [1, 2]  # "Saka" começa uma palavra; "Bissaka" só contém
        assert found[0]["player_id"] == 1 and found[0]["team"] == "Coventry" and found[0]["games"] == 6
        assert player_board.local_search(db, "x") == []
