"""Histórico dos times de copa: leitura da API-Football, gravação sem futuro e uso na tabela de frequências."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, Team, TeamGame
from intellisports.services import api_football, team_history
from intellisports.services import frequencies as freq

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(hours=8)


def _item(fid, ts, home_id, away_id, ft, ht=(0, 0), goals=None, status="FT", league="Süper Lig"):
    return {
        "fixture": {"id": fid, "timestamp": int(ts.timestamp()), "status": {"short": status}},
        "league": {"name": league},
        "teams": {"home": {"id": home_id, "name": f"T{home_id}"}, "away": {"id": away_id, "name": f"T{away_id}"}},
        "goals": {"home": (goals or ft)[0], "away": (goals or ft)[1]},
        "score": {"fulltime": {"home": ft[0], "away": ft[1]}, "halftime": {"home": ht[0], "away": ht[1]}},
    }


def test_parse_games_from_team_point_of_view_and_90_minutes():
    items = [
        _item(1, NOW - timedelta(days=3), 10, 20, (2, 1), ht=(1, 0)),
        _item(2, NOW - timedelta(days=7), 30, 10, (1, 1), goals=(1, 2), status="AET"),  # prorrogação: vale o 1 a 1
        _item(3, NOW + timedelta(days=2), 10, 40, (0, 0), status="NS"),  # não encerrado: fora
    ]
    games = team_history.parse_games(items, 10)
    assert [g.fixture_id for g in games] == [1, 2]
    home, away = games
    assert (home.is_home, home.goals_for, home.goals_against, home.ht_for, home.ht_against) == (True, 2, 1, 1, 0)
    assert (away.is_home, away.goals_for, away.goals_against) == (False, 1, 1)
    assert away.opponent == "T30" and home.competition == "Süper Lig"


def test_learn_ids_and_candidates(session_factory):
    with session_factory() as db:
        a, b = Team(country="Turkey", name="Besiktas"), Team(country="Israel", name="Hapoel")
        db.add_all([a, b])
        db.flush()
        m = Match(
            league="UEL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=a.id,
            away_team_id=b.id,
            status="scheduled",
            api_football_id=999,
            source="api_football",
        )
        db.add(m)
        db.flush()
        state = api_football.FixtureState(
            fixture_id=999, league_id=3, kickoff_utc=KICKOFF, status="NS", minute=0, extra=None,
            home="Besiktas", away="Hapoel", home_goals=0, away_goals=0, home_id=549, away_id=4195,
        )  # fmt: skip
        team_history.learn_ids(db, state)
        assert (a.api_football_id, b.api_football_id) == (549, 4195)
        assert {t.id for t in team_history.candidates(db, NOW)} == {a.id, b.id}
        # Buscado há pouco: não busca de novo.
        a.history_fetched_at = NOW - timedelta(hours=2)
        assert {t.id for t in team_history.candidates(db, NOW)} == {b.id}


def test_store_skips_future_and_duplicates(session_factory):
    with session_factory() as db:
        t = Team(country="Turkey", name="Besiktas", api_football_id=549)
        db.add(t)
        db.flush()
        games = team_history.parse_games(
            [_item(1, NOW - timedelta(days=3), 549, 2, (2, 0)), _item(2, NOW + timedelta(hours=1), 549, 3, (1, 0))],
            549,
        )
        assert team_history.store(db, t, games, NOW) == 1  # o jogo depois da busca não entra
        assert team_history.store(db, t, games, NOW) == 0
        assert t.history_fetched_at == NOW


def test_frequencies_fill_with_team_games_without_double_counting(session_factory):
    with session_factory() as db:
        a, rival = Team(country="Turkey", name="Besiktas"), Team(country="Turkey", name="Rival")
        db.add_all([a, rival])
        db.flush()
        # 2 jogos em casa no banco (Liga Europa); um deles também veio da API-Football (mesmo fixture).
        for i, fid in enumerate((501, 502)):
            db.add(
                Match(
                    league="UEL", season=f"202{5 + i}/2{6 + i}", kickoff_utc=KICKOFF - timedelta(days=14 * (i + 1)),
                    home_team_id=a.id, away_team_id=rival.id, status="finished", home_goals=0, away_goals=0,
                    home_goals_ht=0, away_goals_ht=0, api_football_id=fid, source="api_football",
                )
            )  # fmt: skip
        rows = [(501, 14, True, 0, 0)]  # repetido do banco: não conta duas vezes
        rows += [(600 + i, 3 + 7 * i, True, 3, 1) for i in range(12)]  # jogos da liga turca em casa
        rows += [(700, 5, False, 0, 4)]  # fora: não entra na amostra em casa
        rows += [(800, -1, True, 5, 0)]  # depois do apito de hoje: nunca entra
        for fid, days, home, gf, ga in rows:
            db.add(
                TeamGame(
                    team_id=a.id, fixture_id=fid, kickoff_utc=KICKOFF - timedelta(days=days), is_home=home,
                    goals_for=gf, goals_against=ga, ht_for=1, ht_against=0, competition="Süper Lig",
                    opponent="X", fetched_at=NOW,
                )
            )  # fmt: skip
        db.flush()
        games = freq._recent(db, a.id, True, KICKOFF)
        assert len(games) == 10
        assert sum(1 for g in games if isinstance(g, Match)) == 2  # os 2 do banco ficam (são dos mais recentes)
        assert all(g.kickoff_utc.replace(tzinfo=UTC) < KICKOFF for g in games)
        extra = [g for g in games if isinstance(g, freq.PastGame)]
        assert all((g.home_goals, g.away_goals) == (3, 1) for g in extra)
        # Fora: o visitante de hoje marcou 4 fora; do ponto de vista do jogo passado, o visitante venceu 4 a 0.
        away = freq._recent(db, a.id, False, KICKOFF)
        assert len(away) == 1 and (away[0].home_goals, away[0].away_goals) == (4, 0)
