"""Estado do notebook que roda a coleta (pedido do usuário, 28/12/2026): tomada, bateria e internet.

A coleta ao vivo parou 8 vezes em um mês por bateria crítica (25/11 a 27/12) e uma noite inteira por queda do Wi-Fi
(27/12 22:51 a 28/12 10:25). O Docker não enxerga a bateria nem a rede do Windows: um monitor do próprio Windows
(`ops/windows/host_monitor.ps1`) grava o estado em `data/host_status.json` (pasta montada no container), e o coletor
transforma cada mudança num aviso no WhatsApp. Sem o arquivo (monitor desligado), não há aviso nenhum.

Eventos que o monitor grava: `unplugged` (saiu da tomada), `low` (bateria abaixo de 30% fora da tomada), `plugged`
(voltou à tomada) e `offline` (ficou sem internet; só é gravado quando a internet volta, com o início e o fim).
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

STATUS_FILE = Path(__file__).resolve().parents[2] / "data" / "host_status.json"
RECENT = timedelta(hours=12)  # evento mais velho que isso não é avisado (monitor ligado agora, histórico antigo)
MIN_OFFLINE = timedelta(minutes=3)
BR = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class HostNotice:
    key: str
    text: str


def when(value: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def _hour(moment: datetime) -> str:
    return moment.astimezone(BR).strftime("%d/%m %H:%M")


def _span(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest:02d} min" if hours else f"{rest} min"


def read(path: Path | None = None) -> dict[str, Any] | None:
    try:
        data = json.loads((path or STATUS_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def text_of(event: dict[str, Any], games_missed: int | None = None) -> str | None:
    kind = event.get("kind")
    at = when(event.get("at"))
    percent = event.get("percent")
    battery = f" (bateria em {int(percent)}%)" if isinstance(percent, int | float) else ""
    if kind == "unplugged" and at:
        return (
            f"🔋 *Notebook fora da tomada*{battery}, desde {_hour(at)}.\n"
            "Se a bateria acabar, a coleta ao vivo para (aconteceu 8 vezes em um mês)."
        )
    if kind == "low" and at:
        return f"🪫 *Bateria baixa*{battery} e fora da tomada.\nColoque na tomada para a coleta ao vivo não parar."
    if kind == "plugged" and at:
        return f"🔌 *Notebook de volta na tomada*{battery}, às {_hour(at)}."
    start, end = when(event.get("from")), when(event.get("to"))
    if kind == "offline" and start and end and end - start >= MIN_OFFLINE:
        lost = ""
        if games_missed:
            lost = f"\nJogos que estavam rolando nesse período: {games_missed} (fotos ao vivo perdidas nesse trecho)."
        return f"📡 *O notebook ficou sem internet* de {_hour(start)} a {_hour(end)} ({_span(end - start)}).{lost}"
    return None


def key_of(event: dict[str, Any]) -> str:
    return f"host:{event.get('kind')}:{event.get('from') or event.get('at')}"


def recent_events(data: dict[str, Any] | None, now: datetime) -> list[dict[str, Any]]:
    out = []
    for event in (data or {}).get("events") or []:
        if not isinstance(event, dict):
            continue
        moment = when(event.get("to") or event.get("at"))
        if moment is not None and -timedelta(minutes=5) <= now - moment <= RECENT:
            out.append(event)
    return out
