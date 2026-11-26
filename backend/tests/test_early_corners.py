"""Escanteio nos 10 primeiros minutos: leitura das odds, estimativa pela linha da Pinnacle e resultado pelas fotos."""

import math
from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import LiveSnapshot
from intellisports.services import early_corners as ec
from intellisports.services import live_feed

T0 = datetime(2026, 11, 26, 20, 0, tzinfo=UTC)


def test_parse_odds_reads_early_corners_and_pinnacle_lines():
    items = [
        {
            "bookmakers": [
                {
                    "name": "Bet365",
                    "bets": [
                        {"name": "Match Winner", "values": [
                            {"value": "Home", "odd": "2.0"}, {"value": "Draw", "odd": "3.4"},
                            {"value": "Away", "odd": "3.8"}]},
                        {"name": "Corners. total between 0 and 10m", "values": [
                            {"value": "Over 0.5", "odd": "1.62"}, {"value": "Under 0.5", "odd": "2.20"}]},
                    ],
                },
                {
                    "name": "Pinnacle",
                    "bets": [
                        {"name": "Corners Over Under", "values": [
                            {"value": "Over 9.5", "odd": "1.81"}, {"value": "Under 9.5", "odd": "2.00"},
                            {"value": "Over 10", "odd": "2.10"}, {"value": "Exactly 10", "odd": "9.0"}]},
                    ],
                },
            ]
        }
    ]  # fmt: skip
    _, prices = live_feed.parse_odds(items)
    assert prices["market_avg"]["c10"] == {"over": 1.62, "under": 2.2}
    assert prices["c10_books"] == 1
    assert prices["pinnacle"]["corners_lines"] == {"9.5": {"over": 1.81, "under": 2.0}}  # linha incompleta fica de fora


def test_lambda_from_the_balanced_line_and_early_chance():
    lam = ec.lambda_from_lines({"9.5": {"over": 1.9, "under": 1.9}, "12.5": {"over": 3.5, "under": 1.3}})
    assert lam is not None and 9.5 < lam < 10.5  # linha 9,5 em 50%: média de Poisson perto de 9,67
    assert ec._poisson_over(lam, 9.5) == pytest.approx(0.5, abs=0.01)
    assert ec.p_early(9.0) == 1 - math.exp(-1.0)
    assert ec.lambda_from_lines({}) is None


def _snap(minute, corners, status="1H"):
    return LiveSnapshot(
        match_id=1, captured_at=T0 + timedelta(minutes=minute), status=status, minute=minute, home_goals=0,
        away_goals=0, stats={"home": {"corners": corners}, "away": {"corners": 0}}, source="api_football",
    )  # fmt: skip


def test_outcome_from_snapshots():
    assert ec.outcome([_snap(1, 0), _snap(6, 1), _snap(12, 1)]) is True
    assert ec.outcome([_snap(1, 0), _snap(10, 0), _snap(11, 0)]) is False
    assert ec.outcome([_snap(1, 0), _snap(10, 0), _snap(11, 1)]) is None  # na virada do minuto 10: indefinido
    assert ec.outcome([_snap(8, 0), _snap(12, 0)]) is None  # sem fotos do começo: não dá para dizer "nenhum"
    assert ec.outcome([_snap(1, 0)]) is None  # ainda sem foto depois do minuto 10
    # Campo omitido com as outras estatísticas presentes: zero escanteios.
    quiet = _snap(10, 0)
    quiet.stats = {"home": {"shots": 1}, "away": {"shots": 0}}
    assert ec.outcome([_snap(1, 0), quiet, _snap(11, 0)]) is False
