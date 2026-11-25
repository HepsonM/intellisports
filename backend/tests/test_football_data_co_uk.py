"""Leitor dos CSVs do football-data.co.uk e gravação idempotente."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select

from intellisports.models import DataImport, Match, OddsQuote, Team
from intellisports.services import football_data_co_uk as fd
from intellisports.services.data_import import store
from intellisports.services.leagues import LEAGUES, europe_season_code, seasons_for

EPL = LEAGUES["EPL"]
BRA = LEAGUES["BRASILEIRAO"]

MODERN = (
    "﻿Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HTHG,HTAG,HTR,Referee,HxG,AxG,HS,AS,HST,AST,HC,AC,HY,AY,HR,AR,"
    "PSH,PSD,PSA,AvgH,AvgD,AvgA,B365>2.5,B365<2.5,AHh,PAHH,PAHA,"
    "PSCH,PSCD,PSCA,AvgCH,AvgCD,AvgCA,PC>2.5,PC<2.5,AHCh,PCAHH,PCAHA\n"
    "E0,21/08/2026,20:00,Arsenal,Coventry,3,0,H,2,0,H,T Bramall,1.88,0.2,20,4,6,1,8,2,1,1,0,0,"
    "1.2,7,13,1.19,6.77,14.19,1.57,2.38,-2,2.03,1.78,"
    "1.18,7.5,13,1.2,6.72,14,1.6,2.4,-2,2.05,1.75\n"
    # Mercado 1X2 da Pinnacle incompleto (sem empate) e odd inválida na média: os dois são descartados.
    "E0,05/01/2026,15:00,Chelsea,Everton,1,1,D,0,0,D,X,,,,,,,,,,,,,1.5,,6,1.0,4,6,,,,,,,,,,,,,,,,\n"
    # Sem gols (jogo não disputado): linha pulada.
    "E0,06/01/2026,15:00,Fulham,Leeds,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,\n"
)

BETBRAIN = (
    "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR,BbMxH,BbAvH,BbMxD,BbAvD,BbMxA,BbAvA,BbAHh,BbMxAHH,BbAvAHH,BbMxAHA,"
    "BbAvAHA,PSCH,PSCD,PSCA\n"
    "E0,13/08/16,Burnley,Swansea,0,1,A,2.6,2.45,3.4,3.2,3.2,3.0,0,1.9,1.85,2.1,2.0,2.5,3.3,3.1\n"
)

BRAZIL = (
    "﻿Country,League,Season,Date,Time,Home,Away,HG,AG,Res,PSCH,PSCD,PSCA,AvgCH,AvgCD,AvgCA,,,\n"
    "Brazil,Serie A,2012,19/05/2012,22:30,Palmeiras,Portuguesa,1,1,D,1.75,3.86,5.25,1.69,3.5,4.9,,,\n"
    "Brazil,Serie A,2013,25/05/2013,21:00,Botafogo,Sao Paulo,2,0,H,2.3,3.2,3.3,2.2,3.1,3.2,,,\n"
)


def _quotes(match, **filters):
    return [q for q in match.quotes if all(getattr(q, k) == v for k, v in filters.items())]


def test_modern_file():
    result = fd.parse_csv(MODERN, EPL, "2026/27")
    assert result.skipped_rows == 1
    first, second = result.matches
    assert (first.home, first.away, first.home_goals, first.away_goals) == ("Arsenal", "Coventry", 3, 0)
    assert first.kickoff_utc == datetime(2026, 8, 21, 19, 0, tzinfo=UTC)  # 20:00 em Londres no horário de verão
    assert first.home_xg == 1.88 and first.stats["home_corners"] == 8 and first.referee == "T Bramall"

    closing = {q.selection: q.price for q in _quotes(first, bookmaker="pinnacle", market="1x2", phase="closing")}
    assert closing == {"home": 1.18, "draw": 7.5, "away": 13.0}
    ah = _quotes(first, bookmaker="pinnacle", market="ah", phase="closing")
    assert {q.line for q in ah} == {-2.0} and len(ah) == 2
    assert len(_quotes(first, bookmaker="pinnacle", market="ou", phase="closing")) == 2
    assert len(_quotes(first, bookmaker="bet365", market="ou", phase="pre_closing")) == 2

    assert _quotes(second, bookmaker="pinnacle", market="1x2") == []  # sem empate: mercado descartado
    assert _quotes(second, bookmaker="market_avg", market="1x2") == []  # odd 1.0: inválida
    assert second.kickoff_utc == datetime(2026, 1, 5, 15, 0, tzinfo=UTC)  # inverno: Londres = UTC


def test_betbrain_file_without_time():
    (match,) = fd.parse_csv(BETBRAIN, EPL, "2016/17").matches
    assert not match.kickoff_has_time
    assert match.kickoff_utc == datetime(2016, 8, 12, 23, 0, tzinfo=UTC)  # meia-noite de 13/08 em Londres
    assert {q.price for q in _quotes(match, bookmaker="market_avg", market="1x2")} == {2.45, 3.2, 3.0}
    assert {q.line for q in _quotes(match, market="ah")} == {0.0}
    assert len(_quotes(match, bookmaker="pinnacle", phase="closing")) == 3


def test_brazil_filters_season_and_converts_time():
    result = fd.parse_csv(BRAZIL, BRA, "2012")
    (match,) = result.matches
    assert match.home == "Palmeiras"
    assert match.kickoff_utc == datetime(2012, 5, 19, 21, 30, tzinfo=UTC)  # 18:30 em Brasília
    assert {q.bookmaker for q in match.quotes} == {"pinnacle", "market_avg"}
    assert all(q.phase == "closing" for q in match.quotes)


def test_closing_never_labeled_pre_closing():
    for match in fd.parse_csv(MODERN, EPL, "2026/27").matches:
        for quote in match.quotes:
            assert quote.phase in (fd.PRE_CLOSING, fd.CLOSING)


@pytest.mark.parametrize("value,expected", [("13/08/16", date(2016, 8, 13)), ("21/08/2026", date(2026, 8, 21))])
def test_parse_date(value, expected):
    assert fd.parse_date(value) == expected


def test_decode_handles_bom_and_cp1252():
    assert fd.decode("﻿Div".encode()) == "Div"
    assert fd.decode("Málaga".encode("cp1252")) == "Málaga"


def test_urls_and_seasons():
    assert fd.file_url(EPL, "2025/26") == "https://football-data.co.uk/mmz4281/2526/E0.csv"
    assert fd.file_url(BRA, "2020") == "https://football-data.co.uk/new/BRA.csv"
    assert europe_season_code(2016) == "1617"
    assert seasons_for(EPL)[0] == "2016/17" and seasons_for(EPL)[-1] == "2026/27"
    assert seasons_for(BRA)[0] == "2012" and seasons_for(BRA)[-1] == "2026"


def test_store_is_idempotent(session_factory):
    parsed = fd.parse_csv(MODERN, EPL, "2026/27")
    with session_factory() as db:
        first = store(db, EPL, "2026/27", parsed, MODERN.encode())
        second = store(db, EPL, "2026/27", parsed, MODERN.encode())
        assert first.new_matches == 2 and second.new_matches == 0
        assert db.scalar(select(func.count()).select_from(Match)) == 2
        assert db.scalar(select(func.count()).select_from(Team)) == 4
        assert db.scalar(select(func.count()).select_from(OddsQuote)) == first.quotes
        assert db.scalar(select(func.count()).select_from(DataImport)) == 2
        arsenal = db.scalar(select(Match).where(Match.home_xg == 1.88))
        assert arsenal is not None and arsenal.home_goals == 3 and arsenal.home_corners == 8


def test_incremental_store_leaves_old_quotes_alone(session_factory):
    """Coleta automática: odds de jogos antigos já gravadas não são regravadas (partes comprimidas do TimescaleDB)."""
    parsed = fd.parse_csv(MODERN, EPL, "2026/27")
    with session_factory() as db:
        first = store(db, EPL, "2026/27", parsed, MODERN.encode())
        rows = select(OddsQuote.match_id, OddsQuote.bookmaker, OddsQuote.market, OddsQuote.selection, OddsQuote.price)
        before = set(db.execute(rows).all())
        latest = max(m.kickoff_utc for m in parsed.matches)
        later = store(db, EPL, "2026/27", parsed, MODERN.encode(), full=False, now=latest + timedelta(days=30))
        assert later.quotes == 0 and set(db.execute(rows).all()) == before  # nada apagado nem regravado
        recent = store(db, EPL, "2026/27", parsed, MODERN.encode(), full=False, now=latest + timedelta(days=1))
        assert recent.quotes == first.quotes  # jogos recentes: o arquivo continua sendo a verdade
        assert db.scalar(select(func.count()).select_from(OddsQuote)) == first.quotes


def test_implausible_market_is_dropped_at_import():
    """O erro real de 2025/26: handicap da média do mercado com o visitante a 4,32 (soma 74%)."""
    csv = (
        "Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,AvgH,AvgD,AvgA,AHh,AvgAHH,AvgAHA,PAHH,PAHA\n"
        "E0,21/08/2025,20:00,Brentford,Burnley,2,0,H,1.6,4.0,5.5,-1.25,1.97,4.32,1.95,1.95\n"
    )
    (match,) = fd.parse_csv(csv, EPL, "2025/26").matches
    keys = {(q.bookmaker, q.market) for q in match.quotes}
    assert ("market_avg", "1x2") in keys and ("pinnacle", "ah") in keys
    assert ("market_avg", "ah") not in keys
