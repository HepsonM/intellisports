"""Leituras descritivas do jogo ao vivo, calculadas só com as fotos da API-Football (estatísticas acumuladas).

Nada aqui é sinal nem entra no índice de pressão dos protocolos (congelado). São camadas para ler o jogo:

- **lances por minuto:** chutes no gol, chutes para fora (inclui bloqueados) e escanteios, pela diferença entre fotos
  consecutivas (a fonte só entrega totais);
- **posse recente:** a posse só do intervalo entre duas fotos, tirada da posse acumulada:
  (P2 · t2 − P1 · t1) / (t2 − t1). É o mais perto de "território" que os dados permitem;
- **picos de intensidade:** minutos em que um time ficou bem acima do próprio nível no jogo;
- **períodos:** pressão média, domínio (fatia da pressão), xG, chutes, escanteios e posse em Tudo, 1º tempo, 2º tempo
  e últimos 15 minutos;
- **Forte Pressão** (um momento) e **Forte Superioridade** (domínio prolongado), só como selos;
- **APPM próprio** (06/12/2026): "lances de perigo" por minuto = (chutes de dentro da área + chutes no gol +
  escanteios) ÷ minutos, no jogo e nos últimos 10 minutos. Substitui o APPM de ataques perigosos, que nenhuma fonte
  grátis entrega (o ataque perigoso é anotado por scouts). Escala própria: mediana ~0,18 por time e 10% mais fortes
  ≥ 0,33 no jogo; nos últimos 10 min, mediana 0,20 e 10% mais fortes ≥ 0,40–0,50 (160 jogos, 25/11 a 06/12/2026).
  Um chute no gol de dentro da área conta duas vezes, de propósito: é o lance mais perigoso.
"""

import statistics
from dataclasses import dataclass
from typing import Any

from intellisports.services import pressure

RECENT_POSSESSION_MINUTES = 5
PEAK_FROM_MINUTE = 15
PEAK_MIN_LEVEL = 30.0
PEAK_SD = 1.5
STRONG_WINDOW = 15
STRONG_LEVEL = 40.0
STRONG_MINUTES = 7
STRONG_HIGH_LEVEL = 50.0
STRONG_HIGH_MINUTES = 5
SUPERIORITY_GAP = 15.0
SUPERIORITY_FROM_MINUTE = 15
SIDES = ("home", "away")


@dataclass(frozen=True)
class Action:
    minute: int
    side: str
    kind: str  # shot_on | shot_off | corner
    count: int
    who: tuple[str, ...] = ()  # quem chutou (pelos totais por jogador entre as duas fotos), quando a fonte traz


def _stat(snap: Any, side: str, key: str) -> float:
    return float(((snap.stats or {}).get(side) or {}).get(key, 0.0) or 0.0)


def _has(snap: Any, key: str) -> bool:
    return any(key in ((snap.stats or {}).get(side) or {}) for side in SIDES)


DANGER_KEYS = ("shots_in_box", "shots_on", "corners")


def danger(snap: Any, side: str) -> float:
    """Lances de perigo acumulados do time até a foto (base do APPM próprio)."""
    return sum(_stat(snap, side, k) for k in DANGER_KEYS)


SEQUENTIAL_CORNER_MINUTES = 1


def chance_equation(snapshots: list[Any], side: str) -> int:
    """Equação de CG do método funil (13/12/2026): chutes no gol + chutes para fora + escanteios do time, sem os
    escanteios sequenciais (o que sai até 1 minuto depois do anterior do mesmo time, como nos blogs do método).

    Os chutes são o total da fonte (no gol, para fora e bloqueados: a bet365 não diz se o "para fora" dela inclui os
    bloqueados). O minuto de cada escanteio sai da diferença entre fotos consecutivas; dois na mesma foto contam como
    sequenciais. Com buraco na coleta, escanteios espaçados que caem no mesmo intervalo também viram sequenciais
    (a CG fica, no máximo, um pouco menor)."""
    if not snapshots:
        return 0
    last = snapshots[-1]
    shots = int(_stat(last, side, "shots"))
    counted, previous, before = 0, None, 0
    for snap in snapshots:
        now = int(_stat(snap, side, "corners"))
        for _ in range(max(0, now - before)):
            if previous is None or snap.minute - previous > SEQUENTIAL_CORNER_MINUTES:
                counted += 1
            previous = snap.minute
        before = max(before, now)
    return shots + counted


BIG_CHANCE_XG = 0.30  # salto de xG do time entre duas fotos seguidas (20/12/2026, selo "Chance clara")
BIG_CHANCE_MAX_STEP = 2  # minutos entre as fotos: com buraco na coleta, o salto pode ser a soma de vários chutes
BIG_CHANCE_SHOW_MINUTES = 5


def big_chances(snapshots: list[Any]) -> list[tuple[int, str, float]]:
    """Chances claras sem gol: o xG do time sobe BIG_CHANCE_XG ou mais de uma foto para a seguinte e o placar dele não
    muda (o gol já tem o próprio aviso). A fonte não manda o lance; o salto de xG é o jeito de ver um chute de muito
    perigo (cara a cara, cabeçada na pequena área, pênalti). Só descreve: não é sinal nem condição de regra."""
    out: list[tuple[int, str, float]] = []
    for previous, snap in zip(snapshots, snapshots[1:], strict=False):
        if snap.minute - previous.minute > BIG_CHANCE_MAX_STEP or snap.minute < previous.minute:
            continue
        for side in SIDES:
            if not (_has(snap, "xg") and _has(previous, "xg")):
                continue
            jump = _stat(snap, side, "xg") - _stat(previous, side, "xg")
            goals = "home_goals" if side == "home" else "away_goals"
            if jump >= BIG_CHANCE_XG and (getattr(snap, goals) or 0) == (getattr(previous, goals) or 0):
                out.append((snap.minute, side, round(jump, 2)))
    return out


def has_danger(snapshots: list[Any]) -> bool:
    """A fonte entrega os chutes de dentro da área (a Sportmonks grátis não): sem eles, o APPM próprio não existe."""
    return any(_has(s, "shots_in_box") for s in snapshots)


def _delta(previous: Any, snap: Any, side: str, key: str) -> int:
    return int(_stat(snap, side, key) - (_stat(previous, side, key) if previous is not None else 0.0))


def last_players(snapshots: list[Any]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Jogadores e formações da foto mais recente que os trouxe."""
    for snap in list(reversed(sorted(snapshots, key=lambda s: s.minute))):
        players = _players(snap)
        if players:
            formation = (snap.stats or {}).get("formation")
            return players, formation if isinstance(formation, dict) else {}
    return {}, {}


def _players(snap: Any) -> dict[str, dict[str, Any]]:
    players = (snap.stats or {}).get("players") if snap is not None else None
    return players if isinstance(players, dict) else {}


def shooters(
    before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]], side: str, key: str
) -> tuple[str, ...]:
    """Jogadores do time cujo total de chutes (`sh`) ou chutes no gol (`sho`) subiu entre as duas fotos."""
    names: list[str] = []
    for pid, p in after.items():
        if p.get("side") != side:
            continue
        gained = int(p.get(key) or 0) - int((before.get(pid) or {}).get(key) or 0)
        names.extend([str(p.get("name") or "?")] * max(0, gained))
    return tuple(names)


def actions(snapshots: list[Any]) -> list[Action]:
    """Lances novos entre fotos consecutivas. Primeira foto depois do minuto 5: vira só linha de base."""
    ordered = sorted(snapshots, key=lambda s: s.minute)
    if not ordered:
        return []
    out: list[Action] = []
    previous = None if ordered[0].minute <= pressure.FIRST_SNAPSHOT_GRACE else ordered[0]
    # Os jogadores só são gravados quando algum número de lance muda: sem bloco na foto, valem os últimos conhecidos.
    known = _players(previous)
    for snap in ordered if previous is None else ordered[1:]:
        current = _players(snap) or known
        for side in SIDES:
            on, total, corners = (_delta(previous, snap, side, key) for key in ("shots_on", "shots", "corners"))
            on_by = shooters(known, current, side, "sho")
            all_by = list(shooters(known, current, side, "sh"))
            for name in on_by:  # quem chutou no gol sai da lista dos chutes, sobra quem chutou para fora
                if name in all_by:
                    all_by.remove(name)
            for kind, count, who in (
                ("shot_on", on, on_by),
                ("shot_off", total - on, tuple(all_by)),
                ("corner", corners, ()),
            ):
                if count > 0:
                    out.append(Action(snap.minute, side, kind, count, who))
        previous, known = snap, current
    return out


def recent_possession(snapshots: list[Any]) -> list[tuple[int, float]]:
    """(minuto, posse do mandante nos ~5 minutos anteriores, em %)."""
    ordered = [s for s in sorted(snapshots, key=lambda s: s.minute) if _has(s, "possession")]
    out: list[tuple[int, float]] = []
    for j, snap in enumerate(ordered):
        earlier = [s for s in ordered[:j] if s.minute <= snap.minute - RECENT_POSSESSION_MINUTES]
        if not earlier or snap.minute <= 0:
            continue
        base = earlier[-1]
        span = snap.minute - base.minute
        value = (
            _stat(snap, "home", "possession") * snap.minute - _stat(base, "home", "possession") * base.minute
        ) / span
        out.append((snap.minute, round(min(100.0, max(0.0, value)), 1)))
    return out


def peaks(series: list[pressure.PressurePoint]) -> list[tuple[int, str]]:
    """Minutos (a partir do 15) em que um time passou de 30 e ficou 1,5 desvio acima da própria média no jogo."""
    out: list[tuple[int, str]] = []
    for side in SIDES:
        values = [getattr(p, side) for p in series]
        if len(values) < 10:
            continue
        threshold = max(PEAK_MIN_LEVEL, statistics.fmean(values) + PEAK_SD * statistics.pstdev(values))
        out.extend((p.minute, side) for p in series if p.minute >= PEAK_FROM_MINUTE and getattr(p, side) >= threshold)
    return sorted(out)


def strong_pressure(series: list[pressure.PressurePoint]) -> str | None:
    """Nos últimos 15 minutos: 7 minutos com 40+ ou 5 com 50+ (adaptado da ideia de "Forte Pressão")."""
    if not series:
        return None
    last = series[-1].minute
    window = [p for p in series if p.minute > last - STRONG_WINDOW]
    for side in SIDES:
        values = [getattr(p, side) for p in window]
        if (
            sum(v >= STRONG_LEVEL for v in values) >= STRONG_MINUTES
            or sum(v >= STRONG_HIGH_LEVEL for v in values) >= STRONG_HIGH_MINUTES
        ):
            return side
    return None


def superiority(series: list[pressure.PressurePoint]) -> str | None:
    """Pressão média no jogo 15+ pontos acima da do adversário, a partir do minuto 15."""
    if not series or series[-1].minute < SUPERIORITY_FROM_MINUTE:
        return None
    home = statistics.fmean(p.home for p in series)
    away = statistics.fmean(p.away for p in series)
    if home - away >= SUPERIORITY_GAP:
        return "home"
    if away - home >= SUPERIORITY_GAP:
        return "away"
    return None


def _value_at(snaps: list[Any], minute: int, side: str, key: str) -> float:
    """Total acumulado na última foto até o minuto (0 antes do jogo)."""
    before = [s for s in snaps if s.minute <= minute]
    return _stat(before[-1], side, key) if before else 0.0


def windows(snapshots: list[Any], series: list[pressure.PressurePoint]) -> list[dict[str, Any]]:
    """Números por período, só com o que aconteceu dentro dele."""
    snaps = sorted(snapshots, key=lambda s: s.minute)
    if not snaps:
        return []
    last = snaps[-1].minute
    spans = [("all", "Tudo", 0, last), ("1H", "1º tempo", 0, min(last, 45))]
    if last > 45:
        spans.append(("2H", "2º tempo", 45, last))
    spans.append(("last15", "Últimos 15'", max(0, last - 15), last))
    holes = gaps(snaps)
    out = []
    for key, label, start, end in spans:
        if end <= start:
            continue
        points = [p for p in series if start < p.minute <= end]
        p_home = statistics.fmean(p.home for p in points) if points else 0.0
        p_away = statistics.fmean(p.away for p in points) if points else 0.0
        stats: dict[str, list[float]] = {}
        for stat in ("xg", "shots", "shots_on", "corners"):
            if any(_has(s, stat) for s in snaps):
                stats[stat] = [
                    round(_value_at(snaps, end, side, stat) - _value_at(snaps, start, side, stat), 2) for side in SIDES
                ]
        possession = None
        if any(_has(s, "possession") for s in snaps):
            p_end, p_start = _value_at(snaps, end, "home", "possession"), _value_at(snaps, start, "home", "possession")
            home_share = (p_end * end - p_start * start) / (end - start)
            possession = round(min(100.0, max(0.0, home_share)), 1)
        out.append(
            {
                "key": key,
                "label": label,
                "pressure": [round(p_home, 1), round(p_away, 1)],
                "dominance": round(p_home / (p_home + p_away), 3) if p_home + p_away > 0 else None,
                "stats": stats,
                "possession_home": possession,
                # trecho sem fotos dentro do período: os números valem, mas não se sabe quando aconteceram
                "incomplete": any(a < end and b > start for a, b in holes),
            }
        )
    return out


# --- Buracos na coleta (03/12/2026) ---------------------------------------------------------------------------------
# Em 03/12 a bateria do notebook acabou e o Tottenham × Fulham ficou sem fotos do minuto 14 ao 88. A pressão e os lances
# entre duas fotos são repartidos pelos minutos do meio, o que desenhou um platô falso e "5 escanteios aos 88'". Os
# buracos são só para a exibição: os protocolos já exigem foto recente e não mudam (índice congelado no hash).
GAP_MINUTES = 4  # entre duas fotos com a bola rolando (a fonte manda uma por minuto)
BREAK_STATUSES = {"HT", "BT", "P", "INT", "SUSP"}


def gaps(snapshots: list[Any]) -> list[tuple[int, int]]:
    """(minuto da última foto antes, minuto da primeira depois) de cada trecho sem fotos com a bola rolando."""
    ordered = sorted(snapshots, key=lambda s: (s.minute, s.captured_at))
    out: list[tuple[int, int]] = []
    for previous, snap in zip(ordered, ordered[1:], strict=False):
        if getattr(previous, "status", None) in BREAK_STATUSES or getattr(snap, "status", None) in BREAK_STATUSES:
            continue
        if snap.minute - previous.minute >= GAP_MINUTES:
            out.append((int(previous.minute), int(snap.minute)))
    return out


def gap_minutes(found: list[tuple[int, int]]) -> int:
    return sum(b - a - 1 for a, b in found)
