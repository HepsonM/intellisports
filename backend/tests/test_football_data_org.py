from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from intellisports.models import DataImport, Match, Team, TeamAlias
from intellisports.services import football_data_org as fdorg
from intellisports.services import team_matching as tm
from intellisports.services.http import HttpNetworkError, HttpResponse
from intellisports.services.leagues import LEAGUES

EPL = LEAGUES["EPL"]
BRA = LEAGUES["BRASILEIRAO"]
SEASON = "2026/27"


def _api_match(
    match_id: int,
    when: str,
    home: tuple[int, str],
    away: tuple[int, str],
    status: str = "FINISHED",
    score: tuple[int, int] | None = None,
) -> dict[str, object]:
    full = {"home": score[0], "away": score[1]} if score else {"home": None, "away": None}
    return {
        "id": match_id,
        "utcDate": when,
        "status": status,
        "matchday": 1,
        "homeTeam": {"id": home[0], "name": home[1]},
        "awayTeam": {"id": away[0], "name": away[1]},
        "score": {"fullTime": full, "halfTime": {"home": None, "away": None}},
    }


ARS, COV, CHE, EVE = (57, "Arsenal FC"), (1076, "Coventry City FC"), (61, "Chelsea FC"), (62, "Everton FC")


def _body(*matches: dict[str, object], season: str = "2026") -> dict[str, object]:
    return {"filters": {"season": season}, "matches": list(matches)}


FINISHED = [
    _api_match(1, "2026-08-21T19:00:00Z", ARS, COV, score=(3, 0)),
    _api_match(2, "2026-08-22T14:00:00Z", CHE, EVE, score=(1, 1)),
    _api_match(3, "2026-08-29T14:00:00Z", COV, CHE, score=(2, 1)),
    _api_match(4, "2026-08-29T16:30:00Z", EVE, ARS, score=(0, 2)),
]


def _uk(db, name: str) -> int:
    return db.scalar(select(Team.id).where(Team.country == "England", Team.name == name))


@pytest.fixture
def history(session_factory):
    """Os mesmos 4 jogos, como o football-data.co.uk os grava (nomes curtos)."""
    with session_factory() as db:
        for name in ("Arsenal", "Coventry", "Chelsea", "Everton", "Brighton"):
            db.add(Team(country="England", name=name))
        db.flush()
        for when, home, away, hg, ag in (
            ("2026-08-21T19:00:00", "Arsenal", "Coventry", 3, 0),
            ("2026-08-22T14:00:00", "Chelsea", "Everton", 1, 1),
            ("2026-08-29T14:00:00", "Coventry", "Chelsea", 2, 1),
            ("2026-08-29T16:30:00", "Everton", "Arsenal", 0, 2),
        ):
            db.add(
                Match(
                    league="EPL",
                    season=SEASON,
                    kickoff_utc=datetime.fromisoformat(when).replace(tzinfo=UTC),
                    kickoff_has_time=True,
                    home_team_id=_uk(db, home),
                    away_team_id=_uk(db, away),
                    status="finished",
                    home_goals=hg,
                    away_goals=ag,
                    home_shots=10,
                    source="football_data_co_uk",
                )
            )
        db.commit()
    return session_factory


# --- leitura --------------------------------------------------------------------------------------------------------


def test_parse_matches_maps_status_and_skips_incomplete():
    body = _body(
        FINISHED[0],
        _api_match(5, "2026-12-01T20:00:00Z", ARS, CHE, status="TIMED"),
        _api_match(6, "2026-12-02T20:00:00Z", ARS, EVE, status="WEIRD"),
        {"id": 7, "utcDate": "2026-12-03T20:00:00Z", "status": "SCHEDULED", "homeTeam": {"id": None}},
    )
    fixtures = fdorg.parse_matches(body)
    assert [(f.id, f.status) for f in fixtures] == [(1, "finished"), (5, "scheduled")]
    assert fixtures[0].kickoff_utc == datetime(2026, 8, 21, 19, tzinfo=UTC)
    assert (fixtures[0].home_goals, fixtures[1].home_goals) == (3, None)


def test_parse_matches_rejects_unexpected_format():
    with pytest.raises(fdorg.FootballDataOrgError):
        fdorg.parse_matches({"message": "erro"})


def test_season_label():
    assert fdorg.season_label(EPL, _body()) == "2026/27"
    assert fdorg.season_label(BRA, _body()) == "2026"
    with pytest.raises(fdorg.FootballDataOrgError):
        fdorg.season_label(EPL, {"filters": {}})


# --- pareamento -----------------------------------------------------------------------------------------------------


def test_pairing_uses_score_and_date():
    known = [
        tm.KnownMatch(datetime(2026, 8, 21, 19, tzinfo=UTC), 1, 2, (3, 0)),
        tm.KnownMatch(datetime(2026, 8, 22, 14, tzinfo=UTC), 3, 4, (1, 1)),
        tm.KnownMatch(datetime(2026, 8, 29, 14, tzinfo=UTC), 2, 3, (2, 1)),
        tm.KnownMatch(datetime(2026, 8, 29, 16, 30, tzinfo=UTC), 4, 1, (0, 2)),
    ]
    games = fdorg.source_games(fdorg.parse_matches(_body(*FINISHED)))
    mapping = tm.vote_by_games(games, known, fdorg.VOTE_WINDOW, use_score=True)
    assert mapping == {57: 1, 1076: 2, 61: 3, 62: 4}


# --- gravação -------------------------------------------------------------------------------------------------------


def test_store_fixtures_links_history_and_adds_future(history):
    body = _body(
        *FINISHED,
        _api_match(10, "2026-12-01T20:00:00Z", ARS, CHE, status="TIMED"),
        _api_match(11, "2026-12-02T20:00:00Z", (999, "Mystery Town FC"), ARS, status="TIMED"),
    )
    with history() as db:
        summary = fdorg.store_fixtures(db, EPL, SEASON, fdorg.parse_matches(body), b"{}")
        assert (summary.fixtures, summary.created, summary.updated) == (5, 1, 4)
        assert summary.unmatched_teams == ("Mystery Town FC",)

        aliases = {a.alias: a.team_id for a in db.scalars(select(TeamAlias))}
        assert aliases["Arsenal FC"] == _uk(db, "Arsenal")
        assert aliases["Coventry City FC"] == _uk(db, "Coventry")

        old = db.scalar(select(Match).where(Match.football_data_org_id == 1))
        # O jogo do histórico mantém a fonte e as estatísticas; só ganha o identificador e a rodada.
        assert (old.source, old.home_shots, old.matchday) == ("football_data_co_uk", 10, 1)
        new = db.scalar(select(Match).where(Match.football_data_org_id == 10))
        assert (new.status, new.source, new.home_goals) == ("scheduled", "football_data_org", None)
        assert db.scalar(select(DataImport).where(DataImport.source == "football_data_org")).skipped_rows == 1


def test_store_fixtures_is_idempotent(history):
    body = _body(*FINISHED, _api_match(10, "2026-12-01T20:00:00Z", ARS, CHE, status="TIMED"))
    with history() as db:
        fdorg.store_fixtures(db, EPL, SEASON, fdorg.parse_matches(body), b"{}")
        again = fdorg.store_fixtures(db, EPL, SEASON, fdorg.parse_matches(body), b"{}")
        assert (again.created, again.updated) == (0, 5)
        assert len(db.scalars(select(Match)).all()) == 5


def test_rescheduled_match_wins_over_cancelled(history):
    body = _body(
        *FINISHED,
        _api_match(21, "2026-12-05T20:00:00Z", ARS, CHE, status="TIMED"),
        _api_match(20, "2026-11-01T20:00:00Z", ARS, CHE, status="CANCELLED"),
    )
    with history() as db:
        fdorg.store_fixtures(db, EPL, SEASON, fdorg.parse_matches(body), b"{}")
        match = db.scalar(
            select(Match).where(Match.home_team_id == _uk(db, "Arsenal"), Match.away_team_id == _uk(db, "Chelsea"))
        )
        assert (match.status, match.football_data_org_id) == ("scheduled", 21)


def test_saved_alias_is_reused_without_history(session_factory):
    with session_factory() as db:
        team = Team(country="England", name="Arsenal")
        other = Team(country="England", name="Chelsea")
        db.add_all([team, other])
        db.flush()
        db.add_all(
            [
                TeamAlias(source="football_data_org", country="England", alias="Arsenal FC", team_id=team.id),
                TeamAlias(source="football_data_org", country="England", alias="Chelsea FC", team_id=other.id),
            ]
        )
        db.commit()
        body = _body(_api_match(30, "2026-12-01T20:00:00Z", ARS, CHE, status="TIMED"))
        summary = fdorg.store_fixtures(db, EPL, SEASON, fdorg.parse_matches(body), b"{}")
        assert (summary.created, summary.unmatched_teams) == (1, ())


# --- requisição -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code"), [(401, "invalid_key"), (403, "invalid_key"), (429, "rate_limited"), (500, "unknown")]
)
def test_fetch_errors_are_translated(status, code):
    with pytest.raises(fdorg.FootballDataOrgError) as error:
        fdorg.fetch_league(EPL, "token", lambda *a, **k: HttpResponse(status, {"message": "texto da fonte"}, {}))
    assert error.value.code == code


def test_fetch_network_error():
    def boom(*args, **kwargs):
        raise HttpNetworkError()

    with pytest.raises(fdorg.FootballDataOrgError) as error:
        fdorg.fetch_league(EPL, "token", boom)
    assert error.value.code == "network"


def test_sync_all_pauses_between_calls(history):
    calls: list[str] = []
    pauses: list[float] = []

    def fake(url, headers):
        calls.append(url)
        assert headers == {"X-Auth-Token": "token"}
        return HttpResponse(200, _body(*FINISHED), {})

    with history() as db:
        result = fdorg.sync_all(db, [EPL, EPL], "token", pauses.append, fake)
    assert len(calls) == 2 and pauses == [fdorg.SECONDS_BETWEEN_CALLS]
    assert result[0].season == SEASON and result[0].updated == 4


# --- API ------------------------------------------------------------------------------------------------------------


def test_fixtures_api_lists_window(client, auth_headers, session_factory):
    now = datetime.now(UTC)
    with session_factory() as db:
        a, b = Team(country="England", name="Arsenal"), Team(country="England", name="Chelsea")
        c = Team(country="England", name="Everton")
        db.add_all([a, b, c])
        db.flush()
        for home, away, when, status in (
            (a, b, now + timedelta(hours=2), "scheduled"),
            (b, a, now + timedelta(days=20), "scheduled"),
            (a, c, now + timedelta(hours=3), "cancelled"),
        ):
            db.add(
                Match(
                    league="EPL",
                    season=SEASON,
                    kickoff_utc=when,
                    kickoff_has_time=True,
                    home_team_id=home.id,
                    away_team_id=away.id,
                    status=status,
                    source="football_data_org",
                )
            )
        db.commit()
    body = client.get("/api/fixtures?days=2", headers=auth_headers).json()
    assert [(f["home"], f["away"]) for f in body["fixtures"]] == [("Arsenal", "Chelsea")]
    assert body["last_sync_at"] is None


def test_fixtures_api_requires_login(client):
    assert client.get("/api/fixtures").status_code == 401
    assert client.post("/api/fixtures/sync").status_code == 401


def test_sync_api_without_token(client, auth_headers):
    response = client.post("/api/fixtures/sync", headers=auth_headers)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "not_configured"


def test_sync_api_respects_interval(client, auth_headers, session_factory):
    with session_factory() as db:
        db.add(
            DataImport(
                source="football_data_org",
                league="EPL",
                season=SEASON,
                file_sha256="0" * 64,
                matches=0,
                quotes=0,
                skipped_rows=0,
            )
        )
        db.commit()
    response = client.post("/api/fixtures/sync", headers=auth_headers)
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "too_soon"
