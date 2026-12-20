"""Tela Hoje (redesenho de 03/12/2026): os jogos do dia com escalação, desfalques e o que cada time ainda disputa, e a
agenda das decisões do sistema (Diário pré-live, escalação, estudo dos chutes do jogador, apito).

Tudo vem do banco e das tarefas que já rodam: nenhuma requisição nova. Os horários das decisões são as regras fixas do
código (congelamento 70 min antes, escalação buscada a partir de 50 min antes). As entradas de estudo aparecem só em
contagem: o resultado delas fica lacrado até a regra de parada.
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import Injury, Match, PrematchOdds, Team, as_utc
from intellisports.services import games, league_board
from intellisports.services.live_feed import EARLY_SOURCE, LINEUP_FROM, LINEUP_SOURCE
from intellisports.services.prelive_journal import FREEZE_BEFORE

LINEUP_EXPECTED = timedelta(minutes=40)  # a API-Football costuma publicar entre 20 e 40 min antes
LINEUP_LATE = timedelta(minutes=20)  # sem escalação a 20 min do apito: "atrasada"
JOB_SLACK = timedelta(minutes=10)  # o diário roda a cada 5 min; depois disso, a decisão já saiu


def _has_player_props(row: PrematchOdds | None) -> bool:
    return bool(((row.prices or {}).get("player_shots_books") or {}).get("bet365")) if row is not None else False


def _timeline(
    match: Match, now: datetime, early: PrematchOdds | None, lineup: PrematchOdds | None
) -> list[dict[str, Any]]:
    """Os momentos de decisão de um jogo, na ordem, cada um com situação: feito, esperando, próximo, atrasado, sem."""
    kickoff = as_utc(match.kickoff_utc)
    freeze_at = kickoff - FREEZE_BEFORE
    out: list[dict[str, Any]] = []
    if early is None:
        out.append({"key": "journal", "at": freeze_at.isoformat(), "label": "Diário pré-live", "state": "none",
                    "note": "sem odds antecipadas: o Diário e os estudos de linhas não decidem"})  # fmt: skip
    else:
        state = "done" if now >= freeze_at + JOB_SLACK else ("running" if now >= freeze_at else "next")
        out.append({"key": "journal", "at": freeze_at.isoformat(), "label": "Diário pré-live", "state": state,
                    "note": "o Diário e os estudos de linhas congelam a decisão 70 min antes"})  # fmt: skip
    if lineup is not None:
        out.append({"key": "lineup", "at": as_utc(lineup.captured_at).isoformat(), "label": "Escalação",
                    "state": "done", "note": "saiu"})  # fmt: skip
    else:
        expected = kickoff - LINEUP_EXPECTED
        if match.status != "scheduled" or now >= kickoff:
            state = "missed"
        elif now >= kickoff - LINEUP_LATE:
            state = "late"
        elif now >= kickoff - LINEUP_FROM:
            state = "running"
        else:
            state = "next"
        out.append({"key": "lineup", "at": expected.isoformat(), "label": "Escalação", "state": state,
                    "note": "buscada a cada 5 min a partir de 50 min antes"})  # fmt: skip
    if _has_player_props(early):
        state = "done" if lineup is not None else ("missed" if now >= kickoff else "next")
        at = as_utc(lineup.captured_at) if lineup is not None else kickoff - LINEUP_EXPECTED + timedelta(minutes=5)
        out.append({"key": "props", "at": at.isoformat(), "label": "Estudo dos chutes do jogador", "state": state,
                    "note": "decide com a escalação confirmada e as odds de jogador da Bet365"})  # fmt: skip
    out.append({"key": "kickoff", "at": kickoff.isoformat(), "label": "Apito",
                "state": "done" if now >= kickoff else "next", "note": ""})  # fmt: skip
    return out


def _absences(db: Session, matches: list[Match], teams: dict[int, Team]) -> dict[int, dict[str, Any]]:
    ids = [m.id for m in matches]
    rows = db.scalars(select(Injury).where(Injury.match_id.in_(ids))).all() if ids else []
    out: dict[int, dict[str, Any]] = {}
    by_id = {m.id: m for m in matches}
    for r in rows:
        m = by_id[r.match_id]
        home = teams.get(m.home_team_id)
        side = "home" if home is not None and home.api_football_id == r.team_api_id else "away"
        view = out.setdefault(r.match_id, {"out": {"home": 0, "away": 0}, "doubtful": {"home": 0, "away": 0}})
        key = "out" if r.status == "out" else "doubtful"
        view[key][side] += 1
    return out


def _counts(items: list[dict[str, Any]]) -> dict[str, int]:
    return {k: sum(1 for e in items if e["origin"] == k) for k in ("journal", "study", "multiple")}


def _yesterday(every: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """O dia de futebol anterior: Diário e Múltiplas (descritivos, resultado à mostra); estudos só em contagem."""
    start, end = games.football_day(now - timedelta(days=1))
    rows = [e for e in every if start <= datetime.fromisoformat(e["kickoff"]) < end]
    out: dict[str, Any] = {"date": start.isoformat(), "studies": sum(1 for e in rows if e["origin"] == "study")}
    for origin in ("journal", "multiple"):
        items = [e for e in rows if e["origin"] == origin]
        settled = [e for e in items if e["status"] == "settled" and e.get("profit") is not None]
        out[origin] = {
            "total": len(items),
            "settled": len(settled),
            "pending": sum(1 for e in items if e["status"] == "pending"),
            "wins": sum(1 for e in settled if (e["profit"] or 0) > 0),
            "expected_wins": round(sum(e["market_prob"] or 0 for e in settled), 1),
            "units": round(sum(e["profit"] or 0 for e in settled), 2),
            "items": [
                {
                    k: e.get(k)
                    for k in (
                        "id",
                        "match_id",
                        "home",
                        "away",
                        "market_label",
                        "selection_label",
                        "odd",
                        "book",
                        "market_prob",
                        "profit",
                        "result_text",
                        "status",
                        "family_label",
                    )
                }  # fmt: skip
                for e in items
            ],
        }
    return out


def view(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    every = games._cached_entries(db, user_id, now)  # montagem das anotações guardada por 60 s
    base = games.today(db, user_id, now, every)
    ids = [g["match_id"] for g in base["games"]]
    matches = list(db.scalars(select(Match).where(Match.id.in_(ids)))) if ids else []
    by_id = {m.id: m for m in matches}
    teams = {
        t.id: t
        for t in db.scalars(
            select(Team).where(Team.id.in_({m.home_team_id for m in matches} | {m.away_team_id for m in matches}))
        )
    }
    absences = _absences(db, matches, teams)
    stakes_cache: dict[str, Any] = {}
    moments: list[dict[str, Any]] = []
    for g in base["games"]:
        m = by_id[g["match_id"]]
        early = db.get(PrematchOdds, (m.id, EARLY_SOURCE))
        lineup = db.get(PrematchOdds, (m.id, LINEUP_SOURCE))
        stakes = league_board.match_stakes(db, m, stakes_cache)
        g["lineup"] = as_utc(lineup.captured_at).isoformat() if lineup is not None else None
        g["absences"] = absences.get(m.id, {"out": {"home": 0, "away": 0}, "doubtful": {"home": 0, "away": 0}})
        g["stakes"] = (
            {
                s: {"text": stakes[s]["text"], "kind": stakes[s]["kind"], "position": stakes[s]["position"]}
                for s in ("home", "away")
            }  # fmt: skip
            if stakes
            else None
        )
        g["counts"] = _counts(g["entries"])
        if g["status"] == "scheduled":
            g["timeline"] = _timeline(m, now, early, lineup)
            for step in g["timeline"]:
                if step["state"] in ("next", "running", "late"):
                    moments.append({**step, "match_id": m.id, "home": g["home"], "away": g["away"]})
    moments.sort(key=lambda s: (s["at"], s["key"]))
    today_entries = [e for g in base["games"] for e in g["entries"]]
    waiting = [
        {"match_id": s["match_id"], "home": s["home"], "away": s["away"], "label": s["label"], "state": s["state"]}
        for s in moments
        if s["state"] in ("running", "late")
    ]
    base["agenda"] = {
        "next": [s for s in moments if s["key"] != "kickoff"][:1] or moments[:1],
        "later": moments[:8],
        "counts": _counts(today_entries),
        "waiting": waiting,
    }
    base["yesterday"] = _yesterday(every, now)
    base["generated_at"] = now.isoformat()
    return base
