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
- **Resultado junto da entrada** (pedido do usuário, 27/12/2026): cada envio leva um id escolhido por nós e guardado.
  O resultado de uma entrada ao vivo **edita** a mensagem dela quando sai até 14 min depois (o WhatsApp só deixa editar
  até 15 min); depois disso, e no Diário e nas múltiplas, vai como **resposta citando** a entrada. Editar e citar usam
  o servidor da instância (SM v2), com o endereço e o token lidos da API geral da Stevo a cada volta que precisa
  (nunca gravados nem no log). Se isso falhar, o resultado sai como mensagem simples, como antes.
"""

import logging
import time
import urllib.parse
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from intellisports.config import Settings
from intellisports.domain import markets as market_families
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
from intellisports.services import alerts, host_status, journal, multiples, prelive_journal, whatsapp_text
from intellisports.services.connections import STEVO, STEVO_BASE_URL
from intellisports.services.credentials import load_values
from intellisports.services.http import HttpNetworkError, HttpResponse, get_json, post_json

logger = logging.getLogger("intellisports.whatsapp")

WINDOW = timedelta(minutes=30)  # entradas mais velhas que isso não são avisadas (coletor parado, aviso recém-ligado)
RESULT_WINDOW = timedelta(days=2)  # resultados de entradas avisadas até 2 dias atrás
MAX_PER_RUN = 8
SPACING_SECONDS = 3.0
DISCLAIMER = "_Estudo no papel, não é recomendação._"
BR = ZoneInfo("America/Sao_Paulo")
# Erros que não adianta repetir: a chave, a instância ou o destino estão errados.
PERMANENT = {400, 401, 403, 404, 422}
EDIT_WINDOW = timedelta(minutes=14)  # o WhatsApp só aceita editar até 15 min depois do envio


@dataclass(frozen=True)
class Message:
    keys: tuple[str, ...]  # tudo o que esta mensagem avisa (um resumo do Diário avisa várias entradas)
    text: str
    edit: str | None = None  # id da mensagem a editar: `text` vira o novo texto dela
    reply_to: str | None = None  # id da mensagem a citar
    reply_text: str | None = None  # texto da resposta quando a edição não for possível (sem ele, `text`)
    mention_all: bool = False  # marca todos do grupo (entradas ao vivo, pedido do usuário em 27/12/2026)


def message_id(keys: tuple[str, ...]) -> str:
    """Id da mensagem no formato do WhatsApp Web ("3EB0" + 18 hex), sempre o mesmo para as mesmas chaves: repetir o
    envio depois de uma falha não cria outra mensagem."""
    return "3EB0" + uuid.uuid5(uuid.NAMESPACE_URL, "|".join(keys)).hex[:18].upper()


def _origins(db: Session, keys: list[str]) -> dict[str, WhatsappSent]:
    if not keys:
        return {}
    rows = db.scalars(select(WhatsappSent).where(WhatsappSent.key.in_(keys), WhatsappSent.ok.is_(True)))
    return {row.key: row for row in rows}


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


def _alert_entry_text(event: AlertEvent, rule: str, names: tuple[str, str], result: str | None = None) -> str:
    """Texto da entrada ao vivo; com `result`, o mesmo texto com o resultado embaixo (a edição da mensagem)."""
    market = alerts.TARGETS.get(event.market or "", event.market or "mercado")
    detail = market
    if event.line is not None:
        detail += f" (linha {_line(event.line)})"
    if event.side in ("home", "away") and event.market in alerts.SIDE_TARGETS:
        detail += f": {names[0] if event.side == 'home' else names[1]}"
    odd = f" @ {_num(event.odd)}" if event.odd else ""
    outcome = f"\n\n{result}" if result else ""
    return (
        f"🟢 *Entrada ao vivo* @all\n"  # marca todos (só vira menção pelo servidor da instância)
        f"{names[0]} {event.home_goals} × {event.away_goals} {names[1]} · {event.minute}'\n"
        f"{rule}\n"
        f"{detail}{odd}{outcome}\n\n{DISCLAIMER}"
    )


def _live_entries(db: Session, now: datetime) -> list[Message]:
    rows = db.execute(
        select(AlertEvent, AlertRule)
        .join(AlertRule, AlertRule.id == AlertEvent.rule_id)
        .where(AlertEvent.at >= now - WINDOW)
        .order_by(AlertEvent.id)
    ).all()
    sent = _sent_keys(db, [f"alert:{event.id}" for event, _ in rows])
    fresh = [
        (event, rule)
        for event, rule in rows
        if f"alert:{event.id}" not in sent
        and market_families.announced(event.market)
        and not alerts.is_prelive(rule.config)  # pré-live sem aviso (31/12/2026)
    ]
    names = _names(db, {event.match_id for event, _ in fresh})
    messages = []
    for event, rule in fresh:
        teams = names.get(event.match_id, ("?", "?"))
        text = whatsapp_text.live_entry_text(db, event, rule.name, rule.config, teams, None)
        messages.append(
            Message((f"alert:{event.id}",), text or _alert_entry_text(event, rule.name, teams), mention_all=True)
        )
    return messages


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
        select(AlertEvent, AlertRule, AlertRule.user_id)
        .join(AlertRule, AlertRule.id == AlertEvent.rule_id)
        .where(AlertEvent.id.in_(waiting))
    ).all()
    if not rows:
        return []
    events = {event.id: (event, rule) for event, rule, _ in rows}
    names = _names(db, {event.match_id for event, _, _ in rows})
    origins = _origins(db, [f"alert:{event_id}" for event_id in events])
    since = min(as_utc(event.at) for event, _, _ in rows) - timedelta(minutes=1)
    messages = []
    for user_id in {uid for _, _, uid in rows}:
        for entry in journal.entries(db, user_id, since=since, limit=500):
            if entry.id not in waiting or entry.status in ("pendente", "sem odd"):
                continue
            icon = RESULT_ICON.get(entry.status, "•")
            text = (
                f"{icon} *{entry.status.capitalize()}* {_units(entry.profit)}\n"
                f"{entry.home} × {entry.away}\n"
                f"{entry.rule}\n" + (f"{entry.decided_text}\n" if entry.decided_text else "") + f"\n{DISCLAIMER}"
            )
            keys = (f"alert_result:{entry.id}",)
            origin = origins.get(f"alert:{entry.id}")
            mid = origin.message_id if origin else None
            if origin is not None and mid and now - as_utc(origin.sent_at) <= EDIT_WINDOW:
                event, rule = events[entry.id]
                result = f"{icon} *{entry.status.capitalize()}* {_units(entry.profit)}" + (
                    f"\n{entry.decided_text}" if entry.decided_text else ""
                )
                teams = names.get(event.match_id, ("?", "?"))
                edited = whatsapp_text.live_entry_text(
                    db, event, rule.name, rule.config, teams, result
                ) or _alert_entry_text(event, rule.name, teams, result)
                messages.append(Message(keys, edited, edit=mid, reply_to=mid, reply_text=text))
            else:
                messages.append(Message(keys, text, reply_to=mid))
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
    fresh = [row for row in rows if f"journal:{row.id}" not in sent and market_families.announced(row.market)]
    if not fresh:
        return []
    names = _names(db, {row.match_id for row in fresh})
    messages = []
    for row in fresh:  # uma mensagem por entrada (pedido do usuário, 27/12/2026): cada uma fala de um mercado só
        teams = names.get(row.match_id, ("?", "?"))
        text = whatsapp_text.prelive_entry_text(db, row, teams, _hour(row.kickoff))
        if text is None:
            market = prelive_journal.market_name(row.market)
            text = (
                f"📋 *Diário: entrada registrada*\n• {_hour(row.kickoff)} {teams[0]} × {teams[1]}\n"
                f"   {market}: {_sides(row.selection_label, teams)} @ {_num(row.odd)}\n\n{DISCLAIMER}"
            )
        messages.append(Message((f"journal:{row.id}",), text))
    return messages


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
    origins = _origins(db, [f"journal:{row.id}" for row in fresh])
    messages = []
    for row in fresh:  # um resultado por entrada, respondendo em cima da mensagem dela
        teams = names.get(row.match_id, ("?", "?"))
        profit = row.profit or 0.0
        if row.void:
            result = "↩️ *DEVOLVIDA* 0 u"
        elif profit > 0:
            result = f"✅ *GANHOU* {_units(profit)}"
        elif profit < 0:
            result = f"❌ *PERDEU* {_units(profit)}"
        else:
            result = "↩️ *DEVOLVIDA* 0 u"
        text = whatsapp_text.prelive_result_text(db, row, teams, result)
        origin = origins.get(f"journal:{row.id}")
        messages.append(Message((f"journal_result:{row.id}",), text, reply_to=origin.message_id if origin else None))
    return messages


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
    fresh = [row for row in rows if f"multiple:{row.id}" not in sent and market_families.announced_multiple(row.family)]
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
    origins = _origins(db, [f"multiple:{row.id}" for row in rows])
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
        origin = origins.get(f"multiple:{row.id}")
        messages.append(
            Message(
                (f"multiple_result:{row.id}",),
                f"{head}\nOdd {_num(row.odd)}\n\n{DISCLAIMER}",
                reply_to=origin.message_id if origin else None,
            )
        )
    return messages


# --- envio ------------------------------------------------------------------------------------------------------------


def _with_all(text: str | None) -> str | None:
    """ "@all" no fim da primeira linha: marca todos do grupo (pedido do usuário, 27/12/2026)."""
    if text is None or "@all" in text.split("\n", 1)[0]:
        return text
    head, _, rest = text.partition("\n")
    return f"{head} @all\n{rest}" if rest else f"{head} @all"


def _host_messages(db: Session, now: datetime) -> list[Message]:
    """Tomada, bateria e internet do notebook (`host_status`), uma mensagem por mudança."""
    events = host_status.recent_events(host_status.read(), now)
    sent = _sent_keys(db, [host_status.key_of(e) for e in events])
    out = []
    for event in events:
        key = host_status.key_of(event)
        if key in sent:
            continue
        games = None
        start, end = host_status.when(event.get("from")), host_status.when(event.get("to"))
        if event.get("kind") == "offline" and start and end:
            games = len(
                db.scalars(
                    select(Match.id).where(
                        Match.api_football_id.is_not(None),
                        Match.kickoff_utc >= start - timedelta(hours=2),
                        Match.kickoff_utc <= end,
                    )
                ).all()
            )
        text = host_status.text_of(event, games)
        if text:
            out.append(Message(keys=(key,), text=text))
    return out


def pending(db: Session, now: datetime) -> list[Message]:
    """O que ainda não foi avisado, na ordem: entradas ao vivo primeiro (o minuto importa), depois os resultados.
    Toda mensagem marca todos do grupo."""
    messages = [
        *_host_messages(db, now),
        *_live_entries(db, now),
        *_multiples_entries(db, now),
        *_journal_entries(db, now),
        *_live_results(db, now),
        *_journal_results(db, now),
        *_multiples_results(db, now),
    ]
    return [
        replace(m, text=_with_all(m.text) or m.text, reply_text=_with_all(m.reply_text), mention_all=True)
        for m in messages
    ]


def instance_server(values: dict[str, str], fetch: Callable[..., HttpResponse] | None = None) -> tuple[str, str] | None:
    """(endereço, token) do servidor da instância (SM v2), pela API geral da Stevo (escopo `instances:read`). É por ele
    que se edita e se cita uma mensagem. None se não der (rede, escopo, outro motor): o resultado sai sem citar."""
    url = f"{STEVO_BASE_URL}/instances/{urllib.parse.quote(values['instance_id'])}"
    try:
        response = (fetch or get_json)(url, headers={"Authorization": f"Bearer {values['api_key']}"})
    except HttpNetworkError:
        return None
    data = response.body.get("data") if response.status == 200 and isinstance(response.body, dict) else None
    if not isinstance(data, dict):
        return None
    server, token = data.get("server_url"), data.get("token")
    if not (isinstance(server, str) and server.startswith("https://") and isinstance(token, str) and token):
        return None
    return server.rstrip("/"), token


def _direct(send: Callable[..., HttpResponse], url: str, body: dict[str, Any], token: str) -> bool | None:
    """True = aceito; False = recusado; None = rede (o envio pode ter saído)."""
    try:
        response = send(url, body, headers={"apikey": token})
    except HttpNetworkError:
        return None
    return response.status in (200, 201)


def deliver(
    values: dict[str, str],
    message: Message,
    send: Callable[..., HttpResponse] = post_json,
    server: tuple[str, str] | None = None,
) -> tuple[bool | None, str, str | None]:
    """(enviado?, detalhe, id da mensagem). None = falha passageira (tentar na próxima volta).

    Com o servidor da instância: edita a entrada (`edit`) e, se não der, responde citando (`reply_to`); se nada disso
    der, cai no envio simples pela API geral."""
    mid = message_id(message.keys)
    if server is not None and message.mention_all and not (message.edit or message.reply_to):
        body = {"number": values["to"], "text": message.text, "id": mid, "mentionAll": True}
        ok = _direct(send, f"{server[0]}/send/text", body, server[1])
        if ok is None:
            return None, "rede", None
        if ok:
            return True, "enviada", mid
    if server is not None and (message.edit or message.reply_to):
        base, token = server
        if message.edit:
            ok = _direct(
                send,
                f"{base}/message/edit",
                {"chat": values["to"], "messageId": message.edit, "message": message.text},
                token,
            )
            if ok is None:
                return None, "rede", None
            if ok:
                return True, "editada", message.edit
        quoted = message.reply_to or message.edit
        text = message.reply_text or message.text
        body = {
            "number": values["to"],
            "text": text,
            "id": mid,
            "quoted": {"messageId": quoted, "fromMe": True},
            "mentionAll": message.mention_all,
        }
        ok = _direct(send, f"{base}/send/text", body, token)
        if ok is None:
            return None, "rede", None
        if ok:
            return True, "citada", mid
    text = message.reply_text if message.edit and message.reply_text else message.text
    url = f"{STEVO_BASE_URL}/instances/{urllib.parse.quote(values['instance_id'])}/messages"
    idem = "intellisports-" + str(uuid.uuid5(uuid.NAMESPACE_URL, "|".join(message.keys)))
    try:
        response = send(
            url,
            {"to": values["to"], "text": text, "id": mid},
            headers={"Authorization": f"Bearer {values['api_key']}", "Idempotency-Key": idem},
        )
    except HttpNetworkError:
        return None, "rede", None
    if response.status in (200, 201):
        return True, "enviada", mid
    code = str((response.body or {}).get("error", {}).get("code", "")) if isinstance(response.body, dict) else ""
    if response.status in PERMANENT:
        return False, f"recusada {response.status} {code}"[:80], None
    return None, f"falha {response.status} {code}"[:80], None  # 409 desconectada, 429 limite, 5xx: tenta de novo


def run(
    db: Session,
    settings: Settings,
    now: datetime,
    send: Callable[..., HttpResponse] = post_json,
    sleep: Callable[[float], None] = time.sleep,
    fetch: Callable[..., HttpResponse] | None = None,
) -> int:
    """Envia o que estiver pendente. Devolve quantas mensagens saíram."""
    values = load_values(db, settings, STEVO)
    if not values or not all(values.get(k) for k in ("api_key", "instance_id", "to")):
        return 0
    batch = pending(db, now)[:MAX_PER_RUN]
    server = instance_server(values, fetch) if any(m.edit or m.reply_to or m.mention_all for m in batch) else None
    sent = 0
    for index, message in enumerate(batch):
        if index:
            sleep(SPACING_SECONDS)
        ok, detail, mid = deliver(values, message, send, server)
        if ok is None:
            logger.warning("aviso no WhatsApp adiado", extra={"detail": detail})
            break
        for key in message.keys:
            db.merge(WhatsappSent(key=key, sent_at=now, ok=ok, detail=detail, message_id=mid))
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
