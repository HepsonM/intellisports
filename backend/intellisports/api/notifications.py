"""Notificações (Fase 8): sininho, marcar como lidas e escolher o que avisar."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.models import as_utc
from intellisports.services import notifications as svc

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class NotificationView(BaseModel):
    id: int
    created_at: datetime
    kind: str
    title: str
    body: str
    link: str | None
    read: bool


class KindView(BaseModel):
    id: str
    label: str
    explain: str
    muted: bool


class NotificationsView(BaseModel):
    unread: int
    items: list[NotificationView]
    kinds: list[KindView]
    browser: bool


class SettingsBody(BaseModel):
    muted_kinds: list[str]
    browser: bool


def _view(db: Session, user_id: uuid.UUID) -> NotificationsView:
    settings = svc.settings_for(db, user_id)
    db.commit()
    muted = set(settings.muted_kinds or [])
    return NotificationsView(
        unread=svc.unread_count(db, user_id),
        items=[
            NotificationView(
                id=n.id,
                created_at=as_utc(n.created_at),
                kind=n.kind,
                title=n.title,
                body=n.body,
                link=n.link,
                read=n.read_at is not None,
            )
            for n in svc.recent(db, user_id)
        ],
        kinds=[KindView(id=k, label=v["label"], explain=v["explain"], muted=k in muted) for k, v in svc.KINDS.items()],
        browser=settings.browser,
    )


@router.get("")
def list_notifications(user: UserDep, db: DbDep) -> NotificationsView:
    return _view(db, user.id)


@router.post("/read-all")
def read_all(user: UserDep, db: DbDep) -> NotificationsView:
    svc.mark_all_read(db, user.id, datetime.now(UTC))
    return _view(db, user.id)


@router.put("/settings")
def update_settings(body: SettingsBody, user: UserDep, db: DbDep) -> NotificationsView:
    unknown = set(body.muted_kinds) - set(svc.KINDS)
    if unknown:
        fail(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_kind", "Tipo de notificação desconhecido.")
    settings = svc.settings_for(db, user.id)
    settings.muted_kinds = sorted(set(body.muted_kinds))
    settings.browser = body.browser
    db.commit()
    return _view(db, user.id)
