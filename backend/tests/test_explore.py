"""Menus de competições, clubes e jogadores: leitura da API-Football, cache e números do banco."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import ApiCache, Match, Team, TeamGame
from intellisports.services import explore
from intellisports.services.http import HttpResponse

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


def _response(items):
    return HttpResponse(200, {"response": items, "errors": []}, {"x-ratelimit-requests-remaining": "7000"})


def test_parse_standings_squad_player_and_search():
    standings = [
        {
            "league": {
                "standings": [
                    [
                        {
                            "rank": 1, "team": {"id": 42, "name": "Arsenal"}, "points": 30, "group": "Premier League",
                            "form": "WWDWWLW", "description": "Promotion - Champions League",
                            "all": {"played": 12, "win": 9, "draw": 3, "lose": 0, "goals": {"for": 25, "against": 7}},
                        }
                    ]
                ]
            }
        }
    ]  # fmt: skip
    row = explore.parse_standings(standings)[0]
    assert (row.rank, row.api_team_id, row.points, row.goals_for, row.form) == (1, 42, 30, 25, "DWWLW")

    squad = explore.parse_squad(
        [{"players": [{"id": 7, "name": "B. Saka", "age": 25, "number": 7, "position": "Attacker"}]}]
    )
    assert squad[0].position == "Atacantes" and squad[0].number == 7

    player = explore.parse_player(
        [
            {
                "player": {"id": 7, "name": "B. Saka", "age": 25, "nationality": "England"},
                "statistics": [
                    {
                        "league": {"name": "Premier League"}, "team": {"id": 42, "name": "Arsenal"},
                        "games": {"appearences": 12, "minutes": 1000, "rating": "7.45"},
                        "goals": {"total": 6, "assists": 4}, "shots": {"total": 30, "on": 14},
                    },
                    {"league": {"name": "FA Cup"}, "team": {"id": 42}, "games": {"appearences": 0}},
                ],
            }
        ]
    )  # fmt: skip
    assert player is not None and len(player["competitions"]) == 1  # sem jogos na competição: fora
    c = player["competitions"][0]
    assert (c["goals"], c["assists"], c["shots_on"], c["rating"]) == (6, 4, 14, 7.45)
    assert c["tackles"] == 0  # a fonte omite: zero
    assert explore.parse_player([]) is None
    assert explore.parse_search([{"player": {"id": 7, "name": "B. Saka"}}, {"player": {}}])[0]["id"] == 7


def test_cache_reuses_until_expiry_and_falls_back_when_source_fails(session_factory, settings, monkeypatch):
    monkeypatch.setattr(explore, "load_secret", lambda *a: "chave")
    calls = []

    def fetch(url, headers=None):
        calls.append(url)
        return _response([{"n": len(calls)}])

    with session_factory() as db:
        first = explore.cached(db, settings, "standings", "/standings?league=39&season=2026", NOW, fetch)
        again = explore.cached(
            db, settings, "standings", "/standings?league=39&season=2026", NOW + timedelta(hours=1), fetch
        )
        assert first == again == [{"n": 1}] and len(calls) == 1  # dentro da validade: não gasta cota
        later = NOW + timedelta(hours=4)
        assert explore.cached(db, settings, "standings", "/standings?league=39&season=2026", later, fetch) == [{"n": 2}]

        def broken(url, headers=None):
            return HttpResponse(429, {}, {})

        stale = explore.cached(
            db, settings, "standings", "/standings?league=39&season=2026", later + timedelta(days=1), broken
        )
        assert stale == [{"n": 2}]  # fonte falhou: mostra o último, mesmo vencido
        with pytest.raises(explore.ExploreError):
            explore.cached(db, settings, "squad", "/players/squads?team=1", NOW, broken)
        assert db.get(ApiCache, "squad:/players/squads?team=1") is None
    # fmt: skip


def _match(db, league, season, home, away, days, hg, ag, **extra):
    m = Match(
        league=league, season=season, kickoff_utc=NOW - timedelta(days=days), home_team_id=home.id,
        away_team_id=away.id, status="finished", home_goals=hg, away_goals=ag, home_goals_ht=0, away_goals_ht=0,
        source="x", **extra,
    )  # fmt: skip
    db.add(m)
    return m


def test_club_numbers_from_db_and_team_games(session_factory):
    with session_factory() as db:
        a, b, c = (Team(country="England", name=n) for n in ("Arsenal", "Chelsea", "Spurs"))
        db.add_all([a, b, c])
        db.flush()
        _match(db, "EPL", "2026/27", a, b, 3, 2, 1, home_corners=6, away_corners=4, home_yellow=1, away_yellow=2)
        _match(db, "EPL", "2026/27", c, a, 10, 0, 0, home_corners=3, away_corners=5, home_yellow=0, away_yellow=1)
        db.add(
            TeamGame(
                team_id=a.id, fixture_id=1, kickoff_utc=NOW - timedelta(days=6), is_home=True, goals_for=1,
                goals_against=1, ht_for=0, ht_against=1, competition="Champions League", opponent="Bayern",
                fetched_at=NOW,
            )
        )  # fmt: skip
        db.flush()
        games = explore.recent_games(db, a.id, NOW)
        assert [(g.opponent, g.result, g.home) for g in games] == [
            ("Chelsea", "V", True),
            ("Bayern", "E", True),
            ("Spurs", "E", False),
        ]
        home = explore.side_frequencies(db, a.id, True, NOW)
        assert home["games"] == 2 and home["win"] == 0.5 and home["draw"] == 0.5
        away = explore.side_frequencies(db, a.id, False, NOW)
        assert away["games"] == 1 and away["lose"] == 0.0
        numbers = explore.season_numbers(explore._finished(db, "EPL", "2026/27"))
        assert numbers["games"] == 2 and numbers["goals_per_game"] == 1.5 and numbers["home_win"] == 0.5
        assert numbers["corners_per_game"] is None  # menos de 5 jogos com o dado: não mostra média


def test_team_by_api_learns_code_by_name(session_factory):
    with session_factory() as db:
        a, b = Team(country="England", name="Man United"), Team(country="England", name="Arsenal")
        db.add_all([a, b])
        db.flush()
        _match(db, "EPL", "2026/27", a, b, 3, 1, 0)
        db.flush()
        assert explore.team_by_api(db, 33, "Manchester United", "EPL") is None  # nome diferente: não adivinha
        assert explore.team_by_api(db, 42, "Arsenal", "EPL") is b and b.api_football_id == 42
        assert explore.team_by_api(db, 42, "", None) is b  # depois, pelo código


def test_routes_without_spending_quota(client, auth_headers, session_factory):
    with session_factory() as db:
        a, b = Team(country="Turkey", name="Besiktas"), Team(country="Israel", name="Hapoel")
        db.add_all([a, b])
        db.flush()
        _match(db, "UEL", "2026/27", a, b, 2, 2, 0)
        db.commit()
        team_id = a.id
    listing = client.get("/api/explore/competitions", headers=auth_headers)
    assert listing.status_code == 200
    uel = next(c for c in listing.json() if c["code"] == "UEL")
    assert uel["games_played"] == 1 and uel["api_id"] == 3
    clubs = client.get("/api/explore/clubs", headers=auth_headers).json()
    assert [c["name"] for g in clubs if g["code"] == "UEL" for c in g["clubs"]] == ["Besiktas", "Hapoel"]
    club = client.get(f"/api/explore/clubs/{team_id}", headers=auth_headers).json()
    assert club["recent"][0]["result"] == "V" and club["squad"] == [] and "código" in club["squad_error"]
    assert client.get("/api/explore/search?q=besik", headers=auth_headers).json()[0]["id"] == team_id
    assert client.get("/api/explore/clubs/999999", headers=auth_headers).status_code == 404
    assert client.get("/api/explore/competitions/XYZ", headers=auth_headers).status_code == 404
