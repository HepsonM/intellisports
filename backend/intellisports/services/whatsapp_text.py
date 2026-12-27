"""Textos das mensagens do WhatsApp (pedido do usuário, 27/12/2026): cada entrada diz, em português claro, o que é, o
tipo de mercado e o porquê, com os números que existiam no momento da decisão.

- **Ao vivo:** as condições da regra no minuto do disparo (a lista de checagem da ficha do jogo, `alerts.progress`,
  com as fotos até aquele minuto) e os números do jogo nesse minuto.
- **Pré-jogo:** a média dos últimos 10 jogos no mesmo mando, o árbitro (cartões), o esperado pelo modelo e a linha
  "por que vale" (a odd paga mais que a justa estimada). Sem a casa e sem "modelo × casa", a pedido do usuário; a linha
  do preço fica porque, sem ela, o motivo pode parecer o contrário da entrada (ex.: o time com menos cartões na média).

Só descreve: nada aqui decide entrada nem muda regra. Qualquer falha devolve None e a mensagem sai no formato simples.
"""

import logging
import re
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.models import AlertEvent, LineProjection, LiveEvent, LiveSnapshot, Match, PreliveJournalEntry
from intellisports.services import alerts, explore, grid_lines, live_insights, pressure

logger = logging.getLogger("intellisports.whatsapp")

DISCLAIMER = "_Estudo no papel, não é recomendação._"
LAST_GAMES = 10
MIN_REFEREE_GAMES = 3

BASES = {  # base do mercado: (emoji, título, plural, singular)
    "cards": ("🟨", "CARTÕES", "cartões", "cartão"),
    "corners": ("🚩", "ESCANTEIOS", "escanteios", "escanteio"),
    "goals": ("⚽", "GOLS", "gols", "gol"),
    "shots_on": ("🥅", "CHUTES NO GOL", "chutes no gol", "chute no gol"),
}
MARKET_BASE = {
    "cards_ah": "cards",
    "corners_ah": "corners",
    "corners_1x2": "corners",
    "home_cards": "cards",
    "away_cards": "cards",
    "home_corners": "corners",
    "away_corners": "corners",
    "cards": "cards",
    "corners": "corners",
    "shots_on": "shots_on",
    "home_goals": "goals",
    "away_goals": "goals",
}


def _br(value: float, places: int = 2) -> str:
    text = f"{value:.{places}f}".rstrip("0").rstrip(".") if places else f"{value:.0f}"
    return text.replace(".", ",") or "0"


def _avg(value: float, plural: str, singular: str) -> str:
    """Média com uma casa ("1,0 cartão", "2,4 cartões")."""
    return f"{value:.1f}".replace(".", ",") + " " + (singular if round(value, 1) == 1 else plural)


def _fixed(value: float, places: int) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def _num(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _count(n: int, plural: str, singular: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


# --- o que é a entrada ------------------------------------------------------------------------------------------------


def handicap_phrase(team: str, opp: str, line: float, plural: str, singular: str) -> tuple[str, str | None]:
    """(frase da entrada, observação da devolução) do handicap asiático `team` `line` contra `opp`."""
    if round(line * 4) % 2:  # quarto de linha (x,25 / x,75): metade em cada linha vizinha
        low, high = line - 0.25, line + 0.25
        return (
            f"{team} {_br(line)} no handicap de {plural} contra {opp}",
            f"Linha dividida: metade da aposta em {_br(low)} e metade em {_br(high)}.",
        )
    if line == int(line):
        n = abs(int(line))
        if n == 0:
            return f"{team} tem mais {plural} que {opp}", "Se empatar, devolve."
        if line < 0:
            return (
                f"{team} tem {n + 1} ou mais {plural} a mais que {opp}",
                f"Se tiver exatamente {n} a mais, devolve.",
            )
        if n == 1:
            return f"{team} empata ou tem mais {plural} que {opp}", "Se ficar 1 atrás, devolve."
        return (
            f"{team} fica no máximo {_count(n - 1, plural, singular)} atrás de {opp}",
            f"Se ficar exatamente {n} atrás, devolve.",
        )
    k = int(abs(line))  # meia linha: sem devolução
    if line < 0:
        if k == 0:
            return f"{team} tem mais {plural} que {opp}", None
        return f"{team} tem {k + 1} ou mais {plural} a mais que {opp}", None
    if k == 0:
        return f"{team} empata ou tem mais {plural} que {opp}", None
    return f"{team} fica no máximo {_count(k, plural, singular)} atrás de {opp}", None


_LINE = re.compile(r"([+-]?\d+(?:,\d+)?)\s*$")


def _label_line(label: str) -> float | None:
    found = _LINE.search(label)
    return float(found.group(1).replace(",", ".")) if found else None


def describe_pick(entry: PreliveJournalEntry, names: tuple[str, str]) -> tuple[str, str, str | None, str]:
    """(cabeçalho com emoji, frase da entrada, observação, tipo de mercado)."""
    base = MARKET_BASE.get(entry.market, "")
    emoji, title, plural, singular = BASES.get(base, ("📌", entry.market.upper(), "eventos", "evento"))
    home, away = names
    team, opp = (home, away) if entry.side == "home" else (away, home)
    market = entry.market
    if market.endswith("_ah"):
        line = _label_line(entry.selection_label)
        if line is None:
            line = entry.line or 0.0
        phrase, note = handicap_phrase(team, opp, line, plural, singular)
        sign = "+" if line > 0 else ""
        return f"{emoji} {title}", phrase, note, f"Handicap asiático de {plural} · {team} {sign}{_br(line)}"
    if market.endswith("_1x2"):
        if entry.side == "draw":
            return (
                f"{emoji} {title}",
                f"Mesmo número de {plural} para os dois times",
                None,
                f"Resultado (1x2) de {plural}",
            )
        return f"{emoji} {title}", f"{team} tem mais {plural} que {opp}", None, f"Resultado (1x2) de {plural}"
    if entry.line is not None and entry.side in ("over", "under"):
        more = "Mais" if entry.side == "over" else "Menos"
        if market.startswith(("home_", "away_")):
            owner = home if market.startswith("home_") else away
            return (
                f"{emoji} {title}",
                f"{owner} com {more.lower()} de {_br(entry.line)} {plural}",
                None,
                f"Mais/menos de {plural} do {owner}",
            )
        return (
            f"{emoji} {title}",
            f"{more} de {_br(entry.line)} {plural} no jogo",
            None,
            f"Mais/menos de {plural} no jogo",
        )
    label = entry.selection_label.replace("Mandante", home).replace("Visitante", away)
    return f"{emoji} {title}", label, None, title.capitalize()


# --- por quê (pré-jogo) -----------------------------------------------------------------------------------------------


def _side_counts(match: Match, base: str, side: str) -> int | None:
    if base == "cards":
        yellow = match.home_yellow if side == "home" else match.away_yellow
        red = match.home_red if side == "home" else match.away_red
        return None if yellow is None else yellow + (red or 0)
    if base == "corners":
        return match.home_corners if side == "home" else match.away_corners
    if base == "shots_on":
        return match.home_shots_on_target if side == "home" else match.away_shots_on_target
    if base == "goals":
        return match.home_goals if side == "home" else match.away_goals
    return None


def team_average(db: Session, team_id: int, side: str, base: str, before: datetime) -> tuple[float, int] | None:
    """Média do time nos últimos 10 jogos encerrados no mesmo mando, antes do jogo (só o passado)."""
    column = Match.home_team_id if side == "home" else Match.away_team_id
    rows = db.scalars(
        select(Match)
        .where(column == team_id, Match.kickoff_utc < before, Match.status == "finished")
        .order_by(Match.kickoff_utc.desc())
        .limit(LAST_GAMES * 2)
    )
    values = [v for v in (_side_counts(m, base, side) for m in rows) if v is not None][:LAST_GAMES]
    if len(values) < 3:
        return None
    return sum(values) / len(values), len(values)


def referee_average(db: Session, referee: str, before: datetime) -> tuple[float, int] | None:
    total = (
        func.coalesce(Match.home_yellow, 0)
        + func.coalesce(Match.away_yellow, 0)
        + func.coalesce(Match.home_red, 0)
        + func.coalesce(Match.away_red, 0)
    )
    avg, games = db.execute(
        select(func.avg(total), func.count()).where(
            Match.referee == referee, Match.kickoff_utc < before, Match.home_yellow.is_not(None)
        )
    ).one()
    if not games or games < MIN_REFEREE_GAMES or avg is None:
        return None
    return float(avg), int(games)


def _expected(db: Session, match_id: int, base: str) -> tuple[float, float] | None:
    home = db.get(LineProjection, (match_id, f"home_{base}"))
    away = db.get(LineProjection, (match_id, f"away_{base}"))
    if home is None or away is None:
        return None
    return home.lam, away.lam


def prelive_reasons(db: Session, entry: PreliveJournalEntry, match: Match, names: tuple[str, str]) -> list[str]:
    base = MARKET_BASE.get(entry.market, "")
    _, _, plural, singular = BASES.get(base, ("", "", "eventos", "evento"))
    lines = []
    for side, team_id, where in (("home", match.home_team_id, "em casa"), ("away", match.away_team_id, "fora")):
        found = team_average(db, team_id, side, base, entry.kickoff)
        if found:
            avg, n = found
            label = names[0] if side == "home" else names[1]
            lines.append(f"• {label} {where}: {_avg(avg, plural, singular)} por jogo (últimos {n})")
    if base == "cards" and match.referee:
        ref = referee_average(db, match.referee, entry.kickoff)
        if ref:
            lines.append(
                f"• 👨‍⚖️ Árbitro {match.referee}: {_avg(ref[0], 'cartões', 'cartão')} por jogo ({ref[1]} jogos)"
            )
    expected = _expected(db, match.id, base)
    if expected:
        lines.append(f"➡️ Esperado: {names[0]} {_fixed(expected[0], 1)} × {_fixed(expected[1], 1)} {names[1]}")
    if entry.model and 0 < entry.model < 1:
        lines.append(
            f"💡 Por que vale: a odd {_num(entry.odd)} paga mais que a justa estimada ({_num(1 / entry.model)})"
        )
    return lines


def prelive_entry_text(db: Session, entry: PreliveJournalEntry, names: tuple[str, str], hour: str) -> str | None:
    try:
        match = db.get(Match, entry.match_id)
        if match is None:
            return None
        head, phrase, note, kind = describe_pick(entry, names)
        reasons = prelive_reasons(db, entry, match, names)
        lines = [
            "📋 *ENTRADA PRÉ-JOGO* @all",
            f"⚽ {names[0]} × {names[1]}",
            f"🏆 {explore.competition_name(match.league)} · 🕚 {hour}",
            "",
            f"*{head}*",
            f"👉 *{phrase}* · odd {_num(entry.odd)}",
        ]
        if note:
            lines.append(f"   _{note}_")
        lines.append(f"🔹 {kind}")
        if reasons:
            lines += ["", "📌 *Por quê*", *reasons]
        lines += ["", "1 unidade · " + DISCLAIMER]
        return "\n".join(lines)
    except Exception:
        logger.exception("texto da entrada pré-jogo")
        return None


def prelive_result_text(db: Session, entry: PreliveJournalEntry, names: tuple[str, str], result: str) -> str:
    """Resultado de uma entrada pré-jogo, com a contagem final do mercado quando houver."""
    base = MARKET_BASE.get(entry.market, "")
    emoji, _, plural, _ = BASES.get(base, ("📌", "", "", ""))
    lines = [f"{result} @all"]
    match = db.get(Match, entry.match_id)
    counts = None
    if match is not None and base:
        try:
            counts = grid_lines.actual_counts(db, match, base)
        except Exception:
            counts = None
    if counts:
        lines.append(f"{emoji} {plural.capitalize()}: {names[0]} {counts[0]} × {counts[1]} {names[1]}")
    else:
        lines.append(f"⚽ {names[0]} × {names[1]}")
    lines += ["", DISCLAIMER]
    return "\n".join(lines)


# --- ao vivo ---------------------------------------------------------------------------------------------------------


def _stat(snap: LiveSnapshot, side: str, key: str) -> float | None:
    value = ((snap.stats or {}).get(side) or {}).get(key)
    return float(value) if isinstance(value, int | float) else None


def _pair(snap: LiveSnapshot, key: str, places: int = 0, suffix: str = "") -> str | None:
    home, away = _stat(snap, "home", key), _stat(snap, "away", key)
    if home is None and away is None:
        return None
    return f"{_fixed(home or 0, places)}{suffix} × {_fixed(away or 0, places)}{suffix}"


def _appm10(snapshots: list[LiveSnapshot]) -> str | None:
    last = snapshots[-1]
    before = [s for s in snapshots if s.minute <= last.minute - 10]
    if not before:
        return None
    start = before[-1]
    minutes = max(last.minute - start.minute, 1)
    values = [
        (live_insights.danger(last, side) - live_insights.danger(start, side)) / minutes for side in ("home", "away")
    ]
    return f"{_fixed(values[0], 2)} × {_fixed(values[1], 2)}"


def live_context(db: Session, event: AlertEvent, rule_config: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(condições da regra no minuto do disparo, números do jogo nesse minuto). Só fotos até o disparo."""
    match = db.get(Match, event.match_id)
    if match is None:
        return [], []
    snapshots = list(
        db.scalars(
            select(LiveSnapshot)
            .where(
                LiveSnapshot.match_id == match.id,
                LiveSnapshot.source == "api_football",
                LiveSnapshot.captured_at <= event.at,
            )
            .order_by(LiveSnapshot.captured_at)
        )
    )
    if not snapshots:
        return [], []
    points = pressure.series(pressure.snapshot_points(snapshots))
    events = [
        e
        for e in db.scalars(select(LiveEvent).where(LiveEvent.match_id == match.id, LiveEvent.source == "api_football"))
        if e.minute <= event.minute
    ]
    reasons: list[str] = []
    try:
        config = alerts.RuleConfig.model_validate(rule_config)
        favorite = alerts.favorite_of(db, match) if (config.scenarios or config.pressure_side == "favorite") else None
        state = alerts.progress(config, snapshots, points, events, favorite=favorite or "unknown")
        if state is not None:
            reasons = [f"{'✅' if ok else '▫️'} {text}" for text, ok in state.items]
    except Exception:
        logger.exception("condições da regra no disparo")
    last = snapshots[-1]
    numbers = []
    if points:
        p = points[-1]
        numbers.append(f"🔥 Pressão: {_br(p.home, 0)} × {_br(p.away, 0)}")
    for emoji, label, key, places, suffix in (
        ("🥅", "Chutes no gol", "shots_on", 0, ""),
        ("👟", "Chutes", "shots", 0, ""),
        ("🚩", "Escanteios", "corners", 0, ""),
        ("📈", "xG", "xg", 2, ""),
        ("🕹️", "Posse", "possession", 0, "%"),
    ):
        pair = _pair(last, key, places, suffix)
        if pair:
            numbers.append(f"{emoji} {label}: {pair}")
    appm = _appm10(snapshots)
    if appm:
        numbers.append(f"⚡ APPM 10': {appm}")
    return reasons, numbers


def live_entry_text(
    db: Session, event: AlertEvent, rule: str, rule_config: dict[str, Any], names: tuple[str, str], result: str | None
) -> str | None:
    try:
        match = db.get(Match, event.match_id)
        target = alerts.TARGETS.get(event.market or "", event.market or "mercado")
        if event.line is not None:
            target += f" (linha {_br(event.line, 2)})"
        if event.side in ("home", "away") and event.market in alerts.SIDE_TARGETS:
            target += f": {names[0] if event.side == 'home' else names[1]}"
        reasons, numbers = live_context(db, event, rule_config)
        league = explore.competition_name(match.league) if match is not None else ""
        lines = [
            "🟢 *ENTRADA AO VIVO* @all",
            f"⚽ {names[0]} {event.home_goals} × {event.away_goals} {names[1]}",
            f"🏆 {league} · ⏱️ {event.minute}'",
            "",
            f"🎯 *{target}*",
        ]
        if event.odd:
            lines.append(f"💰 Odd {_num(event.odd)}")
        if result:
            lines += ["", result]
        if reasons:
            lines += ["", f"✅ *Por que entrou* · {rule}", *reasons]
        else:
            lines += ["", f"📏 Regra: {rule}"]
        if numbers:
            lines += ["", f"📊 *No minuto {event.minute}'* ({names[0]} × {names[1]})", *numbers]
        lines += ["", "1 unidade · " + DISCLAIMER]
        return "\n".join(lines)
    except Exception:
        logger.exception("texto da entrada ao vivo")
        return None
