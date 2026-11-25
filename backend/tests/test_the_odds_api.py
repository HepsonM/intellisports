"""Fotos de odds da The Odds API: conversão dos mercados, média das casas, pareamento com o calendário e créditos."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import Match, OddsSnapshot, OddsSnapshotRun, Team, TeamAlias
from intellisports.services import the_odds_api as toa
from intellisports.services.http import HttpResponse
from intellisports.services.leagues import LEAGUES

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
KICKOFF = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)


def book(key: str, h2h=None, totals=None, spreads=None, home="Manchester United", away="Arsenal"):
    markets = []
    if h2h:
        markets.append(
            {
                "key": "h2h",
                "outcomes": [
                    {"name": home, "price": h2h[0]},
                    {"name": away, "price": h2h[2]},
                    {"name": "Draw", "price": h2h[1]},
                ],
            }
        )
    if totals:
        markets.append(
            {
                "key": "totals",
                "outcomes": [
                    {"name": "Over", "price": totals[1], "point": totals[0]},
                    {"name": "Under", "price": totals[2], "point": totals[0]},
                ],
            }
        )
    if spreads:
        markets.append(
            {
                "key": "spreads",
                "outcomes": [
                    {"name": home, "price": spreads[1], "point": spreads[0]},
                    {"name": away, "price": spreads[2], "point": -spreads[0]},
                ],
            }
        )
    return {"key": key, "title": key, "markets": markets}


def event(bookmakers, home="Manchester United", away="Arsenal", kickoff=KICKOFF, event_id="e1"):
    return {
        "id": event_id,
        "sport_key": "soccer_epl",
        "commence_time": kickoff.isoformat().replace("+00:00", "Z"),
        "home_team": home,
        "away_team": away,
        "bookmakers": bookmakers,
    }


FULL_EVENT = event(
    [
        book("pinnacle", h2h=(2.05, 3.60, 3.70), totals=(2.5, 1.95, 1.93), spreads=(-0.25, 1.98, 1.92)),
        book("betfair_ex_eu", h2h=(2.10, 3.75, 3.85)),
        book("unibet_eu", h2h=(2.00, 3.50, 3.60), totals=(2.5, 1.90, 1.90)),
        book("williamhill", h2h=(1.95, 3.50, 3.75), totals=(2.5, 1.91, 1.89)),
        book("marathonbet", h2h=(2.02, 3.55, 3.65), totals=(3.0, 2.30, 1.62)),
        # Erro de dado (soma 69%): fica de fora da média.
        book("sport888", h2h=(4.0, 4.0, 4.0)),
    ]
)


def test_parse_converts_markets_to_database_convention():
    (parsed,) = toa.parse_events([FULL_EVENT])
    assert parsed.kickoff_utc == KICKOFF
    pinnacle = parsed.books["pinnacle"]
    assert pinnacle[("1x2", 0.0)] == {"home": 2.05, "draw": 3.60, "away": 3.70}
    assert pinnacle[("ou", 2.5)] == {"over": 1.95, "under": 1.93}
    # Handicap: a linha do banco é a do mandante (−0,25), o visitante recebe +0,25.
    assert pinnacle[("ah", -0.25)] == {"home": 1.98, "away": 1.92}


def test_parse_rejects_inconsistent_handicap_and_garbage():
    broken = event(
        [
            {
                "key": "x",
                "markets": [
                    {
                        "key": "spreads",
                        "outcomes": [
                            {"name": "Manchester United", "price": 1.9, "point": -0.5},
                            {"name": "Arsenal", "price": 1.9, "point": -0.5},
                        ],
                    }
                ],
            }
        ]
    )
    (parsed,) = toa.parse_events([broken, "lixo", {"id": "sem horário"}])
    assert parsed.books == {}
    with pytest.raises(toa.TheOddsApiError):
        toa.parse_events({"message": "erro"})


def test_summary_average_needs_three_books_and_skips_exchanges_and_errors():
    (parsed,) = toa.parse_events([FULL_EVENT])
    quotes = {(q.bookmaker, q.market, q.line, q.selection): q for q in toa.summarize(parsed)}
    # 1X2: pinnacle, unibet, williamhill, marathonbet (a Betfair é bolsa; a sport888 é erro de dado).
    avg_home = quotes[("market_avg", "1x2", 0.0, "home")]
    assert avg_home.books == 4 and avg_home.price == pytest.approx((2.05 + 2.00 + 1.95 + 2.02) / 4)
    assert quotes[("betfair_exchange", "1x2", 0.0, "home")].price == 2.10
    # Mais/menos 2,5 só em 3 casas -> tem média; a linha 3,0 só numa casa -> não tem.
    assert quotes[("market_avg", "ou", 2.5, "over")].books == 3
    assert ("market_avg", "ou", 3.0, "over") not in quotes
    assert ("market_avg", "ah", -0.25, "home") not in quotes  # handicap só na Pinnacle
    assert quotes[("pinnacle", "ah", -0.25, "home")].price == 1.98


@pytest.fixture
def calendar(session_factory):
    """Dois jogos da Premier League no mesmo horário, vindos do calendário (football-data.org)."""
    with session_factory() as db:
        teams = {n: Team(country="England", name=n) for n in ("Man United", "Arsenal", "Chelsea", "Liverpool")}
        db.add_all(teams.values())
        db.flush()
        db.add(
            TeamAlias(
                source="football_data_org",
                country="England",
                alias="Manchester United FC",
                team_id=teams["Man United"].id,
            )
        )
        games = []
        for home, away in (("Man United", "Arsenal"), ("Chelsea", "Liverpool")):
            match = Match(
                league="EPL",
                season="2026/27",
                kickoff_utc=KICKOFF,
                home_team_id=teams[home].id,
                away_team_id=teams[away].id,
                status="scheduled",
                source="football_data_org",
            )
            db.add(match)
            games.append(match)
        db.commit()
        ids = {
            f"{h}-{a}": m.id
            for (h, a), m in zip((("Man United", "Arsenal"), ("Chelsea", "Liverpool")), games, strict=True)
        }
    return session_factory, ids


def test_link_events_by_time_and_names_and_learns_aliases(calendar):
    factory, ids = calendar
    events = toa.parse_events(
        [
            FULL_EVENT,
            event([], home="Chelsea", away="Liverpool", event_id="e2"),
            event([], home="Tottenham Hotspur", away="Fulham", event_id="e3"),  # fora do calendário
        ]
    )
    with factory() as db:
        linked, unmatched = toa.link_events(db, LEAGUES["EPL"], events)
        db.commit()
        assert linked == {"e1": ids["Man United-Arsenal"], "e2": ids["Chelsea-Liverpool"]}
        assert unmatched == ["Tottenham Hotspur × Fulham"]
        aliases = {a.alias for a in db.query(TeamAlias).filter_by(source="the_odds_api")}
        assert aliases == {"Manchester United", "Arsenal", "Chelsea", "Liverpool"}


def fake_fetch(body, remaining="400", last="3", status=200):
    calls = []

    def fetch(url, **_):
        calls.append(url)
        return HttpResponse(status, body, {"x-requests-remaining": remaining, "x-requests-last": last})

    return fetch, calls


def test_snapshot_stores_summary_and_credits(calendar):
    factory, ids = calendar
    fetch, calls = fake_fetch([FULL_EVENT])
    with factory() as db:
        summary = toa.snapshot_league(db, LEAGUES["EPL"], "chave-de-teste-123456", NOW, fetch)
        assert summary.linked == 1 and summary.credits_remaining == 400 and summary.credits_used == 3
        assert "regions=eu" in calls[0] and "markets=h2h%2Ctotals%2Cspreads" in calls[0]
        captured, prices = toa.latest_book(db, ids["Man United-Arsenal"])
        assert captured == NOW
        assert prices[("pinnacle", "1x2", 0.0)]["home"] == 2.05
        assert db.query(OddsSnapshot).count() == summary.quotes > 0


def test_budget_keeps_a_reserve_and_spacing(calendar):
    factory, _ = calendar
    with factory() as db:
        db.add(
            OddsSnapshotRun(
                captured_at=NOW - timedelta(hours=1),
                league="SERIE_A",
                events=0,
                linked=0,
                unmatched=[],
                credits_remaining=52,
            )
        )
        db.commit()
        fetch, calls = fake_fetch([])
        with pytest.raises(toa.TheOddsApiError) as error:
            toa.snapshot_league(db, LEAGUES["EPL"], "chave-de-teste-123456", NOW, fetch)
        assert error.value.code == "reserve_reached" and calls == []

        db.add(
            OddsSnapshotRun(
                captured_at=NOW - timedelta(minutes=5),
                league="EPL",
                events=0,
                linked=0,
                unmatched=[],
                credits_remaining=300,
            )
        )
        db.commit()
        with pytest.raises(toa.TheOddsApiError) as error:
            toa.snapshot_league(db, LEAGUES["EPL"], "chave-de-teste-123456", NOW, fetch)
        assert error.value.code == "too_soon"


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (401, {"message": "invalid"}, "invalid_key"),
        (429, {"message": "Usage quota has been reached"}, "quota_exhausted"),
        (429, {"message": "slow down"}, "rate_limited"),
        (500, None, "unknown"),
    ],
)
def test_errors_become_codes(calendar, status, body, code):
    factory, _ = calendar
    fetch, _ = fake_fetch(body, status=status)
    with factory() as db, pytest.raises(toa.TheOddsApiError) as error:
        toa.snapshot_league(db, LEAGUES["EPL"], "chave-de-teste-123456", NOW, fetch)
    assert error.value.code == code
