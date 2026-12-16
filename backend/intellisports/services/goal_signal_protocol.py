"""Pré-registro: os números do jogo (pressão, chutes, xG, escanteios) dizem quando o gol tende a sair? (v1)

Pergunta: a chance de um time marcar nos próximos 10 minutos é maior do que a base já explica? A **base** é o modelo
ao vivo v2 (minuto, placar, expulsões e força dos times pelas odds pré-jogo), com os parâmetros congelados aqui.

Observações: em cada jogo encerrado com fotos minuto a minuto da API-Football e odds pré-jogo, nos minutos 10, 15, 20,
25, 30 (1º tempo) e 50, 55, 60, 65, 70, 75 (2º tempo), para cada time: a foto mais recente até aquele minuto (no
máximo 2 minutos de atraso), o placar e as expulsões até ali, e o resultado "o time marcou entre o minuto e 10 minutos
depois". Os sinais do time (congelados): pressão própria e do adversário (índice 0–100), chutes no gol, chutes, xG e
escanteios dos últimos 10 minutos.

Modelo (congelado): logit(chance) = logit(base) + a + Σ bᵢ × sinalᵢ, regressão logística com penalização L2 leve,
ajustada **uma vez** nos primeiros 150 jogos (em ordem de apito, incluindo os gravados antes do registro). Teste: os
300 jogos seguintes com apito depois do registro. Aprovação: o modelo erra menos que a base (log loss) por jogo, teste
t unilateral pareado com p < 0,05. O resultado do teste fica escondido até os 300 jogos e congelado depois; os pesos
do ajuste podem ser vistos (não dizem nada sobre o teste). Prazo: 31/05/2027.

Aprovado, os pesos dizem quais sinais antecipam o gol; e só depois disso faz sentido uma regra contra a odd ao vivo
(outra tentativa, outro pré-registro). Não é independente da pressão v2 (mesmo índice, mesmos jogos).
"""

import math
import uuid
from datetime import UTC, datetime
from typing import Any

import numpy as np
from scipy import optimize
from scipy import stats as sp_stats
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.forecasting import live_goals
from intellisports.models import LiveEvent, LiveSnapshot, ProtocolRegistration, User, as_utc
from intellisports.services import live, live_model, notifications, pressure, replay
from intellisports.services.leagues import STUDY_LEAGUES
from intellisports.services.observation import ObservationError, protocol_hash

PROTOCOL_KEY = "goal_signal_next10_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
TRAIN_GAMES = 150
TEST_GAMES = 300
ALPHA = 0.05
DEADLINE = datetime(2027, 5, 31, tzinfo=UTC)
CHECKPOINTS = [("1H", m) for m in (10, 15, 20, 25, 30)] + [("2H", m) for m in (50, 55, 60, 65, 70, 75)]
WINDOW = 10
MAX_STALENESS = 2
L2 = 1.0
# Sinais e escalas fixas (cada um dividido pela escala antes do ajuste; os pesos ficam comparáveis).
FEATURES = [
    ("pressure_own", 100.0), ("pressure_opp", 100.0), ("shots_on_10", 3.0), ("shots_10", 5.0), ("xg_10", 0.5),
    ("corners_10", 3.0),
]  # fmt: skip
EXCLUDED_GOALS = {"Missed Penalty", "Goal cancelled", "Goal Disallowed"}


def _frozen_params() -> dict[str, Any]:
    params = live_goals.Params.load()
    if params is None:
        raise ObservationError("no_baseline", "O modelo ao vivo v2 ainda não foi ajustado.")
    return {"bucket": params.bucket, "state": params.state, "red_own": params.red_own, "red_opp": params.red_opp}


def protocol() -> dict[str, Any]:
    return {
        "key": PROTOCOL_KEY,
        "version": 1,
        "counts_in_n": True,
        "name": "Os números do jogo dizem quando o gol tende a sair? (v1)",
        "hypothesis": (
            "Pressão, chutes no gol, chutes, xG e escanteios dos últimos 10 minutos antecipam o gol de um time nos 10 "
            "minutos seguintes além do que o minuto, o placar, as expulsões e a força dos times já explicam."
        ),
        "checkpoints": [f"{s} {m}'" for s, m in CHECKPOINTS],
        "window_minutes": WINDOW,
        "features": [name for name, _ in FEATURES],
        "scales": {name: scale for name, scale in FEATURES},
        "model": "logit(chance) = logit(base v2) + a + Σ b × sinal; logística com L2 = 1, ajustada uma vez",
        "baseline_params": _frozen_params(),
        "sample": (
            f"Ajuste: os primeiros {TRAIN_GAMES} jogos com fotos e odds pré-jogo (em ordem de apito). Teste: os "
            f"{TEST_GAMES} seguintes com apito depois do registro, nas 11 competições."
        ),
        "criterion": f"Log loss do modelo menor que o da base por jogo, teste t pareado unilateral, p < {ALPHA:.2f}.",
        "stop_rule": f"Resultado só com {TEST_GAMES} jogos de teste. Sem isso até {DEADLINE.date().isoformat()}, "
        "inconclusivo.",
        "pressure_weights": pressure.PRESSURE_WEIGHTS,
        "competitions": sorted(STUDY_LEAGUES),
        "deadline": DEADLINE.date().isoformat(),
        "note": "Mesmo índice de pressão e mesmos jogos da pressão v2: não são provas independentes.",
    }


def registration(db: Session, user_id: uuid.UUID) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(
            ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == PROTOCOL_KEY
        )
    )


def register(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "Este protocolo já foi registrado.")
    frozen = protocol()
    reg = ProtocolRegistration(
        user_id=user.id,
        key=PROTOCOL_KEY,
        registered_at=now,
        protocol=frozen,
        protocol_hash=protocol_hash(frozen),
        result={"processed": [], "games": []},
    )
    db.add(reg)
    notifications.notify(
        db, user.id, "system", "Pré-registro: quando o gol tende a sair",
        f"Ajuste em {TRAIN_GAMES} jogos, teste em {TEST_GAMES}. Soma 1 no N.", "/observacao?aba=pressao", now,
    )  # fmt: skip
    db.commit()
    return reg


# --- observações -----------------------------------------------------------------------------------------------------


def _window(snaps: list[LiveSnapshot], side: str, key: str, minute: int) -> float:
    current = float(snaps[-1].stats.get(side, {}).get(key, 0.0) or 0.0)
    before = [s for s in snaps if s.minute <= minute - WINDOW]
    base = float(before[-1].stats.get(side, {}).get(key, 0.0) or 0.0) if before else 0.0
    return max(0.0, current - base)


def observations(
    params: live_goals.Params,
    lambdas: tuple[float, float],
    snapshots: list[LiveSnapshot],
    events: list[LiveEvent],
) -> list[dict[str, Any]]:
    """Uma linha por time e por minuto de observação; só o que se sabia até aquele minuto, e o que veio depois."""
    goals = [e for e in events if e.type == "Goal" and e.detail not in EXCLUDED_GOALS]
    reds = [e for e in events if e.type == "Card" and "Red" in e.detail]
    out: list[dict[str, Any]] = []
    for status, minute in CHECKPOINTS:
        # Estatísticas acumuladas no jogo todo: no 2º tempo, as fotos do 1º também entram (a janela cruza o intervalo).
        allowed = ("1H",) if status == "1H" else ("1H", "HT", "2H")
        usable = [s for s in snapshots if s.status in allowed and s.minute <= minute]
        if not usable or usable[-1].status != status or minute - usable[-1].minute > MAX_STALENESS:
            continue
        series = pressure.series(pressure.snapshot_points(usable))
        if not series:
            continue
        hg = sum(1 for g in goals if g.minute <= minute and g.side == "home")
        ag = sum(1 for g in goals if g.minute <= minute and g.side == "away")
        rh = sum(1 for e in reds if e.minute <= minute and e.side == "home")
        ra = sum(1 for e in reds if e.minute <= minute and e.side == "away")
        start = live_goals.start_step(status, minute, None)
        base_h, base_a = live_goals.window_goal_probabilities(params, *lambdas, start, WINDOW, hg, ag, rh, ra)
        last = series[-1]
        for side, other, base in (("home", "away", base_h), ("away", "home", base_a)):
            scored = any(g.side == side and minute < g.minute <= minute + WINDOW for g in goals)
            out.append(
                {
                    "checkpoint": f"{status} {minute}",
                    "side": side,
                    "base": base,
                    "scored": int(scored),
                    "pressure_own": last.home if side == "home" else last.away,
                    "pressure_opp": last.away if side == "home" else last.home,
                    "shots_on_10": _window(usable, side, "shots_on", minute),
                    "shots_10": _window(usable, side, "shots", minute),
                    "xg_10": _window(usable, side, "xg", minute),
                    "corners_10": _window(usable, side, "corners", minute),
                    "other": other,
                }
            )
    return out


def collect(db: Session, reg: ProtocolRegistration) -> dict[str, Any]:
    """Processa cada jogo encerrado uma vez (fotos e eventos da API-Football; sem odds pré-jogo, fica de fora)."""
    state: dict[str, Any] = dict(reg.result or {})
    processed = set(state.get("processed") or [])
    games = list(state.get("games") or [])
    raw = reg.protocol["baseline_params"]
    params = live_goals.Params(raw["bucket"], raw["state"], raw["red_own"], raw["red_opp"])
    start = datetime(2026, 11, 24, tzinfo=UTC)
    matches = replay.finished_matches(db, start, datetime.max.replace(tzinfo=UTC))
    new = [m for m in matches if m.id not in processed and m.league in reg.protocol["competitions"]]
    now = datetime.now(UTC)
    for match in new:
        if replay.awaiting_final(db, match, now):
            continue  # gols depois da última foto ainda desconhecidos
        processed.add(match.id)
        lambdas, label = live.prematch_lambdas(db, match)
        if lambdas == live_model.DEFAULT_LAMBDAS and label.startswith("média padrão"):
            continue
        snaps = live.snapshots_of(db, match.id, live.API_FOOTBALL_SOURCE)
        rows = observations(params, lambdas, snaps, live.events_of(db, match.id, live.API_FOOTBALL_SOURCE))
        if rows:
            games.append({"match_id": match.id, "kickoff": as_utc(match.kickoff_utc).isoformat(), "rows": rows})
    if new:
        games.sort(key=lambda g: (g["kickoff"], g["match_id"]))
        state.update(processed=sorted(processed), games=games)
        reg.result = state
        db.commit()
    return state


# --- modelo e teste --------------------------------------------------------------------------------------------------


def _design(rows: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x = np.array([[1.0] + [float(r[name]) / scale for name, scale in FEATURES] for r in rows])
    base = np.clip(np.array([float(r["base"]) for r in rows]), 1e-6, 1 - 1e-6)
    y = np.array([float(r["scored"]) for r in rows])
    return x, np.log(base / (1 - base)), y


def fit(rows: list[dict[str, Any]]) -> list[float]:
    x, offset, y = _design(rows)

    def loss(beta: np.ndarray) -> tuple[float, np.ndarray]:
        z = offset + x @ beta
        p = 1 / (1 + np.exp(-z))
        ll = -float(np.sum(y * np.log(np.clip(p, 1e-12, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-12, 1))))
        penalty = L2 * float(np.sum(beta[1:] ** 2)) / 2
        grad = x.T @ (p - y) + L2 * np.concatenate([[0.0], beta[1:]])
        return ll + penalty, grad

    result = optimize.minimize(loss, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B")
    return [float(b) for b in result.x]


def predict(beta: list[float], rows: list[dict[str, Any]]) -> np.ndarray:
    x, offset, _ = _design(rows)
    out: np.ndarray = 1 / (1 + np.exp(-(offset + x @ np.array(beta))))
    return out


def _log_loss(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-12, 1 - 1e-12)
    out: np.ndarray = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    return out


def evaluate(beta: list[float], games: list[dict[str, Any]], complete: bool) -> dict[str, Any]:
    diffs, base_ll, model_ll, n_rows, goals = [], 0.0, 0.0, 0, 0
    for g in games:
        _, _, y = _design(g["rows"])
        base = np.array([float(r["base"]) for r in g["rows"]])
        lb, lm = _log_loss(base, y), _log_loss(predict(beta, g["rows"]), y)
        diffs.append(float(lb.sum() - lm.sum()))
        base_ll, model_ll, n_rows, goals = (
            base_ll + lb.sum(),
            model_ll + lm.sum(),
            n_rows + len(y),
            goals + int(y.sum()),
        )
    p_value = None
    if len(diffs) >= 3 and len(set(diffs)) > 1:
        p_value = float(sp_stats.ttest_1samp(diffs, 0.0, alternative="greater").pvalue)
        p_value = None if math.isnan(p_value) else p_value
    if not complete:
        verdict = "inconclusive"
    elif p_value is not None and p_value < ALPHA and model_ll < base_ll:
        verdict = "approved"
    else:
        verdict = "rejected"
    return {
        "games": len(games),
        "observations": n_rows,
        "goals": goals,
        "base_log_loss": round(base_ll / n_rows, 5) if n_rows else None,
        "model_log_loss": round(model_ll / n_rows, 5) if n_rows else None,
        "gain": round(1 - model_ll / base_ll, 4) if base_ll else None,
        "p_value": round(p_value, 4) if p_value is not None else None,
        "verdict": verdict,
    }


def section(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    reg = registration(db, user_id)
    if reg is None:
        return {"registered": False}
    base: dict[str, Any] = {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol_hash": reg.protocol_hash,
        "protocol": {k: v for k, v in reg.protocol.items() if k != "baseline_params"},
        "train_target": TRAIN_GAMES,
        "test_target": TEST_GAMES,
    }
    if reg.finished_at is not None:
        return {**base, **(reg.result or {}).get("final", {})}
    state = collect(db, reg)
    games = state.get("games") or []
    registered = as_utc(reg.registered_at).isoformat()
    train = games[:TRAIN_GAMES]
    view: dict[str, Any] = {"train_games": len(train), "test_games": 0, "weights": None, "ready": False}
    if len(train) < TRAIN_GAMES:
        return {**base, **view}
    if "weights" not in state:
        # Ajuste uma vez só, congelado (os pesos não mudam com os jogos de teste).
        state = {**state, "weights": fit([r for g in train for r in g["rows"]]), "fitted_at": now.isoformat()}
        reg.result = state
        db.commit()
    beta = state["weights"]
    view["weights"] = dict(zip(["intercept"] + [n for n, _ in FEATURES], beta, strict=True))
    view["fitted_at"] = state.get("fitted_at")
    test = [g for g in games[TRAIN_GAMES:] if g["kickoff"] > registered][:TEST_GAMES]
    view["test_games"] = len(test)
    complete = len(test) >= TEST_GAMES
    if not complete and now < DEADLINE:
        return {**base, **view}  # teste escondido até o fim
    view.update(ready=True, result=evaluate(beta, test, complete), frozen_at=now.isoformat())
    reg.result, reg.finished_at = {**state, "final": view}, now
    db.commit()
    return {**base, **view}
