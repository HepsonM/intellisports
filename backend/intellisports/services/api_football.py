"""API-Football (API-Sports): jogos ao vivo, eventos e estatísticas (Fase 7).

Testado no plano grátis em 23/11/2026:
- `/fixtures?live=all` (todos os jogos ao vivo) e `/fixtures?id=` (um jogo, com eventos, estatísticas e escalações
  numa só resposta) funcionam na temporada atual; consultas por liga e temporada são recusadas
  ("try from 2022 to 2024");
- os dados chegam com 3 a 7 minutos de atraso, e o minuto anda mais devagar que o relógio;
- cota de 100 requisições por dia (zera às 00:00 UTC) e 10 por minuto.

Cada atualização de um jogo acompanhado custa 1 requisição. O saldo informado pela fonte fica em `source_quotas`, e
o coletor para antes de chegar à reserva.
"""

import difflib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import Match, SourceQuota, Team, TeamAlias, as_utc
from intellisports.services.http import HttpNetworkError, HttpResponse, get_json
from intellisports.services.leagues import LEAGUES
from intellisports.services.team_matching import normalize_name

SOURCE = "api_football"
BASE_URL = "https://v3.football.api-sports.io"
LEAGUE_IDS = {"EPL": 39, "SERIE_A": 135, "LA_LIGA": 140, "BUNDESLIGA": 78, "BRASILEIRAO": 71}
# Competições coletadas pelo plano Pro (`services/live_feed.py`), ids conferidos em 24/11/2026.
FEED_LEAGUE_IDS = {
    **LEAGUE_IDS,
    "UCL": 2,
    "UEL": 3,
    "CHAMPIONSHIP": 40,
    "COPA_DO_BRASIL": 73,
    "LIBERTADORES": 13,
    "BRASILEIRAO_B": 72,
    # Ampliação de 15/12/2026 (cobertura conferida em /leagues no mesmo dia).
    "LIGUE_1": 61,
    "LIGUE_2": 62,
    "EREDIVISIE": 88,
    "PRIMEIRA_LIGA": 94,
    "SUPER_LIG": 203,
    "LEAGUE_ONE": 41,
    "LEAGUE_TWO": 42,
    "SERIE_B": 136,
    "SEGUNDA": 141,
    "BUNDESLIGA_2": 79,
    "SCOTLAND_PREM": 179,
    "BELGIUM_PRO": 144,
    "GREECE_SL": 197,
    "AUSTRIA_BL": 218,
    "SWISS_SL": 207,
    "DENMARK_SL": 119,
    "POLAND_EKS": 106,
    "SAUDI_PL": 307,
    "JAPAN_J1": 98,
    "AUSTRALIA_AL": 188,
    "LIGA_MX": 262,
    "MLS": 253,
    "ARGENTINA_LP": 128,
    "COLOMBIA_A": 239,
    "PERU_L1": 281,
    "CHILE_PD": 265,
    "LEAGUE_CUP": 48,
    "FA_CUP": 45,
    "COPPA_ITALIA": 137,
    "COPA_DEL_REY": 143,
    "DFB_POKAL": 81,
    "TACA_PORTUGAL": 96,
    "UECL": 848,
    "SUDAMERICANA": 11,
}
QUOTA_RESERVE = 10  # nunca gastar as últimas 10 requisições do dia (plano grátis)
QUOTA_RESERVE_SHARE = 0.05  # nos planos pagos, 5% do dia (375 no Pro)
LINK_WINDOW = timedelta(hours=3)
FINISHED = {"FT", "AET", "PEN", "AWD", "WO"}
CANCELLED = {"PST", "CANC", "ABD"}
# Pausas temporárias (interrompido, suspenso): o jogo pode voltar; o coletor continua perguntando, sem gravar foto.
PAUSED = {"SUSP", "INT"}

# Estatísticas guardadas, com o nome que a fonte usa.
STAT_KEYS = {
    "Shots on Goal": "shots_on",
    "Shots off Goal": "shots_off",
    "Total Shots": "shots",
    "Blocked Shots": "shots_blocked",
    "Shots insidebox": "shots_in_box",
    "Shots outsidebox": "shots_out_box",
    "Corner Kicks": "corners",
    "Ball Possession": "possession",
    "Fouls": "fouls",
    "Yellow Cards": "yellow",
    "Red Cards": "red",
    "Goalkeeper Saves": "saves",
    "expected_goals": "xg",
}


class ApiFootballError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class FixtureEvent:
    minute: int
    extra: int
    side: str
    type: str
    detail: str
    player: str


@dataclass(frozen=True)
class FixtureState:
    fixture_id: int
    league_id: int
    kickoff_utc: datetime
    status: str
    minute: int
    extra: int | None
    home: str
    away: str
    home_goals: int
    away_goals: int
    stats: dict[str, dict[str, float]] = field(default_factory=dict)
    events: list[FixtureEvent] = field(default_factory=list)
    season: int = 0  # ano de início da temporada na fonte (2026 = 2026/27 na Europa)
    home_id: int = 0  # código dos times na fonte (histórico dos times de copa)
    away_id: int = 0
    referee: str | None = None  # "Anthony Taylor" (a fonte manda "Anthony Taylor, England"); anunciado perto do jogo
    round: str = ""  # fase na fonte ("Final", "Regular Season - 14")


def _number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().rstrip("%")
    try:
        return float(text)
    except ValueError:
        return None


def _int(value: Any) -> int:
    number = _number(value)
    return int(number) if number is not None else 0


def parse_players(item: dict[str, Any], home_id: Any) -> dict[str, dict[str, Any]]:
    """Totais por jogador no jogo até agora (chaves curtas: a foto guarda isso a cada minuto)."""
    out: dict[str, dict[str, Any]] = {}
    for block in item.get("players") or []:
        side = "home" if (block.get("team") or {}).get("id") == home_id else "away"
        for entry in block.get("players") or []:
            player = entry.get("player") or {}
            stats = (entry.get("statistics") or [{}])[0] or {}
            games = stats.get("games") or {}
            if not player.get("id"):
                continue
            shots, goals, passes = stats.get("shots") or {}, stats.get("goals") or {}, stats.get("passes") or {}
            fouls, cards, duels = stats.get("fouls") or {}, stats.get("cards") or {}, stats.get("duels") or {}
            rating = _number(games.get("rating"))
            row = {
                "side": side,
                "name": str(player.get("name") or "")[:60],
                "num": games.get("number"),
                "pos": games.get("position"),
                "sub": bool(games.get("substitute")),
                "min": _int(games.get("minutes")),
                "rating": rating if rating else None,
                "sh": _int(shots.get("total")),
                "sho": _int(shots.get("on")),
                "g": _int(goals.get("total")),
                "a": _int(goals.get("assists")),
                "sv": _int(goals.get("saves")),
                "kp": _int(passes.get("key")),
                "pas": _int(passes.get("total")),
                "duw": _int(duels.get("won")),
                "drs": _int((stats.get("dribbles") or {}).get("success")),
                "tk": _int((stats.get("tackles") or {}).get("total")),
                "fc": _int(fouls.get("committed")),
                "fd": _int(fouls.get("drawn")),
                "yc": _int(cards.get("yellow")),
                "rc": _int(cards.get("red")),
            }
            # Zeros e vazios ficam de fora: a foto de cada minuto fica pequena.
            out[str(player["id"])] = {
                k: v for k, v in row.items() if k in ("side", "name") or v not in (0, None, False)
            }
    return out


def parse_lineups(item: dict[str, Any], home_id: Any, players: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Formação de cada time e, nos titulares, a posição no campo ("linha:coluna"; linha 1 é o goleiro)."""
    formations: dict[str, str] = {}
    for block in item.get("lineups") or []:
        side = "home" if (block.get("team") or {}).get("id") == home_id else "away"
        if block.get("formation"):
            formations[side] = str(block["formation"])[:12]
        for entry in block.get("startXI") or []:
            player = entry.get("player") or {}
            pid = str(player.get("id") or "")
            if not pid:
                continue
            row = players.setdefault(
                pid, {"side": side, "name": str(player.get("name") or "")[:60], "num": player.get("number")}
            )
            row["xi"] = True
            if player.get("grid"):
                row["grid"] = str(player["grid"])[:6]
            row.setdefault("pos", player.get("pos"))
    return formations


def parse_fixture(item: dict[str, Any]) -> FixtureState:
    fixture, teams, goals = item.get("fixture") or {}, item.get("teams") or {}, item.get("goals") or {}
    status = fixture.get("status") or {}
    home_id = (teams.get("home") or {}).get("id")
    stats: dict[str, dict[str, float]] = {}
    for block in item.get("statistics") or []:
        side = "home" if (block.get("team") or {}).get("id") == home_id else "away"
        values = {}
        for entry in block.get("statistics") or []:
            key = STAT_KEYS.get(str(entry.get("type")))
            number = _number(entry.get("value"))
            if key is not None:
                values[key] = number if number is not None else 0.0
        stats[side] = values
    events = []
    for e in item.get("events") or []:
        time = e.get("time") or {}
        events.append(
            FixtureEvent(
                minute=int(time.get("elapsed") or 0),
                extra=int(time.get("extra") or 0),
                side="home" if (e.get("team") or {}).get("id") == home_id else "away",
                type=str(e.get("type") or "")[:12],
                detail=str(e.get("detail") or "")[:60],
                player=str((e.get("player") or {}).get("name") or "")[:120],
            )
        )
    players = parse_players(item, home_id)
    formations = parse_lineups(item, home_id, players)
    if players:
        stats["players"] = players  # type: ignore[assignment]  # guardado junto da foto: quem chutou em cada minuto
    if formations:
        stats["formation"] = formations  # type: ignore[assignment]
    timestamp = fixture.get("timestamp")
    return FixtureState(
        fixture_id=int(fixture.get("id") or 0),
        league_id=int((item.get("league") or {}).get("id") or 0),
        kickoff_utc=datetime.fromtimestamp(int(timestamp), UTC) if timestamp else datetime.now(UTC),
        status=str(status.get("short") or ""),
        minute=int(status.get("elapsed") or 0),
        extra=int(status["extra"]) if status.get("extra") else None,
        home=str((teams.get("home") or {}).get("name") or ""),
        away=str((teams.get("away") or {}).get("name") or ""),
        round=str((item.get("league") or {}).get("round") or ""),
        home_goals=int(goals.get("home") or 0),
        away_goals=int(goals.get("away") or 0),
        stats=stats,
        events=events,
        season=int((item.get("league") or {}).get("season") or 0),
        home_id=int(home_id or 0),
        away_id=int((teams.get("away") or {}).get("id") or 0),
        referee=clean_referee(fixture.get("referee")),
    )


def clean_referee(text: Any) -> str | None:
    """'Anthony Taylor, England' → 'Anthony Taylor'. Vazio → None."""
    if not text:
        return None
    name = " ".join(str(text).split(",")[0].split())
    return name[:80] or None


def record_quota(db: Session, response: HttpResponse, now: datetime) -> None:
    remaining = response.headers.get("x-ratelimit-requests-remaining")
    limit = response.headers.get("x-ratelimit-requests-limit")
    row = db.get(SourceQuota, SOURCE) or SourceQuota(source=SOURCE)
    if remaining is not None:
        try:
            row.remaining = int(remaining)
            row.limit_day = int(limit) if limit else row.limit_day
        except ValueError:
            pass
    row.updated_at = now
    db.merge(row)


def quota_left(db: Session, now: datetime) -> int | None:
    """Saldo conhecido de hoje. A cota zera às 00:00 UTC: um saldo gravado ontem não vale mais."""
    row = db.get(SourceQuota, SOURCE)
    if row is None or row.remaining is None:
        return None
    if as_utc(row.updated_at).date() < now.astimezone(UTC).date():
        return None
    return row.remaining


FREE_DAILY_LIMIT = 100


PLAN_INFO_MAX_AGE = timedelta(hours=12)


def paid_plan(db: Session, now: datetime | None = None) -> bool | None:
    """O plano é pago? Pelo limite diário que a fonte informa nas respostas. None se não houve resposta nas últimas
    12 horas: o plano pode ter mudado (assinatura nova ou vencida), e a próxima resposta da fonte diz qual é."""
    row = db.get(SourceQuota, SOURCE)
    if row is None or not row.limit_day or row.updated_at is None:
        return None
    if (now or datetime.now(UTC)) - as_utc(row.updated_at) > PLAN_INFO_MAX_AGE:
        return None
    return row.limit_day > FREE_DAILY_LIMIT


def quota_reserve(db: Session) -> int:
    row = db.get(SourceQuota, SOURCE)
    limit = row.limit_day if row is not None and row.limit_day else 0
    return max(QUOTA_RESERVE, int(limit * QUOTA_RESERVE_SHARE))


def call(
    db: Session, api_key: str, path: str, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> list[dict[str, Any]]:
    left = quota_left(db, now)
    if left is not None and left <= quota_reserve(db):
        raise ApiFootballError("quota_reserve")
    try:
        response = fetch(f"{BASE_URL}{path}", headers={"x-apisports-key": api_key})
    except HttpNetworkError:
        raise ApiFootballError("network") from None
    record_quota(db, response, now)
    db.commit()
    if response.status == 429:
        raise ApiFootballError("rate_limited")
    if response.status != 200 or not isinstance(response.body, dict):
        raise ApiFootballError("unknown")
    errors = response.body.get("errors")
    if errors:
        text = str(errors).lower()
        if "plan" in text or "season" in text:
            raise ApiFootballError("plan")
        if "request" in text or "limit" in text:
            raise ApiFootballError("quota_exhausted")
        if "token" in text or "key" in text:
            raise ApiFootballError("invalid_key")
        raise ApiFootballError("unknown")
    items = response.body.get("response")
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def fetch_fixture(
    db: Session, api_key: str, fixture_id: int, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> FixtureState | None:
    items = call(db, api_key, f"/fixtures?id={fixture_id}", now, fetch)
    return parse_fixture(items[0]) if items else None


def _similarity(name: str, candidates: set[str]) -> float:
    target = normalize_name(name)
    return max((difflib.SequenceMatcher(None, target, normalize_name(c)).ratio() for c in candidates), default=0.0)


def link_live_fixture(
    db: Session, match: Match, api_key: str, now: datetime, fetch: Callable[..., HttpResponse] = get_json
) -> int | None:
    """Acha o jogo entre os que estão ao vivo agora (1 requisição) e grava o id e os apelidos dos times."""
    if match.api_football_id:
        return match.api_football_id
    league = LEAGUES.get(match.league)
    league_id = LEAGUE_IDS.get(match.league)
    if league is None or league_id is None:
        return None
    states = [parse_fixture(i) for i in call(db, api_key, "/fixtures?live=all", now, fetch)]
    best: tuple[float, FixtureState] | None = None
    for state in states:
        if state.league_id != league_id or abs(state.kickoff_utc - as_utc(match.kickoff_utc)) > LINK_WINDOW:
            continue
        score = pair_score(db, match, state)
        if best is None or score > best[0]:
            best = (score, state)
    if best is None or best[0] < 0.6:
        return None
    link(db, match, best[1], league.country)
    db.commit()
    return best[1].fixture_id


def team_names(db: Session, team_id: int) -> set[str]:
    team = db.get(Team, team_id)
    names = {team.name} if team else set()
    return names | set(db.scalars(select(TeamAlias.alias).where(TeamAlias.team_id == team_id)))


def pair_score(db: Session, match: Match, state: FixtureState) -> float:
    """Semelhança média dos nomes (0 a 1) entre o jogo do banco e o da fonte."""
    return (
        _similarity(state.home, team_names(db, match.home_team_id))
        + _similarity(state.away, team_names(db, match.away_team_id))
    ) / 2


def link(db: Session, match: Match, state: FixtureState, country: str) -> None:
    """Grava o id do jogo na fonte e os nomes dos times como apelidos (sem commit)."""
    match.api_football_id = state.fixture_id
    for name, team_id in ((state.home, match.home_team_id), (state.away, match.away_team_id)):
        exists = db.scalar(
            select(TeamAlias).where(TeamAlias.source == SOURCE, TeamAlias.country == country, TeamAlias.alias == name)
        )
        if exists is None:
            db.add(TeamAlias(source=SOURCE, country=country, alias=name, team_id=team_id))
    db.flush()


# --- Plano e vencimento ----------------------------------------------------------------------------------------------

PLAN_WARN_DAYS = 14  # o painel avisa a partir de 14 dias antes do fim da assinatura


def parse_plan(body: Any) -> tuple[str | None, datetime | None, int | None]:
    """(plano, fim da assinatura, limite do dia) da resposta do `/status`. O e-mail da conta não sai daqui."""
    status = body.get("response") if isinstance(body, dict) else None
    if not isinstance(status, dict):
        return None, None, None
    raw_sub, raw_req = status.get("subscription"), status.get("requests")
    subscription: dict[str, Any] = raw_sub if isinstance(raw_sub, dict) else {}
    requests: dict[str, Any] = raw_req if isinstance(raw_req, dict) else {}
    end = None
    raw = str(subscription.get("end") or "")[:10]
    if raw:
        try:
            end = datetime.fromisoformat(raw).replace(tzinfo=UTC)
        except ValueError:
            end = None
    limit = requests.get("limit_day")
    return (
        str(subscription.get("plan"))[:40] if subscription.get("plan") else None,
        end,
        int(limit) if isinstance(limit, int) else None,
    )


def refresh_plan(db: Session, api_key: str, now: datetime, fetch: Callable[..., HttpResponse] = get_json) -> str:
    """Consulta o `/status` (não gasta cota) e grava plano e fim da assinatura. Sem commit de erro: só registra."""
    try:
        response = fetch(f"{BASE_URL}/status", headers={"x-apisports-key": api_key})
    except HttpNetworkError:
        raise ApiFootballError("network") from None
    if response.status != 200:
        raise ApiFootballError("rate_limited" if response.status == 429 else "unknown")
    plan, end, limit = parse_plan(response.body)
    row = db.get(SourceQuota, SOURCE) or SourceQuota(source=SOURCE)
    row.plan_name, row.plan_end, row.plan_checked_at = plan, end, now
    if limit:
        row.limit_day = limit
        # O saldo do dia também vem aqui: sem isso, o saldo gravado antes de uma renovação (ex.: 79 do plano grátis)
        # travava todas as chamadas na reserva até a cota virar à meia-noite UTC.
        raw_req = response.body.get("response", {}).get("requests") if isinstance(response.body, dict) else None
        used = raw_req.get("current") if isinstance(raw_req, dict) else None
        if isinstance(used, int):
            row.remaining, row.updated_at = max(limit - used, 0), now
    db.merge(row)
    db.commit()
    days = (end.date() - now.date()).days if end else None
    return f"plano {plan or '?'}" + (f", vence em {end:%d/%m/%Y} ({days} dias)" if end else "")


def plan_view(db: Session, now: datetime) -> dict[str, Any]:
    row = db.get(SourceQuota, SOURCE)
    end = as_utc(row.plan_end) if row is not None and row.plan_end else None
    days = (end.date() - now.date()).days if end else None
    paid = paid_plan(db, now)
    return {
        "plan": row.plan_name if row else None,
        "end": end.isoformat() if end else None,
        "days_left": days,
        "paid": paid,
        "checked_at": as_utc(row.plan_checked_at).isoformat() if row and row.plan_checked_at else None,
        "warn": paid is False or (days is not None and days <= PLAN_WARN_DAYS),
    }
