"""Índice de pressão por time e por minuto (Fase 7). **Hipótese, ainda não validada.**

Entrada: as fotos do jogo (estatísticas acumuladas). Entre duas fotos, o que cada time acumulou (finalizações,
finalizações na área, no gol, escanteios, xG) é distribuído igualmente pelos minutos do intervalo e somado com pesos.
O índice de um minuto é a soma desses pontos nos últimos 10 minutos, com decaimento exponencial (meia-vida de
5 minutos): pressão sustentada em bloco pesa mais que um lance isolado.

Os pesos são a hipótese inicial, declarada aqui antes de qualquer teste (regra 7). A pergunta a testar, quando houver
jogos acompanhados suficientes: a pressão prevê o próximo gol? Até lá, ela só ilustra o jogo e alimenta alertas;
não entra no modelo ao vivo nem em sinais.

"Ataques perigosos", usados por outros sites, não vêm na API-Football; por isso não entram.
"""

import math
from dataclasses import dataclass
from typing import Any

PRESSURE_WEIGHTS = {
    "shots_on": 1.0,  # finalização no gol
    "shots_off_box": 0.25,  # finalização de fora da área que não foi no gol (sobra do total)
    "shots_in_box": 0.6,  # finalização de dentro da área (soma com a de cima se também foi no gol)
    "corners": 0.35,
    "xg": 3.0,  # cada 1,0 de xG
}
WINDOW_MINUTES = 10
HALF_LIFE_MINUTES = 5.0
FIRST_SNAPSHOT_GRACE = 5  # primeira foto até o minuto 5: conta desde o apito
SCALE = 25.0  # converte pontos em uma escala de leitura 0–100 (100 = pressão muito alta)


@dataclass(frozen=True)
class SnapshotPoint:
    minute: int
    home: dict[str, float]
    away: dict[str, float]


@dataclass(frozen=True)
class PressurePoint:
    minute: int
    home: float
    away: float


def _points(stats: dict[str, float]) -> float:
    shots_on = stats.get("shots_on", 0.0)
    in_box = stats.get("shots_in_box", 0.0)
    out_box = stats.get("shots_out_box", max(0.0, stats.get("shots", 0.0) - in_box))
    w = PRESSURE_WEIGHTS
    return (
        w["shots_on"] * shots_on
        + w["shots_in_box"] * in_box
        + w["shots_off_box"] * out_box
        + w["corners"] * stats.get("corners", 0.0)
        + w["xg"] * stats.get("xg", 0.0)
    )


def per_minute_points(snapshots: list[SnapshotPoint]) -> dict[int, tuple[float, float]]:
    """Pontos ganhos por minuto (mandante, visitante), a partir das diferenças entre fotos consecutivas."""
    ordered = sorted(snapshots, key=lambda s: s.minute)
    gains: dict[int, tuple[float, float]] = {}
    # Acompanhamento iniciado com o jogo em andamento: a primeira foto traz tudo o que já aconteceu, sem saber quando.
    # Espalhar isso pelos minutos anteriores inventaria uma pressão que ninguém viu; ela vira só a linha de base.
    if ordered and ordered[0].minute > FIRST_SNAPSHOT_GRACE:
        previous, ordered = ordered[0], ordered[1:]
    else:
        previous = SnapshotPoint(0, {}, {})
    for snap in ordered:
        span = snap.minute - previous.minute
        if span <= 0:
            previous = snap if snap.minute == previous.minute else previous
            continue
        home = max(0.0, _points(snap.home) - _points(previous.home)) / span
        away = max(0.0, _points(snap.away) - _points(previous.away)) / span
        for minute in range(previous.minute + 1, snap.minute + 1):
            gains[minute] = (home, away)
        previous = snap
    return gains


def series(snapshots: list[SnapshotPoint]) -> list[PressurePoint]:
    """Índice 0–100 por minuto, até o último minuto observado. Cada ponto só usa fotos até aquele minuto."""
    gains = per_minute_points(snapshots)
    if not gains:
        return []
    decay = math.log(2) / HALF_LIFE_MINUTES
    result = []
    for minute in range(min(gains), max(gains) + 1):
        home = away = 0.0
        for back in range(WINDOW_MINUTES):
            g = gains.get(minute - back)
            if g is None:
                continue
            weight = math.exp(-decay * back)
            home += g[0] * weight
            away += g[1] * weight
        result.append(PressurePoint(minute, min(100.0, home * SCALE), min(100.0, away * SCALE)))
    return result


def sustained_minutes(points: list[PressurePoint], side: str, threshold: float) -> int:
    """Quantos minutos seguidos, até o último, o time (ou qualquer um dos dois) está acima do limite."""
    count = 0
    for p in reversed(points):
        value = max(p.home, p.away) if side == "either" else getattr(p, side)
        if value < threshold:
            break
        count += 1
    return count


def snapshot_points(rows: list[Any]) -> list[SnapshotPoint]:
    """Converte `LiveSnapshot` em pontos. Acréscimos (45+2') contam como o minuto 45: a fonte não numera diferente."""
    return [
        SnapshotPoint(int(r.minute), (r.stats or {}).get("home", {}), (r.stats or {}).get("away", {})) for r in rows
    ]
