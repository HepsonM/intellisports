"""Desfalques e a visão da rodada da tela Notícias (03/12/2026, opção B).

- **Desfalques pelos dados:** API-Football `/injuries?ids=` (fonte licenciada; até 20 jogos por requisição), tarefa a
  cada 6 h para os jogos das próximas 72 h: "fora" ou "dúvida", com o motivo.
- **Titular habitual fora:** quando a escalação oficial sai, quem começou 3+ dos últimos 5 jogos do time e não está
  entre os 11. Sem requisição (a escalação já é coletada).
- **Pela web:** as notas do Claude (com a fonte) e as do usuário continuam, como complemento.

Tudo é contexto: não entra em modelo, sinal nem risco. A estratégia de desfalques foi testada e reprovada (o fechamento
já embute a escalação), e a tela diz isso.
"""

import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import Injury, Match, PlayerMatchStat, PrematchOdds, Team, as_utc
from intellisports.services import api_football
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.games import BRASILIA, football_day

HORIZON = timedelta(hours=72)
BATCH = 20
QUOTA_FLOOR = 2500  # a mesma reserva do ao vivo
LINEUP_SOURCE = "api_football_lineup"
HABITUAL_GAMES = 5
HABITUAL_STARTS = 3
BOARD_DAYS = 7

STATUS = {"Missing Fixture": "out", "Questionable": "doubtful"}
REASONS = {
    "injury": "lesão", "muscle injury": "lesão muscular", "knee injury": "lesão no joelho",
    "knee injury - acl": "ligamento do joelho", "hamstring injury": "lesão na posterior da coxa",
    "ankle injury": "lesão no tornozelo", "calf injury": "lesão na panturrilha", "thigh injury": "lesão na coxa",
    "groin injury": "lesão na virilha", "back injury": "lesão nas costas", "foot injury": "lesão no pé",
    "hip injury": "lesão no quadril", "shoulder injury": "lesão no ombro", "head injury": "lesão na cabeça",
    "achilles tendon injury": "tendão de Aquiles", "broken leg": "fratura na perna",
    "broken ankle": "fratura no tornozelo",
    "red card": "suspenso (vermelho)", "yellow cards": "suspenso (amarelos)", "suspended": "suspenso",
    "illness": "doença", "knock": "pancada", "rest": "descanso", "personal reasons": "motivos pessoais",
    "inactive": "inativo", "coach's decision": "decisão do técnico", "international duty": "seleção",
    "lack of fitness": "falta de condição física", "virus": "virose", "concussion": "concussão",
    "lacking match fitness": "falta de ritmo de jogo", "leg injury": "lesão na perna", "rib injury": "lesão na costela",
    "finger injury": "lesão no dedo da mão", "toe injury": "lesão no dedo do pé", "heel injury": "lesão no calcanhar",
    "health problems": "problema de saúde", "surgery": "cirurgia", "broken collarbone": "fratura na clavícula",
    "broken shinbone": "fratura na tíbia", "broken fibula": "fratura na fíbula", "overload": "sobrecarga",
    "wrist injury": "lesão no punho", "hand injury": "lesão na mão", "neck injury": "lesão no pescoço",
    "abdominal injury": "lesão abdominal", "elbow injury": "lesão no cotovelo", "chest injury": "lesão no peito",
    "face injury": "lesão no rosto", "knee injury - meniscus": "menisco", "muscle fatigue": "fadiga muscular",
}  # fmt: skip


def reason_pt(reason: str) -> str:
    return REASONS.get(reason.strip().lower(), reason.strip()) or "–"


# --- Coleta -----------------------------------------------------------------------------------------------------------


def parse(items: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    """Por jogo (código da API): os desfalques com jogador, time, situação e motivo."""
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for it in items:
        player, team, fixture = it.get("player") or {}, it.get("team") or {}, it.get("fixture") or {}
        if not player.get("id") or not fixture.get("id"):
            continue
        out[int(fixture["id"])].append({
            "player_id": int(player["id"]), "team_api_id": int(team.get("id") or 0),
            "name": str(player.get("name") or "")[:120], "status": STATUS.get(str(player.get("type")), "doubtful"),
            "reason": str(player.get("reason") or "")[:80],
        })  # fmt: skip
    return out


def store(db: Session, match: Match, rows: list[dict[str, Any]], now: datetime) -> None:
    """Troca os desfalques do jogo pela lista nova (quem voltou some)."""
    db.execute(delete(Injury).where(Injury.match_id == match.id))
    seen: set[int] = set()
    for r in rows:
        if r["player_id"] in seen:
            continue
        seen.add(r["player_id"])
        db.add(Injury(match_id=match.id, fetched_at=now, **r))


def run(db: Session, settings: Settings, now: datetime, fetch: Any = None) -> str:
    """Tarefa `injuries`: os desfalques dos jogos das próximas 72 h, 20 jogos por requisição."""
    try:
        key = load_secret(db, settings, API_FOOTBALL)
    except MissingCredentialError:
        return "sem chave da API-Football"
    matches = list(
        db.scalars(
            select(Match)
            .where(Match.status == "scheduled", Match.api_football_id.is_not(None), Match.kickoff_utc > now,
                   Match.kickoff_utc <= now + HORIZON)
            .order_by(Match.kickoff_utc)
        )
    )  # fmt: skip
    asked = found = 0
    for start in range(0, len(matches), BATCH):
        left = api_football.quota_left(db, now)
        if left is not None and left <= QUOTA_FLOOR:
            break
        chunk = matches[start : start + BATCH]
        ids = "-".join(str(m.api_football_id) for m in chunk)
        kwargs = {"fetch": fetch} if fetch else {}
        by_fixture = parse(api_football.call(db, key, f"/injuries?ids={ids}", now, **kwargs))
        for m in chunk:
            rows = by_fixture.get(int(m.api_football_id or 0), [])
            store(db, m, rows, now)
            found += len(rows)
        db.commit()
        asked += 1
    return f"{asked} requisições, {found} desfalques em {len(matches)} jogos"


# --- Leitura ----------------------------------------------------------------------------------------------------------


def _injuries(db: Session, match_ids: list[int]) -> dict[int, list[Injury]]:
    out: dict[int, list[Injury]] = defaultdict(list)
    if match_ids:
        for r in db.scalars(select(Injury).where(Injury.match_id.in_(match_ids)).order_by(Injury.status, Injury.name)):
            out[r.match_id].append(r)
    return out


def habitual_out(db: Session, match: Match, team_api_id: int | None) -> list[dict[str, Any]] | None:
    """Quem começou 3+ dos últimos 5 jogos do time e não está entre os 11 da escalação oficial (None antes dela)."""
    row = db.get(PrematchOdds, (match.id, LINEUP_SOURCE))
    lineup = ((row.prices or {}).get("lineup") or {}) if row is not None else {}
    if not lineup or team_api_id is None:
        return None
    starters = {int(p) for side in ("home", "away") for p in lineup.get(side) or []}
    recent = list(
        db.scalars(
            select(PlayerMatchStat.match_id)
            .where(PlayerMatchStat.team_api_id == team_api_id, PlayerMatchStat.kickoff < match.kickoff_utc)
            .group_by(PlayerMatchStat.match_id, PlayerMatchStat.kickoff)
            .order_by(PlayerMatchStat.kickoff.desc())
            .limit(HABITUAL_GAMES)
        )
    )
    if not recent:
        return []
    counts: dict[int, list[Any]] = {}
    for r in db.scalars(
        select(PlayerMatchStat).where(PlayerMatchStat.match_id.in_(recent), PlayerMatchStat.team_api_id == team_api_id,
                                      PlayerMatchStat.starter.is_(True))
    ):  # fmt: skip
        counts.setdefault(r.player_id, [0, r.name])[0] += 1
    return [{"player_id": pid, "name": name, "starts": n, "of": len(recent)}
            for pid, (n, name) in sorted(counts.items(), key=lambda x: -x[1][0])
            if n >= HABITUAL_STARTS and pid not in starters]  # fmt: skip


def known_line(db: Session, match: Match) -> str:
    """Os desfalques já conhecidos, numa linha, para a pesquisa do Claude não repetir o que a fonte licenciada traz."""
    rows = _injuries(db, [match.id]).get(match.id, [])
    if not rows:
        return ""
    teams = {t.api_football_id: t.name for t in db.scalars(select(Team).where(
        Team.id.in_((match.home_team_id, match.away_team_id))))}  # fmt: skip
    parts = [f"{r.name} ({teams.get(r.team_api_id, '?')}, {'fora' if r.status == 'out' else 'dúvida'}, "
             f"{reason_pt(r.reason)})" for r in rows]  # fmt: skip
    return "Desfalques já conhecidos (API-Football): " + "; ".join(parts)


def _injury_view(r: Injury) -> dict[str, Any]:
    return {"player_id": r.player_id, "name": r.name, "status": r.status, "reason": reason_pt(r.reason),
            "fetched_at": as_utc(r.fetched_at).isoformat()}  # fmt: skip


def match_view(db: Session, user_id: uuid.UUID, match: Match) -> dict[str, Any]:
    """Tudo o que se sabe de quem joga num jogo: desfalques pelos dados, titular habitual fora e as notas (web e
    usuário), por time."""
    from intellisports.services.news import notes_for_matches

    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    injuries = _injuries(db, [match.id]).get(match.id, [])
    notes = notes_for_matches(db, user_id, [match.id]).get(match.id, [])
    out: dict[str, Any] = {"match_id": match.id, "lineup": db.get(PrematchOdds, (match.id, LINEUP_SOURCE)) is not None}
    for side, team in (("home", home), ("away", away)):
        api_id = team.api_football_id if team else None
        out[side] = {
            "team": team.name if team else "", "team_id": team.id if team else None, "api_id": api_id,
            "injuries": [_injury_view(r) for r in injuries if r.team_api_id == api_id],
            "habitual_out": habitual_out(db, match, api_id),
            "notes": [{"id": n.id, "kind": n.kind, "status": n.status, "player": n.player, "summary": n.summary,
                       "created_at": as_utc(n.created_at).isoformat(), "model": n.model,
                       "source": "usuário" if n.model == "manual" else "web"}
                      for n in notes if team is not None and n.team_id == team.id],
        }  # fmt: skip
    out["other_notes"] = [{"id": n.id, "summary": n.summary, "created_at": as_utc(n.created_at).isoformat()}
                          for n in notes if n.team_id not in (match.home_team_id, match.away_team_id)]  # fmt: skip
    researched = [as_utc(n.created_at) for n in notes if n.model not in ("manual",)]
    out["researched_at"] = max(researched).isoformat() if researched else None
    return out


def board(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    """A rodada: jogos dos próximos 7 dias com o resumo de desfalques, escalação e notas (o detalhe abre por jogo)."""
    from intellisports.services.news import notes_for_matches
    from intellisports.services.player_board import league_info

    start, _ = football_day(now)
    matches = list(
        db.scalars(
            select(Match)
            .where(Match.kickoff_utc >= start, Match.kickoff_utc < start + timedelta(days=BOARD_DAYS),
                   Match.status.in_(("scheduled", "live")), Match.api_football_id.is_not(None))
            .order_by(Match.kickoff_utc, Match.id)
        )
    )  # fmt: skip
    ids = [m.id for m in matches]
    injuries = _injuries(db, ids)
    notes = notes_for_matches(db, user_id, ids)
    lineups: set[int] = set()
    if ids:
        lineups = set(
            db.scalars(
                select(PrematchOdds.match_id).where(
                    PrematchOdds.match_id.in_(ids), PrematchOdds.source == LINEUP_SOURCE
                )
            )
        )
    teams = {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(
        {m.home_team_id for m in matches} | {m.away_team_id for m in matches})))} if matches else {}  # fmt: skip
    rows: list[dict[str, Any]] = []
    for m in matches:
        home, away = teams.get(m.home_team_id), teams.get(m.away_team_id)
        mine = injuries.get(m.id, [])

        def count(team: Team | None, status: str, mine: list[Injury] = mine) -> int:
            return sum(
                1 for r in mine if team is not None and r.team_api_id == team.api_football_id and r.status == status
            )

        kickoff = as_utc(m.kickoff_utc)
        rows.append({
            "match_id": m.id, "kickoff": kickoff.isoformat(), "status": m.status, "day": (kickoff - start).days,
            "league": league_info(m.league), "home": home.name if home else "", "away": away.name if away else "",
            "home_api_id": home.api_football_id if home else None,
            "away_api_id": away.api_football_id if away else None,
            "out": {"home": count(home, "out"), "away": count(away, "out")},
            "doubtful": {"home": count(home, "doubtful"), "away": count(away, "doubtful")},
            "notes": len(notes.get(m.id, [])), "lineup": m.id in lineups,
        })  # fmt: skip
    counts = [0] * BOARD_DAYS
    for r in rows:
        counts[min(BOARD_DAYS - 1, int(r["day"]))] += 1
    days = [{"offset": i, "date": (start + timedelta(days=i)).astimezone(BRASILIA).date().isoformat(), "games": n}
            for i, n in enumerate(counts)]  # fmt: skip
    fetched = db.scalar(select(Injury.fetched_at).order_by(Injury.fetched_at.desc()).limit(1))
    return {"days": days, "games": rows, "injuries_at": as_utc(fetched).isoformat() if fetched else None}


def notes_by_player(db: Session, match_id: int) -> dict[int, str]:
    """Para as tabelas de jogadores: quem está fora ou em dúvida no jogo (só a marca; não muda a projeção)."""
    return {r.player_id: r.status for r in _injuries(db, [match_id]).get(match_id, [])}
