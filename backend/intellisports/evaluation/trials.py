"""Pré-registro, contagem de tentativas (N) e execução dos testes.

- Registrar congela a configuração e os critérios. A mesma configuração não vira um teste novo (o hash é o mesmo);
  qualquer mudança vira outro teste, que soma no N.
- O N conta todos os testes registrados que não são controle, inclusive os que nunca rodaram ou deram errado:
  registrar já é tentar.
- Rodar de novo o mesmo teste (por exemplo, depois de importar dados novos) cria outra execução; o resultado oficial
  é o da primeira execução concluída.
"""

import logging
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.evaluation import dataset, engine, metrics
from intellisports.evaluation.config import TrialConfig, build_model
from intellisports.evaluation.staking import NAMED_BOOKS
from intellisports.models import AlertRule, BacktestRun, Observation, ProtocolRegistration, RuleExploration, Trial

logger = logging.getLogger("intellisports.evaluation")

CLV_BOOKMAKERS = ("pinnacle", "betfair_exchange", "market_avg")
MIN_TRIALS_FOR_EMPIRICAL_VARIANCE = 5


class TrialError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def register(
    db: Session,
    user_id: uuid.UUID,
    name: str,
    hypothesis: str,
    config: TrialConfig,
    expected_result: str | None = None,
) -> tuple[Trial, bool]:
    """Devolve (teste, criado agora?). A mesma configuração devolve o teste já registrado."""
    digest = config.config_hash()
    existing = db.scalar(select(Trial).where(Trial.user_id == user_id, Trial.config_hash == digest))
    if existing is not None:
        return existing, False
    # Campos novos com valor padrão mudam o hash de configurações antigas; a equivalência real é a configuração
    # validada. Sem isso, rodar de novo um arquivo antigo registraria um teste "novo" e inflaria o N à toa.
    for trial in db.scalars(select(Trial).where(Trial.user_id == user_id)):
        try:
            if TrialConfig.model_validate(trial.config) == config:
                return trial, False
        except ValueError:
            continue
    trial = Trial(
        user_id=user_id,
        kind=config.kind,
        name=name.strip(),
        hypothesis=hypothesis.strip(),
        expected_result=(expected_result or "").strip() or None,
        config=config.model_dump(mode="json"),
        config_hash=digest,
        counts_in_n=config.kind != "control",
    )
    db.add(trial)
    db.commit()
    return trial, True


def trial_count(db: Session, user_id: uuid.UUID) -> int:
    """Testes que contam no N, as regras de alerta registradas e as hipóteses do protocolo da observação (regra 7:
    regra de alerta também é tentativa)."""
    return sum(trial_breakdown(db, user_id).values())


def trial_breakdown(db: Session, user_id: uuid.UUID) -> dict[str, int]:
    """De onde vem o N: testes no histórico, regras de alerta, estudos pré-registrados e variações exploradas."""
    tests = int(
        db.scalar(select(func.count()).select_from(Trial).where(Trial.user_id == user_id, Trial.counts_in_n)) or 0
    )
    rules = int(db.scalar(select(func.count()).select_from(AlertRule).where(AlertRule.user_id == user_id)) or 0)
    # Fase 9: as perguntas pré-registradas no protocolo da observação que testam hipótese (ex.: a pressão).
    observation = db.get(Observation, user_id)
    questions = (observation.protocol or {}).get("questions", []) if observation is not None else []
    registered = db.scalars(select(ProtocolRegistration.protocol).where(ProtocolRegistration.user_id == user_id))
    later = sum(1 for protocol in registered if (protocol or {}).get("counts_in_n"))  # ex.: pressão v2
    # Variações de regra testadas no replay ou no laboratório. A que depois virou regra registrada (ex.: promovida
    # pelo laboratório) já conta como regra: não conta duas vezes.
    from intellisports.services.alerts import RuleConfig
    from intellisports.services.replay import config_hash

    rule_hashes = {
        config_hash(RuleConfig.model_validate(config))
        for config in db.scalars(select(AlertRule.config).where(AlertRule.user_id == user_id))
        if (config or {}).get("kind") != "prelive"
    }
    explored = sum(
        1
        for digest in db.scalars(select(RuleExploration.config_hash).where(RuleExploration.user_id == user_id))
        if digest not in rule_hashes
    )
    protocols = sum(1 for q in questions if q.get("counts_in_n")) + later
    return {"tests": tests, "rules": rules, "protocols": protocols, "explorations": explored}


def _sharpe_variance(db: Session, user_id: uuid.UUID, exclude: uuid.UUID) -> float | None:
    """Variância dos Sharpes das outras tentativas (resultado oficial de cada uma), quando há tentativas suficientes."""
    sharpes = []
    trials = db.scalars(select(Trial).where(Trial.user_id == user_id, Trial.counts_in_n, Trial.id != exclude)).all()
    for trial in trials:
        official = official_run(db, trial.id)
        value = ((official.report or {}).get("betting") or {}).get("sharpe") if official else None
        if isinstance(value, int | float):
            sharpes.append(float(value))
    if len(sharpes) < MIN_TRIALS_FOR_EMPIRICAL_VARIANCE:
        return None
    return float(np.var(sharpes, ddof=1))


def official_run(db: Session, trial_id: uuid.UUID) -> BacktestRun | None:
    return db.scalar(
        select(BacktestRun)
        .where(BacktestRun.trial_id == trial_id, BacktestRun.status == "done")
        .order_by(BacktestRun.started_at)
        .limit(1)
    )


def latest_run(db: Session, trial_id: uuid.UUID) -> BacktestRun | None:
    return db.scalar(
        select(BacktestRun).where(BacktestRun.trial_id == trial_id).order_by(BacktestRun.started_at.desc()).limit(1)
    )


STALE_RUN = timedelta(hours=2)


def start_run(db: Session, trial: Trial) -> BacktestRun:
    current = latest_run(db, trial.id)
    if current is not None and current.status == "running":
        started = current.started_at if current.started_at.tzinfo else current.started_at.replace(tzinfo=UTC)
        if datetime.now(UTC) - started < STALE_RUN:
            raise TrialError("already_running", "Este teste já está rodando.")
        # Execução interrompida (queda do processo ou do banco): fica no histórico como erro.
        current.status, current.error_code, current.finished_at = "error", "interrupted", datetime.now(UTC)
    run = BacktestRun(trial_id=trial.id, status="running", trials_at_run=trial_count(db, trial.user_id))
    db.add(run)
    db.commit()
    return run


def execute(db: Session, trial: Trial, run: BacktestRun) -> BacktestRun:
    """Roda o backtest e grava o relatório. Erros viram um código; o texto da exceção só vai para o log."""
    try:
        config = TrialConfig.model_validate(trial.config)
        betting = config.betting_config()
        bookmakers = {*CLV_BOOKMAKERS, betting.price_source, str(config.model.params.get("bookmaker", "market_avg"))}
        if betting.price_source == "best_named":
            bookmakers |= set(NAMED_BOOKS)
        if config.model.name == "sharp_reference":
            bookmakers.add("pinnacle")
        markets = {*betting.markets, "1x2", "ou"}
        matches = dataset.load(
            db, config.leagues, config.warmup_seasons + config.evaluation_seasons, bookmakers, markets
        )
        if not matches:
            raise TrialError("no_data", "Não há jogos para as ligas e temporadas escolhidas.")
        model = build_model(config.model, config.devig_method)
        result = engine.run(matches, model, betting, config.evaluation_seasons)
        trials = max(run.trials_at_run, 1)
        run.report = metrics.build_report(
            result,
            config.devig_method,
            trials,
            engine.INITIAL_BANKROLL,
            config.criteria_config(),
            is_control=config.kind == "control",
            sharpe_variance=_sharpe_variance(db, trial.user_id, trial.id),
        )
        describe = getattr(model, "describe", None)
        if callable(describe):
            # Explicação do modelo (ex.: coeficientes do meta-modelo), gravada junto do resultado.
            run.report = {**run.report, "model": describe()}
        run.status = "done"
    except TrialError as error:
        run.status, run.error_code = "error", error.code
    except Exception:
        logger.exception("falha no backtest", extra={"trial_id": str(trial.id)})
        run.status, run.error_code = "error", "internal"
    run.finished_at = datetime.now(UTC)
    db.commit()
    return run


def run_in_background(session_factory: Callable[[], Session], trial_id: uuid.UUID, run_id: uuid.UUID) -> None:
    def work() -> None:
        with session_factory() as db:
            trial = db.get(Trial, trial_id)
            run = db.get(BacktestRun, run_id)
            if trial is not None and run is not None:
                execute(db, trial, run)

    threading.Thread(target=work, name=f"backtest-{run_id}", daemon=True).start()
