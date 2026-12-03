"""Tela Clubes: um clube uma vez só, visão geral, números contra a média, jogos e elenco pelo banco."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, PlayerMatchStat, Team
from intellisports.services import club_board

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)


def _teams(db, n=6):
    teams = [Team(country="England", name=f"T{i}", api_football_id=100 + i) for i in range(n)]
    db.add_all(teams)
    db.flush()
    return teams


def _match(db, home, away, kickoff, goals=(1, 0), *, league="EPL", season="2026/27", status="finished",
           corners=(6, 2)):  # fmt: skip
    m = Match(league=league, season=season, kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
              status=status, source="test", matchday=1,
              home_goals=goals[0] if status == "finished" else None,
              away_goals=goals[1] if status == "finished" else None,
              home_corners=corners[0], away_corners=corners[1], home_yellow=1, away_yellow=2,
              home_red=0, away_red=0)  # fmt: skip
    db.add(m)
    db.flush()
    return m


def test_index_lists_each_club_once_and_cups_only_without_league(session_factory):
    with session_factory() as db:
        t = _teams(db)
        _match(db, t[0], t[1], NOW - timedelta(days=3), goals=(2, 0))
        _match(db, t[2], t[3], NOW - timedelta(days=3), goals=(0, 0))
        _match(db, t[0], t[4], NOW - timedelta(days=1), league="UCL")  # t0 tem liga; t4 só joga a copa
        _match(db, t[1], t[0], NOW + timedelta(days=2), status="scheduled")
        epl = club_board.index(db, "EPL", NOW)
        assert [c["name"] for c in epl["clubs"]][0] == "T0" and epl["clubs"][0]["position"] == 1
        assert epl["clubs"][0]["form"] == ["V"] and epl["clubs"][0]["next"]["opponent"] == "T1"
        assert [c["name"] for c in club_board.index(db, "UCL", NOW)["clubs"]] == ["T4"]


def test_numbers_against_league_average_and_venue(session_factory):
    with session_factory() as db:
        t = _teams(db)
        _match(db, t[0], t[1], NOW - timedelta(days=10), corners=(8, 2))
        _match(db, t[2], t[0], NOW - timedelta(days=5), corners=(4, 6))
        _match(db, t[3], t[4], NOW - timedelta(days=5), corners=(5, 5))
        view = club_board.numbers(db, t[0])
        corners = next(r for r in view["rows"] if r["stat"] == "corners")
        assert corners["games"] == 2 and corners["for"] == 7 and corners["against"] == 3
        assert corners["league_avg"] == 5 and corners["form"] == [8, 6]
        home = next(r for r in club_board.numbers(db, t[0], venue="home")["rows"] if r["stat"] == "corners")
        assert home["games"] == 1 and home["for"] == 8


def test_overview_games_header_and_squad(session_factory):
    with session_factory() as db:
        t = _teams(db)
        done = _match(db, t[0], t[1], NOW - timedelta(days=4), goals=(3, 1))
        _match(db, t[2], t[0], NOW + timedelta(days=1), status="scheduled")
        db.add(PlayerMatchStat(match_id=done.id, player_id=7, kickoff=done.kickoff_utc, league="EPL", side="home",
                               team_api_id=100, name="Saka", position="F", starter=True, minutes=90, goals=2,
                               shots=4))  # fmt: skip
        db.commit()
        team = db.get(Team, t[0].id)
        head = club_board.header(db, team, NOW)
        assert head["league"] == "EPL" and head["position"] == 1 and head["country"] == "Inglaterra"
        view = club_board.overview(db, team, NOW)
        assert view["form"][-1]["score"] == "3-1" and view["upcoming"][0]["rest_days"] == 5
        assert view["upcoming"][0]["opponent"] == "T2" and not view["upcoming"][0]["home"]
        games = club_board.games(db, team, NOW)
        assert games["games"][0]["goals"] == [3, 1] and games["games"][0]["corners"] == [6, 2]
        squad = club_board.squad(db, team, NOW)
        assert squad["players"][0]["name"] == "Saka" and squad["players"][0]["goals"] == 2


def test_patterns_minutes_first_goal_comeback_and_cancelled_goal(session_factory):
    from intellisports.models import MatchEventHistory

    with session_factory() as db:
        t = _teams(db)
        comeback = _match(db, t[0], t[1], NOW - timedelta(days=9), goals=(2, 1))
        lost_lead = _match(db, t[2], t[0], NOW - timedelta(days=5), goals=(1, 1))
        broken = _match(db, t[0], t[3], NOW - timedelta(days=2), goals=(1, 0))
        db.add_all([
            MatchEventHistory(match_id=comeback.id, minute=10, extra=0, side="away", type="Goal", detail="Normal Goal"),
            MatchEventHistory(match_id=comeback.id, minute=50, extra=0, side="home", type="Goal", detail="Penalty"),
            MatchEventHistory(match_id=comeback.id, minute=88, extra=0, side="home", type="Goal", detail="Normal Goal"),
            MatchEventHistory(match_id=comeback.id, minute=70, extra=0, side="home", type="Goal",
                              detail="Missed Penalty"),
            MatchEventHistory(match_id=lost_lead.id, minute=45, extra=2, side="away", type="Goal",
                              detail="Normal Goal"),
            MatchEventHistory(match_id=lost_lead.id, minute=80, extra=0, side="home", type="Goal", detail="Own Goal"),
            # Eventos com um gol a mais que o placar (anulado pelo VAR): o jogo fica de fora dos padrões.
            MatchEventHistory(match_id=broken.id, minute=5, extra=0, side="home", type="Goal", detail="Normal Goal"),
            MatchEventHistory(match_id=broken.id, minute=6, extra=0, side="home", type="Goal", detail="Normal Goal"),
        ])  # fmt: skip
        db.commit()
        view = club_board.patterns(db, db.get(Team, t[0].id), NOW)
        assert view["games"] == 3 and view["with_events"] == 2
        minutes = {b["label"]: b for b in view["minutes"]}
        assert minutes["1–15"]["against"] == 1 and minutes["46–60"]["for"] == 1 and minutes["76–90+"]["for"] == 1
        assert minutes["31–45+"]["for"] == 1 and minutes["76–90+"]["against"] == 1  # 45+2 é do 1º tempo
        assert view["first_goal"]["conceded"] == [1, 0, 0] and view["first_goal"]["scored"] == [0, 1, 0]
        assert view["comebacks"] == 1 and view["led_not_won"] == 1
        assert view["halves"]["first"] == {"for": 1, "against": 1, "games": 2}
