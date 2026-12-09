"""Notificações (Fase 8): primeiro dentro do sistema (sininho) e no navegador com a aba aberta.

Cada acontecimento importante vira uma linha em `notifications`, com título, texto curto e o link da tela que explica
o que aconteceu. Outros canais (Telegram, WhatsApp) podem ler as mesmas linhas no futuro.

Notificação nunca derruba a operação: qualquer falha aqui é registrada no log e ignorada.
Nada aqui incentiva apostar mais (regra 5): não há aviso de "oportunidade", só do que já aconteceu.
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from intellisports.models import Notification, NotificationSettings, utcnow

logger = logging.getLogger("intellisports.notifications")

KINDS: dict[str, dict[str, str]] = {
    "alert": {"label": "Alertas ao vivo", "explain": "Uma regra de alerta disparou num jogo acompanhado."},
    "signal": {"label": "Sinais", "explain": "Um componente aprovado gerou um sinal esperando aprovação."},
    "bet": {
        "label": "Apostas no papel",
        "explain": "Uma aposta foi registrada (inclusive pelo Modo Automático) ou liquidada.",
    },
    "risk": {
        "label": "Risco",
        "explain": "Vetos do Agente de Risco, pausas, Parar tudo e mudanças do Modo Automático.",
    },
    "review": {
        "label": "Revisão das estratégias",
        "explain": "Uma estratégia foi cortada (acerto abaixo da casa) ou os analistas revisaram uma no vermelho.",
    },
    "ml": {"label": "Modelos", "explain": "Um componente em operação foi desligado pelo monitor de drift."},
    "live": {"label": "Ao vivo", "explain": "Um acompanhamento ao vivo terminou ou parou por erro ou cota."},
    "health": {
        "label": "Saúde da coleta",
        "explain": "Uma tarefa falhou seguidas vezes, um jogo ao vivo ficou sem fotos ou a cota está acabando.",
    },
    "system": {"label": "Sistema", "explain": "Novidades do próprio sistema."},
}


def settings_for(db: Session, user_id: uuid.UUID) -> NotificationSettings:
    row = db.get(NotificationSettings, user_id)
    if row is None:
        row = NotificationSettings(user_id=user_id, muted_kinds=[], browser=False)
        db.add(row)
        db.flush()
    return row


def notify(
    db: Session,
    user_id: uuid.UUID,
    kind: str,
    title: str,
    body: str = "",
    link: str | None = None,
    now: datetime | None = None,
) -> Notification | None:
    """Grava a notificação (sem commit). Tipo silenciado pelo usuário não é gravado."""
    try:
        if kind not in KINDS:
            kind = "system"
        if kind in (settings_for(db, user_id).muted_kinds or []):
            return None
        row = Notification(
            user_id=user_id, created_at=now or utcnow(), kind=kind, title=title[:160], body=body, link=link
        )
        db.add(row)
        return row
    except Exception:
        logger.exception("falha ao gravar notificação")
        return None


def unread_count(db: Session, user_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        )
        or 0
    )


def recent(db: Session, user_id: uuid.UUID, limit: int = 50) -> list[Notification]:
    return list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        )
    )


def mark_all_read(db: Session, user_id: uuid.UUID, now: datetime) -> None:
    db.execute(
        update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None)).values(read_at=now)
    )
    db.commit()
