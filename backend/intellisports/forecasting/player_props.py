"""Projeção do mercado de jogadores (props): chutes, chutes no gol, faltas, cartão, desarmes, defesas, gol e
assistência de um jogador num jogo, só com o que se sabia antes do apito (30/11/2026).

Como a conta é feita, para cada estatística:

1. **Minutos esperados como mistura de cenários**, não uma média única. Pelos últimos jogos do time: chance de
   começar jogando, de entrar do banco ou de ficar de fora, e os minutos típicos de cada caso. Com a escalação
   confirmada, o cenário fica certo (titular ou banco).
2. **Ritmo por 90 minutos** do jogador, puxado para a média da posição na liga quando ele jogou pouco (encolhimento:
   os minutos dele pesam contra `PRIOR_MINUTES` minutos "emprestados" da média).
3. **Ajustes**: o quanto o adversário cede dessa estatística (encolhido para 1) e o mando (casa × fora, da liga).
4. **Distribuição**: binomial negativa com a média de cada cenário; a mistura dá a chance de cada linha (1+, 2+...)
   e a faixa provável.

É construção de modelo: a avaliação fora da amostra (`scripts/evaluate_player_props.py`) compara com a base ingênua
(média da posição × minutos). Comparar com a odd da casa é outra coisa e exige pré-registro (regra 7).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

# estatística → (rótulo, dispersão α da binomial negativa, linhas mostradas)
STATS: dict[str, tuple[str, float, tuple[float, ...]]] = {
    "shots": ("Chutes", 0.25, (0.5, 1.5, 2.5, 3.5)),
    "shots_on": ("Chutes no gol", 0.15, (0.5, 1.5, 2.5)),
    "fouls_committed": ("Faltas cometidas", 0.15, (0.5, 1.5, 2.5)),
    "fouls_drawn": ("Faltas sofridas", 0.2, (0.5, 1.5, 2.5)),
    "tackles": ("Desarmes", 0.2, (0.5, 1.5, 2.5)),
    "saves": ("Defesas do goleiro", 0.1, (1.5, 2.5, 3.5, 4.5)),
    "yellow": ("Cartão amarelo", 0.0, (0.5,)),
    "goals": ("Gol", 0.0, (0.5,)),
    "assists": ("Assistência", 0.0, (0.5,)),
}
PRIOR_MINUTES = 450.0  # o ritmo do jogador vale como 5 jogos inteiros da média da posição
OPP_PRIOR_GAMES = 6.0  # o adversário pesa como 6 jogos na média da liga
TEAM_GAMES = 8  # jogos do time olhados para a chance de jogar
DEFAULT_START_MIN = 82.0
DEFAULT_SUB_MIN = 22.0
MAX_COUNT = 15


@dataclass
class Appearance:
    """Um jogo do jogador: minutos, se começou e o valor da estatística (None = a fonte não mediu)."""

    minutes: float
    starter: bool
    value: float | None


@dataclass
class Projection:
    stat: str
    expected: float  # média da mistura (inclui a chance de não jogar)
    p_start: float
    p_sub: float
    expected_minutes: float
    lines: dict[float, float] = field(default_factory=dict)  # linha → chance de passar dela
    low: int = 0  # faixa provável (80%)
    high: int = 0
    rate90: float = 0.0
    minutes_seen: float = 0.0  # minutos do jogador com essa estatística medida (amostra do ritmo)


def _nb_pmf(mean: float, alpha: float, size: int = MAX_COUNT + 1) -> list[float]:
    out = [0.0] * size
    if mean <= 0:
        out[0] = 1.0
        return out
    if alpha <= 1e-9:
        term = math.exp(-mean)
        for k in range(size):
            out[k] = term
            term *= mean / (k + 1)
    else:
        r = 1.0 / alpha
        p = r / (r + mean)
        term = p**r
        for k in range(size):
            out[k] = term
            term *= (k + r) / (k + 1) * (1 - p)
    total = sum(out)
    return [x / total for x in out] if total > 0 else out


def playing_chances(team_recent: Sequence[tuple[bool | None, float]]) -> tuple[float, float, float, float]:
    """(chance de começar, chance de entrar do banco, minutos de titular, minutos de reserva) pelos últimos jogos do
    time. Cada item é (começou?, minutos) no jogo, ou (None, 0) se o jogador não entrou em campo."""
    games = list(team_recent)[-TEAM_GAMES:]
    if not games:
        return 0.5, 0.2, DEFAULT_START_MIN, DEFAULT_SUB_MIN
    n = len(games)
    starts = [m for s, m in games if s is True]
    subs = [m for s, m in games if s is False]
    # Encolhido para uma chance neutra com 1 jogo de peso: poucos jogos não dão certeza.
    p_start = (len(starts) + 0.4) / (n + 1)
    p_sub = (len(subs) + 0.2) / (n + 1)
    total = p_start + p_sub
    if total > 1:
        p_start, p_sub = p_start / total, p_sub / total
    start_min = sum(starts) / len(starts) if starts else DEFAULT_START_MIN
    sub_min = sum(subs) / len(subs) if subs else DEFAULT_SUB_MIN
    return p_start, p_sub, min(start_min, 95.0), min(sub_min, 45.0)


def rate_per90(apps: Sequence[Appearance], prior90: float) -> tuple[float, float]:
    """Ritmo por 90 encolhido para a média da posição; devolve (ritmo, minutos medidos)."""
    measured = [a for a in apps if a.value is not None and a.minutes > 0]
    minutes = sum(a.minutes for a in measured)
    total = sum(a.value or 0.0 for a in measured)
    rate = (total + prior90 * PRIOR_MINUTES / 90.0) / ((minutes + PRIOR_MINUTES) / 90.0)
    return rate, minutes


def opponent_factor(conceded90: Sequence[float], league90: float) -> float:
    """Quanto o adversário cede da estatística (por 90 de jogadores da posição) contra a liga, encolhido para 1."""
    if league90 <= 0 or not conceded90:
        return 1.0
    n = len(conceded90)
    mean = sum(conceded90) / n
    return (mean * n + league90 * OPP_PRIOR_GAMES) / ((n + OPP_PRIOR_GAMES) * league90)


def project(
    stat: str,
    apps: Sequence[Appearance],
    team_recent: Sequence[tuple[bool | None, float]],
    prior90: float,
    opp: float = 1.0,
    venue: float = 1.0,
    lineup: str | None = None,  # None (sem escalação) | "starter" | "bench" | "out"
) -> Projection:
    label, alpha, lines = STATS[stat]
    rate, seen = rate_per90(apps, prior90)
    p_start, p_sub, start_min, sub_min = playing_chances(team_recent)
    if lineup == "starter":
        p_start, p_sub = 1.0, 0.0
    elif lineup == "bench":
        p_start, p_sub = 0.0, max(p_sub, 0.35)  # do banco, nem sempre entra
    elif lineup == "out":
        p_start, p_sub = 0.0, 0.0
    scale = rate / 90.0 * opp * venue
    scenarios = [(p_start, start_min), (p_sub, sub_min), (max(0.0, 1 - p_start - p_sub), 0.0)]
    pmf = [0.0] * (MAX_COUNT + 1)
    for weight, minutes in scenarios:
        if weight <= 0:
            continue
        for k, v in enumerate(_nb_pmf(scale * minutes, alpha)):
            pmf[k] += weight * v
    expected = sum(k * v for k, v in enumerate(pmf))
    cdf, acc = [], 0.0
    for v in pmf:
        acc += v
        cdf.append(acc)
    low = next(k for k, c in enumerate(cdf) if c >= 0.1)
    high = next((k for k, c in enumerate(cdf) if c >= 0.9), MAX_COUNT)
    over = {line: round(1 - cdf[int(math.floor(line))], 4) for line in lines}
    return Projection(
        stat=stat,
        expected=round(expected, 3),
        p_start=round(p_start, 3),
        p_sub=round(p_sub, 3),
        expected_minutes=round(p_start * start_min + p_sub * sub_min, 1),
        lines=over,
        low=low,
        high=high,
        rate90=round(rate, 3),
        minutes_seen=round(seen),
    )


SLOT_MINUTES = 93.0  # 90 + acréscimos típicos: a vaga do titular dura o jogo todo


def project_slot(
    stat: str,
    apps: Sequence[Appearance],
    team_recent: Sequence[tuple[bool | None, float]],
    prior90: float,
    opp: float = 1.0,
    venue: float = 1.0,
) -> Projection:
    """Titular confirmado, pela vaga (regra "Sub On Play On" de algumas casas): os números dele nos minutos dele mais
    os de um substituto típico da posição (a média da posição) no resto do jogo."""
    label, alpha, lines = STATS[stat]
    rate, seen = rate_per90(apps, prior90)
    _, _, start_min, _ = playing_chances(team_recent)
    own = min(start_min, SLOT_MINUTES)
    mean = (rate * own + prior90 * (SLOT_MINUTES - own)) / 90.0 * opp * venue
    pmf = _nb_pmf(mean, alpha)
    cdf, acc = [], 0.0
    for v in pmf:
        acc += v
        cdf.append(acc)
    return Projection(
        stat=stat,
        expected=round(mean, 3),
        p_start=1.0,
        p_sub=0.0,
        expected_minutes=round(own, 1),
        lines={line: round(1 - cdf[int(math.floor(line))], 4) for line in lines},
        low=next(k for k, c in enumerate(cdf) if c >= 0.1),
        high=next((k for k, c in enumerate(cdf) if c >= 0.9), MAX_COUNT),
        rate90=round(rate, 3),
        minutes_seen=round(seen),
    )


def pair_substitutions(starters: Sequence[tuple[int, float]], subs: Sequence[tuple[int, float]]) -> dict[int, int]:
    """Quem entrou no lugar de quem, pelos minutos (a fonte grava só quem saiu): titular que saiu aos m minutos com o
    reserva que jogou ~(93 − m). Pareamento guloso pelo encaixe mais próximo; o que sobra fica sem par (expulsão)."""
    out_players = sorted((p for p in starters if p[1] < 88), key=lambda p: p[1])
    free = list(subs)
    pairs: dict[int, int] = {}
    for pid, minutes in out_players:
        if not free:
            break
        best = min(free, key=lambda s: abs(minutes + s[1] - SLOT_MINUTES))
        if abs(minutes + best[1] - SLOT_MINUTES) <= 12:
            pairs[pid] = best[0]
            free.remove(best)
    return pairs
