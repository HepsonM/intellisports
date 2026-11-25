"""Tabela de frequências: amostra por mando, só jogos anteriores, margem de erro e comparação com o mercado."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import Match, OddsSnapshot, OddsSnapshotRun, Team
from intellisports.services import frequencies as freq

KICKOFF = datetime(2026, 11, 28, 18, 0, tzinfo=UTC)


@pytest.fixture
def world(session_factory):
    with session_factory() as db:
        a, b, c = (Team(country="England", name=n) for n in ("A", "B", "C"))
        rivals = [Team(country="England", name=f"R{i}") for i in range(10)]
        db.add_all([a, b, c, *rivals])
        db.flush()
        # A em casa: 10 jogos, 3 a 1 (vitória, mais de 2,5, ambos marcam, 1 gol no 1º tempo).
        for i in range(10):
            db.add(
                Match(
                    league="EPL",
                    season="2026/27",
                    kickoff_utc=KICKOFF - timedelta(days=7 * (i + 1)),
                    home_team_id=a.id,
                    away_team_id=rivals[i].id,
                    status="finished",
                    home_goals=3,
                    away_goals=1,
                    home_goals_ht=1,
                    away_goals_ht=0,
                    source="x",
                )
            )
        # B fora: 10 jogos, 0 a 0 (o mandante não venceu: empate).
        for i in range(10):
            db.add(
                Match(
                    league="EPL",
                    season="2026/27",
                    kickoff_utc=KICKOFF - timedelta(days=7 * (i + 1), hours=2),
                    home_team_id=rivals[i].id,
                    away_team_id=b.id,
                    status="finished",
                    home_goals=0,
                    away_goals=0,
                    home_goals_ht=0,
                    away_goals_ht=0,
                    source="x",
                )
            )
        # Jogo posterior ao de hoje: nunca entra.
        db.add(
            Match(
                league="EPL",
                season="2027/28",
                kickoff_utc=KICKOFF + timedelta(days=3),
                home_team_id=a.id,
                away_team_id=c.id,
                status="finished",
                home_goals=0,
                away_goals=5,
                source="x",
            )
        )
        today = Match(
            league="EPL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=a.id,
            away_team_id=b.id,
            status="scheduled",
            source="football_data_org",
        )
        db.add(today)
        db.flush()
        run = OddsSnapshotRun(captured_at=KICKOFF - timedelta(hours=1), league="EPL", events=1, linked=1, unmatched=[])
        db.add(run)
        db.flush()
        for sel, price in {"home": 2.0, "draw": 3.5, "away": 4.0}.items():
            db.add(
                OddsSnapshot(
                    run_id=run.id,
                    captured_at=run.captured_at,
                    match_id=today.id,
                    bookmaker="market_avg",
                    market="1x2",
                    line=0.0,
                    selection=sel,
                    price=price,
                    books=5,
                )
            )
        db.commit()
        return session_factory, today.id


def test_frequencies_use_home_and_away_samples_before_kickoff(world):
    factory, match_id = world
    with factory() as db:
        rows, leagues = freq.table(db, KICKOFF - timedelta(hours=1), KICKOFF + timedelta(hours=1))
        (row,) = rows
        cells = {c.market: c for c in row.cells}
        assert (row.home_games, row.away_games) == (10, 10)
        assert cells["home"].frequency == pytest.approx(0.5) and cells["draw"].frequency == pytest.approx(0.5)
        assert cells["away"].frequency == 0 and cells["away"].fair_odd is None
        assert cells["o25"].frequency == pytest.approx(0.5) and cells["o05ht"].frequency == pytest.approx(0.5)
        assert cells["home"].margin == pytest.approx(1.96 * (0.25 / 20) ** 0.5)
        # Mercado sem margem: 1/2 ÷ (1/2 + 1/3,5 + 1/4).
        fair_home = 0.5 / (0.5 + 1 / 3.5 + 0.25)
        assert cells["home"].market_probability == pytest.approx(fair_home)
        assert cells["home"].difference == pytest.approx(0.5 - fair_home)
        assert leagues[0].games == 20  # os 20 jogos encerrados de 2026/27; o de 2027/28 fica fora


def test_too_few_games_hide_frequency(world):
    factory, match_id = world
    with factory() as db:
        for m in db.query(Match).filter(Match.home_goals_ht.is_not(None)).limit(15):
            m.home_goals_ht = m.away_goals_ht = None
        db.commit()
        (row,), _ = freq.table(db, KICKOFF - timedelta(hours=1), KICKOFF + timedelta(hours=1))
        ht = next(c for c in row.cells if c.market == "o05ht")
        assert ht.n == 5 and ht.frequency is None


def test_api(client, auth_headers):
    body = client.get("/api/fixtures/frequencies?date=2026-11-28", headers=auth_headers).json()
    assert body["date"] == "2026-11-28" and body["matches"] == [] and body["games_per_side"] == 10
    assert client.get("/api/fixtures/frequencies?date=ontem", headers=auth_headers).status_code == 422
