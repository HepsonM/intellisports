"""Aviso pessoal no WhatsApp pela Stevo (pedido do usuário, 26/12/2026): cada entrada e cada resultado chegam no
WhatsApp do próprio usuário, na hora em que o sistema registra.

- **Só para o usuário** (regra 10: nada de publicar sinais): o destino cadastrado é o número dele ou um grupo só dele.
  Toda mensagem leva o aviso "estudo no papel, não é recomendação".
- **O que vai:** entradas ao vivo (uma mensagem cada) e o resultado; o Diário do sistema (um resumo por rodada de
  decisões, para não mandar dezenas de mensagens às 12:00) e os resultados dele; as múltiplas e os resultados.
- **Só o que é novo:** entradas registradas nos últimos 30 min. Resultado só das entradas que já foram avisadas, para
  que ligar o aviso não despeje o histórico do dia.
- **Uma vez só:** a tabela `whatsapp_sent` guarda a chave de cada aviso, e a Stevo recebe uma `Idempotency-Key`
  (repetir a requisição não reenvia).
- **Nunca derruba o coletor:** falha de rede, limite ou instância desconectada ficam para a volta seguinte; erro
  permanente (chave recusada, destino inválido) é anotado e não repete. Chave e destino nunca vão para o log.
- **Pouco volume:** no máximo 8 mensagens por volta, com 3 s entre elas (envio não oficial: rajadas aumentam o risco de
  bloqueio do número).
"""

import logging
import time
import urllib.parse
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from intellisports.config import Settings
from intellisports.models import (
    AlertEvent,
    AlertRule,
    Match,
    MultipleEntry,
    PreliveJournalEntry,
    Team,
    WhatsappSent,
    as_utc,
)
from intellisports.services import alerts, journal, multiples, prelive_journal
from intellisports.services.connections import STEVO, STEVO_BASE_URL
from intellisports.services.credentials import load_values
from intellisports.services.http import HttpNetworkError, HttpResponse, post_json

logger = logging.getLogger("intellisports.whatsapp")

WINDOW = timedelta(minutes=30)  # entradas mais velhas que isso não são avisadas (coletor parado, aviso recém-ligado)
RESULT_WINDOW = timedelta(days=2)  # resultados de entradas avisadas até 2 dias atrás
MAX_PER_RUN = 8
SPACING_SECONDS = 3.0
DISCLAIMER = "_Estudo no papel, não é recomendação._"
BR = ZoneInfo("America/Sao_Paulo")
# Erros que não adianta repetir: a chave, a instância ou o destino estão errados.
PERMANENT = {400, 401, 403, 404, 422}


@dataclass(frozen=True)
class Message:
    keys: tuple[str, ...]  # tudo o que esta mensagem avisa (um resumo do Diário avisa várias entradas)
    text: str


def _num(value: float, places: int = 2) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def _line(value: float | None) -> str:
    return "" if value is None else f"{value:g}".replace(".", ",")


def _units(profit: float | None) -> str:
    if profit is None:
        return "0 u"
    return f"{'+' if profit > 0 else ''}{_num(profit)} u"


def _hour(moment: datetime) -> str:
    return as_utc(moment).astimezone(BR).strftime("%H:%M")


def _names(db: Session, match_ids: set[int]) -> dict[int, tuple[str, str]]:
    if not match_ids:
        return {}
    home, away = aliased(Team), aliased(Team)
    rows = db.execute(
        select(Match.id, home.name, away.name)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(Match.id.in_(match_ids))
    ).all()
    return {match_id: (h, a) for match_id, h, a in rows}


def _sides(label: str, names: tuple[str, str]) -> str:
    """ "Mandante +1" vira "Bolton +1": o nome do time no lugar de mandante e visitante."""
    return label.replace("Mandante", names[0]).replace("Visitante", names[1])


def _sent_keys(db: Session, keys: list[str]) -> set[str]:
    if not keys:
        return set()
    return set(db.scalars(select(WhatsappSent.key).where(WhatsappSent.key.in_(keys))))


def _ok_keys(db: Session, prefix: str, since: datetime) -> set[str]:
    return set(
        db.scalars(
            select(WhatsappSent.key).where(
                WhatsappSent.key.like(f"{prefix}:%"), WhatsappSent.ok.is_(True), WhatsappSent.sent_at >= since
            )
        )
    )


# --- ao vivo -------------------------------------------------------------------------------------------------------


def _alert_entry_text(event: AlertEvent, rule: str, names: tuple[str, str]) -> str:
    market = alerts.TARGETS.get(event.market or "", event.market or "mercado")
    detail = market
    if event.line is not None:
        detail += f" (linha {_line(event.line)})"
    if event.side in ("home", "away") and event.market in alerts.SIDE_TARGETS:
        detail += f": {names[0] if event.side == 'home' else names[1]}"
    odd = f" @ {_num(event.odd)}" if event.odd else ""
    return (
        f"🟢 *Entrada ao vivo*\n"
        f"{names[0]} {event.home_goals} × {event.away_goals} {names[1]} · {event.minute}'\n"
        f"{rule}\n"
        f"{detail}{odd}\n\n{DISCLAIMER}"
    )


def _live_entries(db: Session, now: datetime) -> list[Message]:
    rows = db.execute(
        select(AlertEvent, AlertRule.name)
        .join(AlertRule, AlertRule.id == AlertEvent.rule_id)
        .where(AlertEvent.at >= now - WINDOW)
        .order_by(AlertEvent.id)
    ).all()
    sent = _sent_keys(db, [f"alert:{event.id}" for event, _ in rows])
    fresh = [(event, rule) for event, rule in rows if f"alert:{event.id}" not in sent]
    names = _names(db, {event.match_id for event, _ in fresh})
    return [
        Message((f"alert:{event.id}",), _alert_entry_text(event, rule, names.get(event.match_id, ("?", "?"))))
        for event, rule in fresh
    ]


RESULT_ICON = {"ganhou": "✅", "meio ganho": "✅", "perdeu": "❌", "meia perda": "❌", "devolvida": "↩️"}


def _live_results(db: Session, now: datetime) -> list[Message]:
    announced = _ok_keys(db, "alert", now - RESULT_WINDOW)
    if not announced:
        return []
    done = _sent_keys(db, [k.replace("alert:", "alert_result:") for k in announced])
    waiting = {int(k.split(":")[1]) for k in announced if k.replace("alert:", "alert_result:") not in done}
    if not waiting:
        return []
    rows = db.execute(
        select(AlertEvent.at, AlertRule.user_id)
        .join(AlertRule, AlertRule.id == AlertEvent.rule_id)
        .where(AlertEvent.id.in_(waiting))
    ).all()
    if not rows:
        return []
    since = min(as_utc(at) for at, _ in rows) - timedelta(minutes=1)
    messages = []
    for user_id in {uid for _, uid in rows}:
        for entry in journal.entries(db, user_id, since=since, limit=500):
            if entry.id not in waiting or entry.status in ("pendente", "sem odd"):
                continue
            icon = RESULT_ICON.get(entry.status, "•")
            text = (
                f"{icon} *{entry.status.capitalize()}* {_units(entry.profit)}\n"
                f"{entry.home} × {entry.away}\n"
                f"{entry.rule}\n" + (f"{entry.decided_text}\n" if entry.decided_text else "") + f"\n{DISCLAIMER}"
            )
            messages.append(Message((f"alert_result:{entry.id}",), text))
    return messages


# --- Diário pré-live -------------------------------------------------------------------------------------------------


def _journal_entries(db: Session, now: datetime) -> list[Message]:
    rows = list(
        db.scalars(
            select(PreliveJournalEntry)
            .where(PreliveJournalEntry.method == "system", PreliveJournalEntry.decided_at >= now - WINDOW)
            .order_by(PreliveJournalEntry.kickoff, PreliveJournalEntry.match_id, PreliveJournalEntry.id)
        )
    )
    sent = _sent_keys(db, [f"journal:{row.id}" for row in rows])
    fresh = [row for row in rows if f"journal:{row.id}" not in sent]
    if not fresh:
        return []
    names = _names(db, {row.match_id for row in fresh})
    lines = []
    for row in fresh:
        teams = names.get(row.match_id, ("?", "?"))
        market = prelive_journal.market_name(row.market)
        lines.append(
            f"• {_hour(row.kickoff)} {teams[0]} × {teams[1]}\n"
            f"   {market}: {_sides(row.selection_label, teams)} @ {_num(row.odd)} ({row.book})"
        )
    title = "📋 *Diário: entrada registrada*" if len(fresh) == 1 else f"📋 *Diário: {len(fresh)} entradas registradas*"
    text = f"{title}\n1 unidade cada\n\n" + "\n".join(lines) + f"\n\n{DISCLAIMER}"
    return [Message(tuple(f"journal:{row.id}" for row in fresh), text)]


def _journal_results(db: Session, now: datetime) -> list[Message]:
    announced = {int(k.split(":")[1]) for k in _ok_keys(db, "journal", now - RESULT_WINDOW)}
    if not announced:
        return []
    rows = list(
        db.scalars(
            select(PreliveJournalEntry)
            .where(PreliveJournalEntry.id.in_(announced), PreliveJournalEntry.settled_at.is_not(None))
            .order_by(PreliveJournalEntry.kickoff, PreliveJournalEntry.id)
        )
    )
    done = _sent_keys(db, [f"journal_result:{row.id}" for row in rows])
    fresh = [row for row in rows if f"journal_result:{row.id}" not in done]
    if not fresh:
        return []
    names = _names(db, {row.match_id for row in fresh})
    lines, total = [], 0.0
    for row in fresh:
        teams = names.get(row.match_id, ("?", "?"))
        if row.void:
            icon, result = "↩️", "devolvida"
        else:
            icon = "✅" if (row.profit or 0) > 0 else ("❌" if (row.profit or 0) < 0 else "↩️")
            result = _units(row.profit)
        total += row.profit or 0.0
        lines.append(f"{icon} {teams[0]} × {teams[1]}: {_sides(row.selection_label, teams)} · {result}")
    head = "📋 *Diário: resultado*" if len(fresh) == 1 else f"📋 *Diário: {len(fresh)} resultados*"
    text = f"{head}\n\n" + "\n".join(lines) + f"\n\nNesta leva: {_units(total)}\n\n{DISCLAIMER}"
    return [Message(tuple(f"journal_result:{row.id}" for row in fresh), text)]


# --- múltiplas -------------------------------------------------------------------------------------------------------


def _leg_text(leg: dict[str, Any], names: dict[int, tuple[str, str]]) -> str:
    teams = names.get(int(leg.get("match_id") or 0), ("?", "?"))
    label = str(leg.get("selection_label") or leg.get("label") or "")
    market = prelive_journal.market_name(str(leg.get("market") or ""))
    odd = leg.get("odd")
    return f"• {teams[0]} × {teams[1]}: {market}, {_sides(label, teams)}" + (
        f" @ {_num(float(odd))}" if isinstance(odd, (int, float)) else ""
    )


def _multiples_entries(db: Session, now: datetime) -> list[Message]:
    rows = list(
        db.scalars(select(MultipleEntry).where(MultipleEntry.decided_at >= now - WINDOW).order_by(MultipleEntry.id))
    )
    sent = _sent_keys(db, [f"multiple:{row.id}" for row in rows])
    fresh = [row for row in rows if f"multiple:{row.id}" not in sent]
    names = _names(db, {int(leg.get("match_id") or 0) for row in fresh for leg in row.legs})
    messages = []
    for row in fresh:
        family = multiples.FAMILIES.get(row.family, row.family)
        legs = "\n".join(_leg_text(leg, names) for leg in row.legs)
        text = (
            f"🎯 *{family}* #{row.id}\n"
            f"Primeiro jogo às {_hour(row.first_kickoff)} · odd total {_num(row.odd)} · 1 unidade\n\n"
            f"{legs}\n\n{DISCLAIMER}"
        )
        messages.append(Message((f"multiple:{row.id}",), text))
    return messages


def _multiples_results(db: Session, now: datetime) -> list[Message]:
    announced = {int(k.split(":")[1]) for k in _ok_keys(db, "multiple", now - RESULT_WINDOW)}
    if not announced:
        return []
    rows = list(
        db.scalars(select(MultipleEntry).where(MultipleEntry.id.in_(announced), MultipleEntry.settled_at.is_not(None)))
    )
    done = _sent_keys(db, [f"multiple_result:{row.id}" for row in rows])
    messages = []
    for row in rows:
        if f"multiple_result:{row.id}" in done:
            continue
        family = multiples.FAMILIES.get(row.family, row.family)
        if row.void:
            head = f"↩️ *Devolvida* · {family} #{row.id}"
        else:
            icon = "✅" if (row.profit or 0) > 0 else "❌"
            head = (
                f"{icon} *{'Ganhou' if (row.profit or 0) > 0 else 'Perdeu'}* {_units(row.profit)} · {family} #{row.id}"
            )
        messages.append(Message((f"multiple_result:{row.id}",), f"{head}\nOdd {_num(row.odd)}\n\n{DISCLAIMER}"))
    return messages


# --- envio ------------------------------------------------------------------------------------------------------------


def pending(db: Session, now: datetime) -> list[Message]:
    """O que ainda não foi avisado, na ordem: entradas ao vivo primeiro (o minuto importa), depois os resultados."""
    return [
        *_live_entries(db, now),
        *_multiples_entries(db, now),
        *_journal_entries(db, now),
        *_live_results(db, now),
        *_journal_results(db, now),
        *_multiples_results(db, now),
    ]


def deliver(
    values: dict[str, str], message: Message, send: Callable[..., HttpResponse] = post_json
) -> tuple[bool | None, str]:
    """(enviado?, detalhe). None = falha passageira (tentar na próxima volta)."""
    url = f"{STEVO_BASE_URL}/instances/{urllib.parse.quote(values['instance_id'])}/messages"
    idem = "intellisports-" + str(uuid.uuid5(uuid.NAMESPACE_URL, "|".join(message.keys)))
    try:
        response = send(
            url,
            {"to": values["to"], "text": message.text},
            headers={"Authorization": f"Bearer {values['api_key']}", "Idempotency-Key": idem},
        )
    except HttpNetworkError:
        return None, "rede"
    if response.status in (200, 201):
        return True, "enviada"
    code = str((response.body or {}).get("error", {}).get("code", "")) if isinstance(response.body, dict) else ""
    if response.status in PERMANENT:
        return False, f"recusada {response.status} {code}"[:80]
    return None, f"falha {response.status} {code}"[:80]  # 409 desconectada, 429 limite, 5xx: tenta de novo


def run(
    db: Session,
    settings: Settings,
    now: datetime,
    send: Callable[..., HttpResponse] = post_json,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Envia o que estiver pendente. Devolve quantas mensagens saíram."""
    values = load_values(db, settings, STEVO)
    if not values or not all(values.get(k) for k in ("api_key", "instance_id", "to")):
        return 0
    sent = 0
    for index, message in enumerate(pending(db, now)[:MAX_PER_RUN]):
        if index:
            sleep(SPACING_SECONDS)
        ok, detail = deliver(values, message, send)
        if ok is None:
            logger.warning("aviso no WhatsApp adiado", extra={"detail": detail})
            break
        for key in message.keys:
            db.merge(WhatsappSent(key=key, sent_at=now, ok=ok, detail=detail))
        db.commit()
        sent += int(ok)
        if not ok:
            logger.warning("aviso no WhatsApp recusado", extra={"detail": detail})
    return sent


def run_safely(db: Session, settings: Settings, now: datetime) -> int:
    try:
        return run(db, settings, now)
    except Exception:
        db.rollback()
        logger.exception("falha no aviso do WhatsApp")
        return 0
