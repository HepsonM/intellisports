"""Múltiplas pré-live (estudo): prévias, registradas e avaliação por família."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from intellisports.api.deps import DbDep, UserDep
from intellisports.services import multiples

router = APIRouter(prefix="/api/multiples", tags=["multiples"])


@router.get("")
def view(db: DbDep, _: UserDep) -> dict[str, Any]:
    return multiples.view(db, datetime.now(UTC))
