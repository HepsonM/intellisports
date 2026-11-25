"""Progresso do onboarding, salvo por usuário."""

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.api.deps import DbDep, UserDep, fail
from intellisports.models import Credential, OnboardingProgress, User
from intellisports.services.connections import STATUS_CONNECTED
from intellisports.services.onboarding import CONNECTION_STEPS, STEPS, STEPS_BY_ID

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])


class StepView(BaseModel):
    id: int
    title: str
    phase: int
    available: bool
    completed: bool


class OnboardingView(BaseModel):
    current_step: int
    progress_pct: int
    steps: list[StepView]


class MoveRequest(BaseModel):
    step: int


def _progress(db: Session, user: User) -> OnboardingProgress:
    progress = db.get(OnboardingProgress, user.id)
    if progress is None:
        progress = OnboardingProgress(user_id=user.id, current_step=1, completed_steps=[])
        db.add(progress)
        db.commit()
    return progress


def _view(progress: OnboardingProgress) -> OnboardingView:
    done = set(progress.completed_steps)
    return OnboardingView(
        current_step=progress.current_step,
        progress_pct=round(len(done) / len(STEPS) * 100),
        steps=[
            StepView(id=s.id, title=s.title, phase=s.phase, available=s.available, completed=s.id in done)
            for s in STEPS
        ],
    )


def _assert_known(step_id: int) -> None:
    if step_id not in STEPS_BY_ID:
        fail(status.HTTP_404_NOT_FOUND, "unknown_step", "Passo desconhecido.")


@router.get("")
def get_onboarding(user: UserDep, db: DbDep) -> OnboardingView:
    return _view(_progress(db, user))


@router.put("/current")
def move_to_step(body: MoveRequest, user: UserDep, db: DbDep) -> OnboardingView:
    """Permite voltar ou avançar para qualquer passo; concluir é outra operação."""
    _assert_known(body.step)
    progress = _progress(db, user)
    progress.current_step = body.step
    db.commit()
    return _view(progress)


@router.post("/steps/{step_id}/complete")
def complete_step(step_id: int, user: UserDep, db: DbDep) -> OnboardingView:
    _assert_known(step_id)
    step = STEPS_BY_ID[step_id]
    if not step.available:
        fail(status.HTTP_409_CONFLICT, "not_available", f"Este passo chega na Fase {step.phase}.")
    if step_id in CONNECTION_STEPS:
        connected = db.scalar(
            select(Credential.id).where(
                Credential.user_id == user.id,
                Credential.provider.in_(CONNECTION_STEPS[step_id]),
                Credential.status == STATUS_CONNECTED,
            )
        )
        if connected is None:
            fail(status.HTTP_409_CONFLICT, "connection_required", 'Use "Testar conexão" e valide a chave primeiro.')
    progress = _progress(db, user)
    progress.completed_steps = sorted({*progress.completed_steps, step_id})
    if progress.current_step == step_id and step_id + 1 in STEPS_BY_ID:
        progress.current_step = step_id + 1
    db.commit()
    return _view(progress)
