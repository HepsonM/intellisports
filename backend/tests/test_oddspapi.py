from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from intellisports.models import Match, OddsQuote, Team
from intellisports.services import oddspapi as op
from intellisports.services.http import HttpResponse
from intellisports.services.leagues import LEAGUES

EPL = LEAGUES["EPL"]
KICKOFF = datetime(2026, 2, 7, 15, tzinfo=UTC)

MARKETS = [
    {
        "marketId": 101,
        "sportId": 10,
        "marketName": "Full Time Result",
        "period": "fulltime",
        "handicap": 0,
        "outcomes": [],
    },
    *(
        {
            "marketId": mid,
            "sportId": 10,
            "marketName": "Asian Handicap",
            "period": "fulltime",
            "handicap": h,
            "outcomes": [{"outcomeId": mid, "outcomeName": "1"}, {"outcomeId": mid + 1, "outcomeName": "2"}],
        }
        for mid, h in ((1068, -0.5), (1070, -0.25), (1072, 0.0))
    ),
    {
        "marketId": 2000,
        "sportId": 10,
        "marketName": "Asian Handicap",
        "period": "firsthalf",
        "handicap": 0.0,
        "outcomes": [{"outcomeId": 2000, "outcomeName": "1"}, {"outcomeId": 2001, "outcomeName": "2"}],
    },
    {"marketId": 9, "sportId": 11, "marketName": "Asian Handicap", "period": "fulltime", "handicap": 0, "outcomes": []},
]
AH = op.ah_lines(MARKETS)


def _iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _series(*points: tuple[timedelta, float], active: bool = True) -> dict[str, object]:
    """Preços em instantes relativos ao horário marcado (negativo = antes do jogo)."""
    return {"players": {"0": [{"createdAt": _iso(KICKOFF + d), "price": p, "active": active} for d, p in points]}}


def _history(markets: dict[str, dict[str, dict[str, object]]]) -> dict[str, object]:
    return {
        "fixtureId": "id1",
        "bookmakers": {
            "pinnacle": {"markets": {mid: {"outcomes": outcomes} for mid, outcomes in markets.items()}},
        },
    }


FRESH = timedelta(minutes=-30)
FULL = {
    "101": {
        "101": _series((timedelta(hours=-5), 1.9), (FRESH, 2.0), (timedelta(seconds=8), 2.6)),
        "102": _series((FRESH, 3.5), (timedelta(seconds=8), 3.1)),
        "103": _series((FRESH, 4.0), (timedelta(seconds=8), 3.0)),
    },
    "1010": {"1010": _series((FRESH, 1.9)), "1011": _series((FRESH, 1.95))},
    "1068": {"1068": _series((FRESH, 2.02)), "1069": _series((FRESH, 1.88))},
    "1070": {"1070": _series((FRESH, 1.75)), "1071": _series((FRESH, 2.15))},
    "1072": {"1072": _series((FRESH, 1.5)), "1073": _series((FRESH, 2.6))},
}


# --- leitura --------------------------------------------------------------------------------------------------------


def test_ah_lines_only_full_time_soccer():
    assert set(AH) == {"1068", "1070", "1072"}
    assert AH["1068"] == op.AhLine(-0.5, "1068", "1069")


def test_parse_fixtures_keeps_scheduled_and_true_start():
    body = [
        {
            "fixtureId": "id1",
            "startTime": "2026-01-17T15:00:00.000Z",
            "trueStartTime": "2026-01-17T15:01:08.965Z",
            "statusId": 2,
            "participant1Id": 1,
            "participant1Name": "Liverpool FC",
            "participant2Id": 2,
            "participant2Name": "Burnley FC",
        },
        {"fixtureId": "id2", "startTime": "2026-01-18T15:00:00.000Z"},
    ]
    (fixture,) = op.parse_fixtures(body)
    assert fixture.scheduled_utc == datetime(2026, 1, 17, 15, tzinfo=UTC)
    assert fixture.kickoff_utc > fixture.scheduled_utc
    with pytest.raises(op.OddsPapiError):
        op.parse_fixtures({"error": {}})


# --- fechamento -----------------------------------------------------------------------------------------------------


def _by_market(quotes):
    return {(q.market, q.line, q.selection): q.price for q in quotes}


def test_closing_ignores_live_prices_after_scheduled_time():
    """A Pinnacle abre o mercado ao vivo no horário marcado, antes do apito real (visto em Liverpool × Burnley)."""
    quotes = _by_market(op.closing_quotes(_history(FULL), KICKOFF, AH))
    assert (quotes[("1x2", 0.0, "home")], quotes[("1x2", 0.0, "draw")], quotes[("1x2", 0.0, "away")]) == (2.0, 3.5, 4.0)
    assert quotes[("ou", 2.5, "over")] == 1.9


def test_main_asian_line_is_the_most_balanced():
    quotes = _by_market(op.closing_quotes(_history(FULL), KICKOFF, AH))
    assert {k for k in quotes if k[0] == "ah"} == {("ah", -0.5, "home"), ("ah", -0.5, "away")}


def test_stale_series_is_not_a_closing():
    """A coleta da fonte parou dias antes: o último preço não é fechamento."""
    stale = timedelta(days=-6)
    markets = {"101": {oid: _series((stale, 2.5)) for oid in ("101", "102", "103")}}
    assert op.closing_quotes(_history(markets), KICKOFF, AH) == []


def test_incomplete_or_suspended_market_is_dropped():
    incomplete = {"101": {"101": _series((FRESH, 2.0)), "102": _series((FRESH, 3.5))}}
    assert op.closing_quotes(_history(incomplete), KICKOFF, AH) == []
    suspended = {"1010": {"1010": _series((FRESH, 1.9), active=False), "1011": _series((FRESH, 1.95))}}
    assert op.closing_quotes(_history(suspended), KICKOFF, AH) == []


def test_keep_markets_drops_unused_markets():
    body = _history({**FULL, "999": {"1": _series((FRESH, 2.0))}})
    kept = op.keep_markets(body, AH)
    assert set(kept["bookmakers"]["pinnacle"]["markets"]) == {"101", "1010", "1068", "1070", "1072"}


# --- cota, erros e cache --------------------------------------------------------------------------------------------


def _account(used: int, limit: int = 250):
    return lambda *a, **k: HttpResponse(
        200, {"api_key": "x", "subscriptions": [{"request_count": used, "request_limit": limit, "is_active": True}]}
    )


def test_quota_reserve_blocks_paid_calls():
    assert op.ensure_quota("k", 6, _account(100)) == (100, 250)
    with pytest.raises(op.OddsPapiError) as error:
        op.ensure_quota("k", 6, _account(200))
    assert error.value.code == "quota_reserve"


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (404, {"error": {"code": "NOT_FOUND"}}, "not_found"),
        (429, {"error": {"code": "REQUEST_LIMIT_EXCEEDED"}}, "quota_exhausted"),
        (429, {"error": {"code": "RATE_LIMITED"}}, "rate_limited"),
        (401, {"error": {"code": "INVALID_API_KEY"}}, "invalid_key"),
    ],
)
def test_call_errors(status, body, code):
    with pytest.raises(op.OddsPapiError) as error:
        op.call("fixtures", "k", lambda *a, **k: HttpResponse(status, body))
    assert error.value.code == code


def test_cache_roundtrip(tmp_path):
    cache = op.HistoryCache(tmp_path)
    assert cache.get("id1") is False
    cache.put("id1", {"fixtureId": "id1"})
    cache.put("id2", None)
    assert cache.get("id1") == {"fixtureId": "id1"} and cache.get("id2") is None


# --- importação de ponta a ponta -----------------------------------------------------------------------------------


ROUNDS = [(("Arsenal", "Chelsea"), ("Everton", "Fulham")), (("Chelsea", "Everton"), ("Fulham", "Arsenal"))]
PAPI_NAMES = {"Arsenal": "Arsenal FC", "Chelsea": "Chelsea FC", "Everton": "Everton FC", "Fulham": "Fulham FC"}
PAPI_IDS = {"Arsenal": 1, "Chelsea": 2, "Everton": 3, "Fulham": 4}


@pytest.fixture
def season(session_factory):
    """Dois sábados com dois jogos simultâneos cada: o pareamento só tem o horário como evidência."""
    with session_factory() as db:
        teams = {name: Team(country="England", name=name) for name in PAPI_NAMES}
        db.add_all(teams.values())
        db.flush()
        for week, games in enumerate(ROUNDS):
            for home, away in games:
                db.add(
                    Match(
                        league="EPL",
                        season="2025/26",
                        kickoff_utc=KICKOFF + timedelta(days=7 * week),
                        kickoff_has_time=True,
                        home_team_id=teams[home].id,
                        away_team_id=teams[away].id,
                        status="finished",
                        home_goals=1,
                        away_goals=0,
                        source="football_data_co_uk",
                    )
                )
        db.commit()
    return session_factory


def _papi_fixtures():
    fixtures = []
    for week, games in enumerate(ROUNDS):
        for home, away in games:
            fixtures.append(
                {
                    "fixtureId": f"id-{home}-{away}",
                    "startTime": _iso(KICKOFF + timedelta(days=7 * week)),
                    "statusId": 2,
                    "participant1Id": PAPI_IDS[home],
                    "participant1Name": PAPI_NAMES[home],
                    "participant2Id": PAPI_IDS[away],
                    "participant2Name": PAPI_NAMES[away],
                }
            )
    return fixtures


def _fake_api(calls):
    def fetch(url, timeout=None):
        calls.append(url.split("?")[0].rsplit("/", 1)[-1])
        if "/fixtures?" in url:
            return HttpResponse(200, _papi_fixtures())
        if "Fulham" in url:  # um jogo sem histórico na fonte
            return HttpResponse(404, {"error": {"code": "NOT_FOUND"}})
        # Mesmo corpo para todos os jogos: os preços são relativos ao primeiro sábado, então só ele tem fechamento.
        return HttpResponse(200, _history(FULL))

    return fetch


def test_import_league_end_to_end(season, tmp_path):
    calls, pauses = [], []
    cache = op.HistoryCache(tmp_path)
    now = KICKOFF + timedelta(days=30)
    with season() as db:
        ticks = iter(range(0, 1000, 2))  # cada leitura do relógio avança 2 s: a resposta "demora" 2 s
        summary = op.import_league(
            db, EPL, "k", cache, AH, pauses.append, now, _fake_api(calls), clock=lambda: float(next(ticks))
        )
        assert (summary.fixtures, summary.linked, summary.unlinked_fixtures) == (4, 4, 0)
        assert (summary.downloaded, summary.without_history) == (4, 2)
        assert summary.with_closing == {"1x2": 1, "ou": 1, "ah": 1}
        # A espera desconta o tempo de resposta: 5,5 s antes da primeira chamada, depois só o que falta dos 5,5 s.
        full = op.SECONDS_BETWEEN_HISTORY_CALLS
        assert calls.count("historical-odds") == 4 and pauses == [full, full - 2, full - 2, full - 2]

        arsenal_chelsea = db.scalar(
            select(Match)
            .join(Team, Team.id == Match.home_team_id)
            .where(Team.name == "Arsenal", Match.season == "2025/26")
        )
        quotes = db.scalars(select(OddsQuote).where(OddsQuote.match_id == arsenal_chelsea.id)).all()
        assert {(q.source, q.bookmaker, q.phase) for q in quotes} == {("oddspapi", "pinnacle", "closing")}
        assert len(quotes) == 3 + 2 + 2

    # Segunda rodada: tudo do cache, nenhuma chamada de histórico e nenhuma duplicata.
    calls.clear()
    with season() as db:
        again = op.import_league(db, EPL, "k", cache, AH, pauses.append, now, _fake_api(calls))
        assert (again.downloaded, again.cached) == (0, 4) and "historical-odds" not in calls
        assert len(db.scalars(select(OddsQuote).where(OddsQuote.source == "oddspapi")).all()) == 7


def test_import_respects_download_limit(season, tmp_path):
    calls = []
    with season() as db:
        summary = op.import_league(
            db,
            EPL,
            "k",
            op.HistoryCache(tmp_path),
            AH,
            lambda _: None,
            KICKOFF + timedelta(days=30),
            _fake_api(calls),
            limit=1,
        )
    assert summary.downloaded == 1 and calls.count("historical-odds") == 1


# --- novas tentativas no histórico ---------------------------------------------------------------------------------


def test_history_retries_when_rate_limited():
    responses = [
        HttpResponse(429, {"error": {"code": "RATE_LIMITED", "retryMs": 3200}}),
        HttpResponse(200, {"fixtureId": "id1", "bookmakers": {}}),
    ]
    pauses = []
    body = op.fetch_history("k", "id1", pauses.append, lambda *a, **k: responses.pop(0))
    assert body["fixtureId"] == "id1" and pauses == [3.2]


def test_history_gives_up_and_never_retries_quota_or_not_found():
    pauses = []
    always_limited = lambda *a, **k: HttpResponse(429, {"error": {"code": "RATE_LIMITED"}})  # noqa: E731
    with pytest.raises(op.OddsPapiError) as error:
        op.fetch_history("k", "id1", pauses.append, always_limited)
    assert error.value.code == "rate_limited" and len(pauses) == op.HISTORY_ATTEMPTS - 1
    for body, status, code in (
        ({"error": {"code": "REQUEST_LIMIT_EXCEEDED"}}, 429, "quota_exhausted"),
        ({"error": {"code": "NOT_FOUND"}}, 404, "not_found"),
    ):
        pauses.clear()
        with pytest.raises(op.OddsPapiError) as error:
            op.fetch_history("k", "id1", pauses.append, lambda *a, b=body, s=status, **k: HttpResponse(s, b))
        assert error.value.code == code and pauses == []
