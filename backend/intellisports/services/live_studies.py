"""Bloco "Este jogo nos estudos" do Ao vivo (03/12/2026): em quais estudos ao vivo o jogo entra e quanto ele já rendeu
de amostra (gols qualificados, checkpoints válidos), mais as anotações registradas nele por origem.

Só elegibilidade e contagem: nenhum desfecho, acerto ou comparação com o resultado aparece aqui. Os estudos continuam
lacrados até a regra de parada. Os critérios são os dos protocolos registrados (mesmas funções, sem cópia).
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from intellisports.forecasting import live_goals
from intellisports.models import Match, as_utc
from intellisports.services import (
    api_football,
    entries,
    goal_signal_protocol,
    live,
    live_insights,
    live_model,
    observation,
    pressure_odds_protocol,
)

GOAL_SIGNAL_START = datetime(2026, 11, 24, tzinfo=UTC)  # o mesmo início de `goal_signal_protocol.collect`


def _has_odds(db: Session, match: Match) -> bool:
    lambdas, label = live.prematch_lambdas(db, match)
    return not (lambdas == live_model.DEFAULT_LAMBDAS and label.startswith("média padrão"))


def view(db: Session, user_id: uuid.UUID, match: Match, now: datetime) -> dict[str, Any]:
    kickoff = as_utc(match.kickoff_utc)
    snaps = live.snapshots_of(db, match.id, live.API_FOOTBALL_SOURCE)
    events = live.events_of(db, match.id, live.API_FOOTBALL_SOURCE)
    finished = match.status == "finished" or bool(snaps and snaps[-1].status in api_football.FINISHED)
    odds = _has_odds(db, match)
    out: list[dict[str, Any]] = []

    def item(key: str, name: str, applies: bool, why: str, progress: str) -> None:
        out.append({"key": key, "name": name, "applies": applies, "why": why, "progress": progress})

    reg = observation.registration(db, user_id)
    if reg is not None:
        applies = match.league in observation.PRESSURE_V2["competitions"] and kickoff >= as_utc(reg.registered_at)
        why = "" if applies else "competição ou data fora do estudo"
        if applies and not odds:
            applies, why = False, "sem odds pré-jogo (a força dos times vem delas)"
        progress = ""
        if applies:
            if finished:
                lambdas, _ = live.prematch_lambdas(db, match)
                goals = observation.goal_pressure(snaps, events, lambdas, match.id)
                n = sum(1 for g in goals if g.qualified)
                progress = f"{n} gol(s) qualificado(s) neste jogo"
            else:
                progress = "medido depois do apito final"
        item("pressure_v2", "A pressão prevê o próximo gol? (v2)", applies, why, progress)

    reg = goal_signal_protocol.registration(db, user_id)
    if reg is not None:
        applies = match.league in reg.protocol["competitions"] and kickoff >= GOAL_SIGNAL_START
        why = "" if applies else "competição ou data fora do estudo"
        if applies and not odds:
            applies, why = False, "sem odds pré-jogo (a base do modelo ao vivo vem delas)"
        progress = ""
        if applies:
            if finished:
                lambdas, _ = live.prematch_lambdas(db, match)
                raw = reg.protocol["baseline_params"]
                params = live_goals.Params(raw["bucket"], raw["state"], raw["red_own"], raw["red_opp"])
                rows = goal_signal_protocol.observations(params, lambdas, snaps, events)
                valid = len({r["checkpoint"] for r in rows})
                progress = f"{valid} de {len(goal_signal_protocol.CHECKPOINTS)} checkpoints válidos"
            else:
                progress = "medido depois do apito final"
        item("goal_signal", "Quando o gol tende a sair", applies, why, progress)

    reg = pressure_odds_protocol.registration(db, user_id)
    if reg is not None:
        applies = match.league in reg.protocol["competitions"] and kickoff >= as_utc(reg.registered_at)
        item(
            "pressure_odds",
            "Pressão contra a odd ao vivo",
            applies,
            "" if applies else "competição ou data fora do estudo",
            "a regra roda no replay depois do apito" if applies else "",
        )

    listed = entries.listing(db, user_id, match_id=match.id, include_rules=False)["entries"]
    counts = {k: sum(1 for e in listed if e["origin"] == k) for k in ("journal", "study", "multiple")}
    found = live_insights.gaps(snaps)
    return {
        "studies": out,
        "counts": counts,
        "gaps": found,
        "gap_note": (
            "Trechos sem fotos não entram nos estudos ao vivo: eles exigem uma foto recente antes de cada lance."
            if found
            else ""
        ),
        "rules_note": "As regras de alerta estão desligadas desde 27/11/2026: nada decide durante o jogo.",
    }
