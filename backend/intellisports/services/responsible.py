"""Jogo responsável: pausa voluntária.

A pausa só pode ser criada ou **estendida**. Encurtar ou cancelar não existe, de propósito: é o mesmo princípio da
autoexclusão, que protege a decisão tomada com a cabeça fria.
"""

from datetime import datetime, timedelta

MIN_PAUSE_DAYS = 1
MAX_PAUSE_DAYS = 365


class PauseError(ValueError):
    """Pedido de pausa inválido."""


def is_paused(paused_until: datetime | None, now: datetime) -> bool:
    return paused_until is not None and paused_until > now


def extend_pause(current: datetime | None, days: int, now: datetime) -> datetime:
    """Nova data de fim da pausa. Nunca devolve uma data anterior à pausa vigente."""
    if not MIN_PAUSE_DAYS <= days <= MAX_PAUSE_DAYS:
        raise PauseError(f"A pausa deve ter entre {MIN_PAUSE_DAYS} e {MAX_PAUSE_DAYS} dias.")
    requested = now + timedelta(days=days)
    if current is not None and current > requested:
        return current
    return requested
