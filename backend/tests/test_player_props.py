"""Mercado de jogadores: leitura dos números por jogador da fonte e a projeção (minutos como mistura, encolhimento)."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from intellisports.forecasting import player_props as pp
from intellisports.services import player_stats


def _item():
    def player(pid, name, minutes, sub=False, pos="F", shots=2, tackles=None):
        return {"player": {"id": pid, "name": name},
                "statistics": [{"games": {"minutes": minutes, "position": pos, "substitute": sub, "rating": "7.1"},
                                "shots": {"total": shots, "on": 1}, "goals": {"total": None, "assists": 1},
                                "fouls": {"committed": 2, "drawn": 0}, "cards": {"yellow": 0, "red": 0},
                                "tackles": {"total": tackles}, "passes": {"key": 1}}]}  # fmt: skip

    return {
        "fixture": {"id": 1},
        "teams": {"home": {"id": 10}, "away": {"id": 20}},
        "players": [
            {"team": {"id": 10}, "players": [player(1, "Dan O&apos;Neil", 90), player(2, "Reserva", None, sub=True)]},
            {"team": {"id": 20}, "players": [player(3, "Velho", 15, pos="SUB")]},
        ],
    }


def test_rows_from_item_reads_players_and_skips_who_did_not_play():
    match = SimpleNamespace(id=5, kickoff_utc=datetime(2026, 11, 1, tzinfo=UTC), league="EPL")
    rows = player_stats.rows_from_item(_item(), match)  # type: ignore[arg-type]
    by = {r.player_id: r for r in rows}
    assert set(by) == {1, 3}  # o reserva sem minutos não entrou em campo
    assert by[1].name == "Dan O'Neil" and by[1].side == "home" and by[1].starter and by[1].shots == 2
    assert by[1].goals is None and by[1].assists == 1  # vazio na fonte continua vazio
    assert by[3].side == "away" and not by[3].starter and by[3].position is None  # "SUB" antigo = saiu do banco


def test_projection_mixes_minutes_and_shrinks_small_samples():
    regular = [(True, 90.0)] * 8
    apps = [pp.Appearance(90, True, 3.0)] * 10
    p = pp.project("shots", apps, regular, prior90=1.0)
    assert p.p_start > 0.85 and 2.0 < p.expected < 3.0  # 3 por jogo, puxado para a média (1) com 450 min de peso
    assert p.lines[0.5] > p.lines[1.5] > p.lines[2.5]
    bench = pp.project("shots", apps, [(None, 0.0)] * 8, prior90=1.0)
    assert bench.p_start < 0.1 and bench.expected < 0.5  # não jogou os últimos 8: quase sempre de fora
    one_game = pp.project("shots", [pp.Appearance(90, True, 6.0)], regular, prior90=1.0)
    assert one_game.rate90 < 2.0  # um jogo de 6 chutes não vira ritmo de 6
    starter = pp.project("shots", apps, [(None, 0.0)] * 8, prior90=1.0, lineup="starter")
    assert starter.p_start == 1.0 and starter.expected > bench.expected


def test_opponent_factor_is_shrunk_toward_one():
    assert pp.opponent_factor([], 10.0) == 1.0
    assert 1.0 < pp.opponent_factor([20.0] * 3, 10.0) < 2.0
    assert pp.opponent_factor([10.0] * 10, 10.0) == pytest.approx(1.0)
