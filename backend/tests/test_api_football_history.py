"""Histórico da API-Football: lista, estatísticas (ausente = 0), pareamento, só campos vazios, cache e piso."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import Match, SourceQuota, Team
from intellisports.services import api_football_history as h
from intellisports.services.http import HttpResponse

T0 = datetime(2019, 5, 4, 19, 0, tzinfo=UTC)


def _listed(fid, ts, home, away, score, referee="Anderson Daronco, Brazil", status="FT"):
    return {
        "fixture": {"id": fid, "date": ts.isoformat(), "referee": referee, "status": {"short": status}},
        "teams": {"home": {"id": home, "name": f"T{home}"}, "away": {"id": away, "name": f"T{away}"}},
        "goals": {"home": score[0], "away": score[1]},
    }


def _stats(fid, home_stats, away_stats, events=()):
    def block(team_id, stats):
        return {"team": {"id": team_id}, "statistics": [{"type": k, "value": v} for k, v in stats.items()]}

    return {
        "fixture": {"id": fid, "date": T0.isoformat(), "status": {"short": "FT", "elapsed": 90}},
        "teams": {"home": {"id": 1, "name": "T1"}, "away": {"id": 2, "name": "T2"}},
        "goals": {"home": 1, "away": 0},
        "statistics": [block(1, home_stats), block(2, away_stats)] if home_stats or away_stats else [],
        "events": list(events),
    }


def test_parse_list_keeps_finished_and_cleans_referee():
    games = h.parse_list(
        [
            _listed(10, T0, 1, 2, (2, 1)),
            _listed(11, T0, 3, 4, (None, None), status="NS"),
            _listed(12, T0, 5, 6, (0, 0), ""),
        ]
    )
    assert [g.fixture_id for g in games] == [10, 12]
    assert games[0].referee == "Anderson Daronco" and games[0].score == (2, 1) and games[1].referee is None


def test_stats_missing_field_is_zero_and_events_only_give_cards():
    full = h.stats_from_item(_stats(1, {"Corner Kicks": 7, "Fouls": 14, "Yellow Cards": 3}, {"Fouls": 11}))
    assert full["home_corners"] == 7 and full["away_corners"] == 0 and full["away_yellow"] == 0
    assert "home_red" not in full and "home_xg" not in full  # ausente nos dois e sem eventos: não mediu
    assert "home_fouls" in full and full["away_fouls"] == 11
    events = [
        {"time": {"elapsed": 30}, "team": {"id": 1}, "type": "Card", "detail": "Yellow Card", "player": {"name": "a"}},
        {"time": {"elapsed": 60}, "team": {"id": 2}, "type": "Card", "detail": "Red Card", "player": {"name": "b"}},
    ]
    old = h.stats_from_item(_stats(2, {}, {}, events))
    assert old == {"home_yellow": 1, "home_red": 0, "away_yellow": 0, "away_red": 1}
    assert h.stats_from_item(_stats(3, {}, {})) == {}  # nada: não inventa zero
    goal = {
        "time": {"elapsed": 10},
        "team": {"id": 1},
        "type": "Goal",
        "detail": "Normal Goal",
        "player": {"name": "c"},
    }
    assert h.stats_from_item(_stats(4, {}, {}, [goal])) == {}  # eventos sem cartões (2012–2014): não é jogo limpo
    no_fouls = h.stats_from_item(_stats(5, {"Corner Kicks": 3}, {"Corner Kicks": 2}, [goal]))
    assert "home_fouls" not in no_fouls and no_fouls["home_yellow"] == 0  # cartões pelos eventos


def test_fill_empty_never_overwrites():
    m = Match(home_corners=5, home_yellow=None)
    assert h.fill_empty(m, {"home_corners": 9, "home_yellow": 2}) == 1
    assert m.home_corners == 5 and m.home_yellow == 2


def test_import_season_links_by_games_and_fills(session_factory, tmp_path):
    with session_factory() as db:
        teams = [Team(country="Brazil", name=n) for n in ("Flamengo", "Palmeiras", "Santos", "Gremio")]
        db.add_all(teams)
        db.flush()
        pairs = [(0, 1, (2, 1)), (2, 3, (0, 0)), (1, 2, (1, 1)), (3, 0, (3, 2)), (0, 2, (1, 0)), (1, 3, (2, 2))]
        api_items, matches = [], []
        for i, (a, b, score) in enumerate(pairs):
            # O banco guarda o horário de Londres arredondado; a API, o horário real: até horas de diferença.
            kickoff = T0 + timedelta(days=7 * i)
            m = Match(
                league="BRASILEIRAO", season="2019", kickoff_utc=kickoff - timedelta(hours=3),
                home_team_id=teams[a].id, away_team_id=teams[b].id, status="finished", source="football_data_co_uk",
                home_goals=score[0], away_goals=score[1],
            )  # fmt: skip
            matches.append(m)
            api_items.append(_listed(100 + i, kickoff, 10 + a, 10 + b, score))
        db.add_all(matches)
        db.commit()

        calls: list[str] = []

        def fetch(url, headers):
            calls.append(url)
            if "ids=" in url:
                ids = [int(x) for x in url.split("ids=")[1].split("-")]
                body = [_stats(fid, {"Corner Kicks": 4, "Yellow Cards": 2}, {"Corner Kicks": 6}) for fid in ids]
            else:
                body = api_items
            return HttpResponse(200, {"response": body}, {"x-ratelimit-requests-remaining": "7000"})

        api = h.CachedApi(db, "k", tmp_path, fetch=fetch)
        report = h.import_season(db, api, "BRASILEIRAO", "2019")
        assert (report.listed, report.linked, report.referees, report.stats_games) == (6, 6, 6, 6)
        m = db.get(Match, matches[0].id)
        assert m.referee == "Anderson Daronco" and m.home_corners == 4 and m.away_corners == 6 and m.away_yellow == 0
        assert m.api_football_id == 100 and db.get(Team, teams[0].id).api_football_id == 10
        assert len(calls) == 2  # uma lista e um lote de estatísticas
        h.import_season(db, h.CachedApi(db, "k", tmp_path, fetch=fetch), "BRASILEIRAO", "2019")
        assert len(calls) == 2  # tudo do cache em disco


def test_quota_floor_stops_before_calling(session_factory, tmp_path):
    with session_factory() as db:
        db.add(SourceQuota(source="api_football", remaining=2400, limit_day=7500, updated_at=datetime.now(UTC)))
        db.commit()

        def fetch(url, headers):
            raise AssertionError("não devia chamar")

        with pytest.raises(h.QuotaFloorReachedError):
            h.CachedApi(db, "k", tmp_path, fetch=fetch).get("/fixtures?league=71&season=2019")


def test_import_events_uses_cache_then_fetches_rest_and_marks_done(session_factory, tmp_path):
    from intellisports.models import MatchEventHistory

    goal = {"time": {"elapsed": 81, "extra": None}, "team": {"id": 1}, "type": "Goal", "detail": "Normal Goal",
            "player": {"name": "Gol"}}  # fmt: skip
    with session_factory() as db:
        teams = [Team(country="Italy", name=n) for n in ("A", "B", "C", "D")]
        db.add_all(teams)
        db.flush()
        matches = [
            Match(
                league="SERIE_A", season="2019/20", kickoff_utc=T0 + timedelta(days=7 * i), home_team_id=teams[0].id,
                away_team_id=teams[i + 1].id, status="finished", source="football_data_co_uk",
                home_goals=1, away_goals=0,
                api_football_id=500 + i,
            )
            for i in range(3)
        ]  # fmt: skip
        db.add_all(matches)
        db.commit()
        calls: list[str] = []

        def fetch(url, headers):
            calls.append(url)
            ids = [int(x) for x in url.split("ids=")[1].split("-")]
            body = [
                _stats(fid, {"Corner Kicks": 4, "expected_goals": "1.3"}, {"Corner Kicks": 2}, [goal]) for fid in ids
            ]
            return HttpResponse(200, {"response": body}, {"x-ratelimit-requests-remaining": "7000"})

        api = h.CachedApi(db, "k", tmp_path, fetch=fetch)
        api.get("/fixtures?ids=500")  # um lote antigo já no cache (como o do Brasileirão)
        assert len(calls) == 1
        games, events = h.import_events(db, api, "SERIE_A", "2019/20", h.cached_items(tmp_path))
        assert (games, events) == (3, 3) and len(calls) == 2  # o 500 veio do cache; 501 e 502 num lote só
        assert "ids=501-502" in calls[1]
        rows = db.query(MatchEventHistory).filter(MatchEventHistory.match_id == matches[0].id).all()
        assert [(r.minute, r.side, r.type) for r in rows] == [(81, "home", "Goal")]
        assert all(db.get(Match, m.id).history_events_at is not None for m in matches)
        assert db.get(Match, matches[0].id).home_corners == 4  # campo vazio preenchido
        assert h.import_events(db, api, "SERIE_A", "2019/20", h.cached_items(tmp_path)) == (0, 0)
        assert len(calls) == 2
