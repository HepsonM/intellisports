import pytest
from sqlalchemy import delete, select

from intellisports.models import Match, OddsQuote
from intellisports.services import football_data_co_uk as fd
from intellisports.services.data_import import store
from intellisports.services.data_quality import coverage, margins, source_check
from intellisports.services.leagues import LEAGUES
from tests.test_football_data_co_uk import MODERN

EPL = LEAGUES["EPL"]


@pytest.fixture
def loaded(session_factory):
    with session_factory() as db:
        store(db, EPL, "2026/27", fd.parse_csv(MODERN, EPL, "2026/27"), MODERN.encode())
    return session_factory


def test_coverage(loaded):
    with loaded() as db:
        (row,) = coverage(db)
    assert (row.league, row.season, row.matches, row.with_time, row.with_xg) == ("EPL", "2026/27", 2, 2, 1)
    assert row.closing_1x2["pinnacle"] == 1 and row.closing_1x2["market_avg"] == 1


def test_margins_only_complete_markets(loaded):
    with loaded() as db:
        rows = {(r.market, r.bookmaker, r.phase): r for r in margins(db)}
    pin = rows[("1x2", "pinnacle", "closing")]
    assert pin.markets == 1
    assert pin.mean_margin == pytest.approx(1 / 1.18 + 1 / 7.5 + 1 / 13 - 1)
    # O jogo com 1X2 incompleto da Pinnacle não entra na média.
    assert rows[("1x2", "pinnacle", "pre_closing")].markets == 1


def test_margins_ignore_other_sources(loaded):
    with loaded() as db:
        match = db.scalars(select(Match)).first()
        for selection, price in (("home", 1.01), ("draw", 1.01), ("away", 1.01)):
            db.add(
                OddsQuote(
                    match_id=match.id,
                    kickoff_utc=match.kickoff_utc,
                    source="oddspapi",
                    bookmaker="pinnacle",
                    market="1x2",
                    line=0.0,
                    selection=selection,
                    phase="closing",
                    price=price,
                )
            )
        db.commit()
        pin = {(r.market, r.bookmaker, r.phase): r for r in margins(db)}[("1x2", "pinnacle", "closing")]
    assert pin.markets == 1 and pin.mean_margin < 0.1


def test_source_check_compares_fair_probabilities(loaded):
    with loaded() as db:
        match_id = db.scalar(
            select(OddsQuote.match_id).where(OddsQuote.bookmaker == "pinnacle", OddsQuote.phase == "closing")
        )
        for bookmaker, source, prices in (
            ("pinnacle", "oddspapi", (2.0, 3.6, 4.2)),
            ("betfair_exchange", "football_data_co_uk", (2.1, 3.5, 4.0)),
        ):
            db.execute(delete(OddsQuote).where(OddsQuote.match_id == match_id, OddsQuote.bookmaker == bookmaker))
            for selection, price in zip(("home", "draw", "away"), prices, strict=True):
                db.add(
                    OddsQuote(
                        match_id=match_id,
                        kickoff_utc=db.get(Match, match_id).kickoff_utc,
                        source=source,
                        bookmaker=bookmaker,
                        market="1x2",
                        line=0.0,
                        selection=selection,
                        phase="closing",
                        price=price,
                    )
                )
        db.commit()
        (row,) = [r for r in source_check(db) if r.reference == "betfair_exchange"]

    def fair(prices):
        total = sum(1 / p for p in prices)
        return [(1 / p) / total for p in prices]

    pin, bf = fair((2.0, 3.6, 4.2)), fair((2.1, 3.5, 4.0))
    assert row.matches == 1
    assert row.mean_home_diff == pytest.approx(pin[0] - bf[0])
    assert row.mean_abs_diff == pytest.approx(sum(abs(a - b) for a, b in zip(pin, bf, strict=True)) / 3)
    assert row.pinnacle_margin == pytest.approx(1 / 2.0 + 1 / 3.6 + 1 / 4.2 - 1)


def test_api_requires_login(client):
    assert client.get("/api/data/coverage").status_code == 401


def test_api(client, auth_headers):
    assert client.get("/api/data/coverage", headers=auth_headers).json() == []
    assert client.get("/api/data/margins", headers=auth_headers).json() == []
    assert client.get("/api/data/source-check", headers=auth_headers).json() == []
