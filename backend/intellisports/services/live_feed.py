"""Coletor de vários jogos ao vivo pela API-Football (plano Pro, assinado em 24/11/2026).

Só funciona em plano pago: com o grátis (100 requisições por dia), o sistema volta ao acompanhamento de um jogo por vez
(`services/live.py`). O plano é conhecido pelo limite diário que a própria fonte informa em cada resposta.

1. **Agenda** (`run_schedule`, a cada 6 horas, 2 requisições): os jogos de hoje e de amanhã das 11 competições.
   - Nas 5 ligas do projeto, o jogo do calendário é pareado pelo horário e pelos nomes dos times.
   - Nas competições só do ao vivo, o jogo é criado no banco, com os times pareados pelos apelidos já gravados ou por
     nome. Sem par seguro, o time é criado.
2. **Fotos** (`poll_due`, a cada 60 segundos, só quando há jogo na janela): uma requisição para até 20 jogos
   (`/fixtures?ids=`), com placar, eventos e estatísticas com xG. Cada foto passa pelas regras de alerta.
3. **Odds pré-jogo** (até 1 hora antes do apito, 1 requisição por jogo): Pinnacle e média das casas, só para a força
   dos times no modelo ao vivo. Nunca viram preço de aposta.

Cuidados com o limite da fonte (artigo da API-Football sobre IPs compartilhados):
- ritmo fixo, sem rajadas: no máximo 1 lote por minuto, com 1 segundo entre requisições;
- no erro 429, recua (2, 4, 8 e até 16 minutos) em vez de insistir;
- reserva de 5% da cota do dia;
- um coletor só: o painel nunca chama a fonte.

4. **Fotos finais que faltaram** (`recover_finals`, ao ligar e a cada 15 minutos): se o notebook caiu no meio do jogo, a
   última foto fica parada e as entradas esperariam o CSV. Passadas 3 horas do apito, o coletor pede uma vez a ficha
   final dos jogos dos últimos 7 dias sem foto final. O buraco no meio do jogo continua: nada é inventado para os
   minutos perdidos, e nenhuma regra de alerta é avaliada com essa foto.
"""

import difflib
import logging
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import mean
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import (
    AlertRule,
    JobRun,
    LiveOdds,
    LiveSnapshot,
    LiveTrack,
    Match,
    PrematchOdds,
    Team,
    TeamAlias,
    as_utc,
)
from intellisports.services import alerts, api_football, live, notifications, odds_math, prelive, team_history
from intellisports.services.connections import API_FOOTBALL
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.http import HttpResponse, get_json
from intellisports.services.leagues import (
    API_SEASON_SHIFT,
    API_STATS_LEAGUES,
    LEAGUES,
    LIVE_ONLY_LEAGUES,
    STUDY_LEAGUES,
    League,
    europe_season_label,
)
from intellisports.services.team_matching import normalize_name

logger = logging.getLogger("intellisports.live_feed")

SOURCE = live.API_FOOTBALL_SOURCE
TICK = timedelta(seconds=60)
# Fotos a cada 30 s (pedido do usuário, 19/12/2026) enquanto a cota do dia tiver folga; a foto do mesmo minuto
# substitui a anterior (`live.store_state(one_per_minute=True)`). As odds ao vivo continuam 1 vez por minuto.
TICK_FAST = timedelta(seconds=30)
FAST_QUOTA_FLOOR = 2500
LIVE_ODDS_EVERY = timedelta(seconds=55)
BATCH = 20  # máximo de jogos por consulta `ids=` na API-Football
SPACING_SECONDS = 1.0
WINDOW_BEFORE = timedelta(minutes=1)  # começa a pedir fotos 1 minuto antes do apito marcado
WINDOW_AFTER = timedelta(hours=3)
LINK_WINDOW = timedelta(hours=3)
ODDS_FROM = timedelta(minutes=60)
# Odds antecipadas (tela Linhas e Odds de valor): as casas publicam dias antes. Fonte separada para não mexer na foto
# de 1 hora antes, que o modelo ao vivo, o pré-live e os protocolos registrados usam.
EARLY_SOURCE = "api_football_early"
EARLY_HORIZON = timedelta(hours=48)
EARLY_REFRESH = timedelta(hours=3)
EARLY_MAX_PER_RUN = 150
EARLY_MAX_WHILE_LIVE = 15  # com jogo rolando: ~30 s por rodada (a cada 15 min), para não abrir buraco nas fotos
EARLY_QUOTA_FLOOR = 2500  # a mesma reserva do ao vivo usada no importador do histórico
ODDS_RETRY_WITHIN = timedelta(minutes=15)  # sem odds na primeira tentativa: mais uma, nos 15 minutos finais
ODDS_PER_TICK = 5
BACKOFF_START = timedelta(minutes=2)
BACKOFF_MAX = timedelta(minutes=16)
TEAM_MATCH_MIN = 0.8
TEAM_MATCH_MARGIN = 0.1
# Países onde procurar o par de um time de copa: os das 5 ligas e os das ligas só de pesquisa (sem isso, Benfica ou
# Beşiktaş viravam um time "World" duplicado).
# Cada continente no seu grupo: sem isso, o "Barcelona SC" do Equador se parecia com o Barcelona.
EUROPE_POOLS = (
    "England", "Italy", "Spain", "Germany", "France", "Netherlands", "Portugal", "Turkey", "Scotland", "Belgium",
    "Greece", "Austria", "Switzerland", "Denmark", "Poland",
)  # fmt: skip
SOUTH_AMERICA_POOLS = ("Brazil", "Argentina", "Colombia", "Peru", "Chile")
CUP_POOLS = {"LIBERTADORES": SOUTH_AMERICA_POOLS, "SUDAMERICANA": SOUTH_AMERICA_POOLS}
FEED_JOB = "live_feed"
FEED_LEAGUES: dict[str, League] = {**LEAGUES, **LIVE_ONLY_LEAGUES}
CODE_BY_API_ID = {api_id: code for code, api_id in api_football.FEED_LEAGUE_IDS.items()}
STOPPED = api_football.FINISHED | api_football.CANCELLED
RECOVER_EVERY = timedelta(minutes=15)
RECOVER_LOOKBACK = timedelta(days=7)  # o mesmo prazo em que as entradas desistem de esperar o resultado


@dataclass
class FeedState:
    last_tick: datetime | None = None
    backoff: timedelta | None = None
    backoff_until: datetime | None = None
    last_recover: datetime | None = None
    last_live_odds: datetime | None = None


_state = FeedState()


def reset() -> None:
    """Zera o ritmo e o recuo (testes e reinício do coletor)."""
    global _state
    _state = FeedState()
    _players_signature.clear()
    _lineup_checked.clear()


def enabled(db: Session, now: datetime) -> bool | None:
    return api_football.paid_plan(db, now)


# --- Agenda --------------------------------------------------------------------------------------------------------


def season_name(league: League, api_year: int) -> str:
    """Temporada no banco a partir da temporada da API-Football."""
    year = api_year - API_SEASON_SHIFT.get(league.id, 0)
    return europe_season_label(year) if league.calendar == "europe" else str(year)


def season_label(league: League, state: api_football.FixtureState) -> str:
    return season_name(league, state.season or state.kickoff_utc.year)


def match_status(code: str) -> str:
    if code in api_football.FINISHED:
        return "finished"
    if code in ("PST",):
        return "postponed"
    if code in api_football.CANCELLED:
        return "cancelled"
    return "scheduled" if code in ("NS", "TBD") else "live"


def _score(name: str, candidate: str) -> float:
    return difflib.SequenceMatcher(None, normalize_name(name), normalize_name(candidate)).ratio()


def resolve_team(db: Session, league: League, name: str, api_id: int = 0) -> int:
    """Id do time no banco: código da API-Football já conhecido, apelido gravado, nome parecido sem ambiguidade ou,
    sem par seguro, um time novo (com o código, para não duplicar de novo).

    O código vem primeiro porque os nomes variam entre as fontes ("Atletico Goianiense" na API, "Atletico GO" nos
    CSVs): pelo nome, o par era ambíguo com o "Atletico-MG" e o coletor criava um time repetido. O importador do
    histórico (`api_football_history`) grava o código dos times das ligas pareando os jogos por data e placar.
    """
    if api_id:
        by_code = db.scalars(select(Team).where(Team.api_football_id == api_id)).first()
        if by_code is not None:
            if by_code.country == "World" and league.country != "World":  # visto antes só em copa: ganha o país
                same = db.scalar(select(Team.id).where(Team.country == league.country, Team.name == by_code.name))
                if same is None:
                    by_code.country = league.country
            return by_code.id
    aliases = list(db.scalars(select(TeamAlias).where(TeamAlias.source == SOURCE, TeamAlias.alias == name)))
    if api_id:  # apelido de um clube que tem outro código na fonte não vale
        codes = {a.id: db.scalar(select(Team.api_football_id).where(Team.id == a.team_id)) for a in aliases}
        aliases = [a for a in aliases if codes[a.id] in (None, api_id)]
    if aliases:
        same_country = [a for a in aliases if a.country == league.country]
        return (same_country or aliases)[0].team_id
    countries = CUP_POOLS.get(league.id, EUROPE_POOLS) if league.country == "World" else (league.country,)
    # Cada time concorre com o nome do banco e com os apelidos de todas as fontes (o football-data.org usa o nome
    # oficial, "Manchester United FC", que se parece mais com o da API-Football do que o "Man United" dos CSVs).
    labels: dict[int, set[str]] = {}
    for known in db.scalars(select(Team).where(Team.country.in_(countries))):
        # Outro código na mesma fonte = outro clube, por mais parecido que seja o nome (Gimnasia de La Plata e de
        # Mendoza; erro visto na importação de 15/12/2026).
        if api_id and known.api_football_id is not None and known.api_football_id != api_id:
            continue
        labels.setdefault(known.id, set()).add(known.name)
    for alias in db.scalars(select(TeamAlias).where(TeamAlias.team_id.in_(list(labels)))):
        labels[alias.team_id].add(alias.alias)
    target = normalize_name(name)
    exact = [team_id for team_id, names in labels.items() if target in {normalize_name(n) for n in names}]
    if len(exact) == 1:
        return exact[0]
    scored = sorted(((max(_score(name, n) for n in names), team_id) for team_id, names in labels.items()), reverse=True)
    if scored and scored[0][0] >= TEAM_MATCH_MIN:
        second = scored[1][0] if len(scored) > 1 else 0.0
        if scored[0][0] - second >= TEAM_MATCH_MARGIN:
            return scored[0][1]
    country = "World" if league.country == "World" else league.country
    team = db.scalar(select(Team).where(Team.country == country, Team.name == name))
    if team is not None and api_id and team.api_football_id not in (None, api_id):  # homônimo: o código distingue
        name = f"{name[:88]} ({api_id})"
        team = None
    if team is None:
        team = Team(country=country, name=name[:100], api_football_id=api_id or None)
        db.add(team)
        db.flush()
    elif api_id and team.api_football_id is None:
        team.api_football_id = api_id
    return team.id


def _link_calendar(db: Session, code: str, state: api_football.FixtureState) -> bool:
    kickoff = state.kickoff_utc
    candidates = db.scalars(
        select(Match).where(
            Match.league == code,
            Match.api_football_id.is_(None),
            Match.kickoff_utc >= kickoff - LINK_WINDOW,
            Match.kickoff_utc <= kickoff + LINK_WINDOW,
        )
    ).all()
    scored = sorted(((api_football.pair_score(db, m, state), m) for m in candidates), key=lambda x: -x[0])
    if not scored or scored[0][0] < 0.6:
        return False
    api_football.link(db, scored[0][1], state, LEAGUES[code].country)
    return True


def create_live_only(db: Session, code: str, state: api_football.FixtureState) -> Match:
    league = LIVE_ONLY_LEAGUES[code]
    home_id = resolve_team(db, league, state.home, state.home_id)
    away_id = resolve_team(db, league, state.away, state.away_id)
    base = season_label(league, state)
    # Copa: o mesmo confronto pode se repetir na temporada (fase de liga e mata-mata). A chave única do banco é
    # (competição, temporada, mandante, visitante), então a repetição ganha um sufixo na temporada.
    for suffix in ("", "#2", "#3", "#4"):
        season = f"{base}{suffix}"
        existing = db.scalar(
            select(Match).where(
                Match.league == code,
                Match.season == season,
                Match.home_team_id == home_id,
                Match.away_team_id == away_id,
            )
        )
        if existing is None:
            match = Match(
                league=code,
                season=season,
                kickoff_utc=state.kickoff_utc,
                kickoff_has_time=True,
                home_team_id=home_id,
                away_team_id=away_id,
                status=match_status(state.status),
                source=SOURCE,
            )
            db.add(match)
            db.flush()
            api_football.link(db, match, state, league.country)
            return match
        if existing.api_football_id is None:  # o jogo já veio do CSV de pesquisa (Championship)
            api_football.link(db, existing, state, league.country)
            return existing
    raise ValueError("confronto repetido demais na temporada")


def upsert_fixture(db: Session, code: str, state: api_football.FixtureState) -> str:
    """Um jogo da agenda: 'known', 'linked', 'created' ou 'unlinked'. Sem commit. O árbitro, quando anunciado,
    entra no jogo (o modelo de cartões usa)."""
    result = _upsert_fixture(db, code, state)
    match = db.scalar(select(Match).where(Match.api_football_id == state.fixture_id))
    if match is not None:
        if state.referee and match.referee is None:
            match.referee = state.referee
        if is_neutral(code, state.round):
            match.neutral = True
    return result


# Copas com final em jogo único, em campo neutro (Libertadores desde 2019; Champions e Liga Europa). A Copa do Brasil
# decide em dois jogos, cada um no campo de um time.
SINGLE_MATCH_FINALS = {
    "LIBERTADORES", "UCL", "UEL", "UECL", "SUDAMERICANA", "LEAGUE_CUP", "FA_CUP", "COPPA_ITALIA", "COPA_DEL_REY",
    "DFB_POKAL", "TACA_PORTUGAL",
}  # fmt: skip


def is_neutral(code: str, round_name: str) -> bool:
    return code in SINGLE_MATCH_FINALS and round_name.strip().lower() == "final"


def _upsert_fixture(db: Session, code: str, state: api_football.FixtureState) -> str:
    match = db.scalar(select(Match).where(Match.api_football_id == state.fixture_id))
    if match is not None:
        if match.league in LIVE_ONLY_LEAGUES:  # nas ligas do calendário, quem manda no horário é o calendário
            match.kickoff_utc = state.kickoff_utc
            if match.status not in ("finished",):
                match.status = match_status(state.status)
        return "known"
    if code in LEAGUES:
        return "linked" if _link_calendar(db, code, state) else "unlinked"
    create_live_only(db, code, state)
    return "created"


def _record(db: Session, name: str, now: datetime, ok: bool, detail: str) -> None:
    run = db.get(JobRun, name) or JobRun(name=name)
    run.last_run_at, run.ok, run.detail = now, ok, detail[:500]
    db.merge(run)
    db.commit()


def run_schedule(db: Session, settings: Settings, now: datetime, fetch: Callable[..., HttpResponse] = get_json) -> str:
    """Agenda de hoje e amanhã (UTC). Devolve o resumo gravado em `job_runs`."""
    if enabled(db, now) is False:
        return "plano grátis: agenda desligada"
    try:
        key = load_secret(db, settings, API_FOOTBALL)
    except MissingCredentialError:
        return "sem chave da API-Football"
    counts = {"known": 0, "linked": 0, "created": 0, "unlinked": 0}
    today = now.astimezone(UTC).date()
    for day in (today, today + timedelta(days=1), today + timedelta(days=2)):  # 3 dias: odds antecipadas
        items = api_football.call(db, key, f"/fixtures?date={day.isoformat()}", now, fetch)
        if enabled(db, now) is False:
            return "plano grátis: agenda desligada"
        states = [api_football.parse_fixture(i) for i in items]
        ours = [(CODE_BY_API_ID[s.league_id], s) for s in states if s.league_id in CODE_BY_API_ID]
        # As ligas do calendário primeiro: os apelidos que elas gravam ajudam a parear os times nas copas.
        ours.sort(key=lambda cs: (cs[0] not in LEAGUES, cs[1].kickoff_utc))
        for code, state in ours:
            try:
                with db.begin_nested():
                    counts[upsert_fixture(db, code, state)] += 1
                    team_history.learn_ids(db, state)
            except (IntegrityError, ValueError):
                counts["unlinked"] += 1
        db.commit()
    return (
        f"{counts['created']} jogos criados, {counts['linked']} pareados com o calendário, "
        f"{counts['known']} já conhecidos, {counts['unlinked']} sem par"
    )


# --- Odds pré-jogo -------------------------------------------------------------------------------------------------


def parse_odds(items: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    """(casas, preços): Pinnacle e média das casas em 1X2 e mais/menos 2,5, só com mercados completos e plausíveis."""
    books = (items[0].get("bookmakers") if items else None) or []
    collected: dict[str, list[dict[str, float]]] = {"1x2": [], "ou2.5": [], "c10": []}
    pinnacle: dict[str, Any] = {}
    card_books: dict[str, dict[str, dict[str, float]]] = {}
    corner_books: dict[str, dict[str, dict[str, float]]] = {}
    shots_on_books: dict[str, dict[str, dict[str, float]]] = {}
    team_corner_books: dict[str, dict[str, dict[str, dict[str, float]]]] = {"home": {}, "away": {}}
    extra_books: dict[str, dict[str, Any]] = {}
    for book in books:
        bets = {str(b.get("name")): b.get("values") or [] for b in book.get("bets") or []}
        winner = {str(v.get("value")): api_football._number(v.get("odd")) for v in bets.get("Match Winner", [])}
        totals = {str(v.get("value")): api_football._number(v.get("odd")) for v in bets.get("Goals Over/Under", [])}
        early = {str(v.get("value")): api_football._number(v.get("odd")) for v in bets.get(EARLY_CORNERS_BET, [])}
        markets = {
            "1x2": {"home": winner.get("Home"), "draw": winner.get("Draw"), "away": winner.get("Away")},
            "ou2.5": {"over": totals.get("Over 2.5"), "under": totals.get("Under 2.5")},
            "c10": {"over": early.get("Over 0.5"), "under": early.get("Under 0.5")},
        }
        name = str(book.get("name") or "").lower()
        # Linhas de cartões de cada casa (estudo do modelo de cartões): a contagem de cada casa pode diferir, então
        # ficam separadas por casa, nunca em média.
        card_lines = _over_under_lines(bets.get(CARDS_BET, []))
        if card_lines:
            card_books[name] = card_lines
        corner_lines = _over_under_lines(bets.get(CORNERS_BET, []))
        if corner_lines:
            corner_books[name] = corner_lines
        shots_on_lines = _over_under_lines(bets.get(SHOTS_ON_BET, []))
        if shots_on_lines:
            shots_on_books[name] = shots_on_lines
        for side, bet in (("home", HOME_CORNERS_BET), ("away", AWAY_CORNERS_BET)):
            side_lines = _over_under_lines(bets.get(bet, []))
            if side_lines:
                team_corner_books[side][name] = side_lines
        for key, bets_of in PLAYER_BETS.items():  # mercado de jogadores, por casa
            merged: dict[str, dict[str, float]] = {}
            for bet in bets_of:
                for player, offered in _player_lines(bets.get(bet, [])).items():
                    merged.setdefault(player, {}).update(offered)
            if merged:
                extra_books.setdefault(f"{key}_books", {})[name] = merged
        for key, (bet, reader) in EXTRA_BETS.items():  # demais mercados por casa (diário pré-live)
            found = reader(bets.get(bet, []))
            if found:
                extra_books.setdefault(key, {})[name] = found
        if name == "pinnacle":  # linhas de escanteios da casa afiada: referência para estimar o ritmo de escanteios
            for key, bet in (("corners_lines", CORNERS_BET), ("corners_ht_lines", "Total Corners (1st Half)")):
                lines = _over_under_lines(bets.get(bet, []))
                if lines:
                    pinnacle[key] = lines
        for market, raw in markets.items():
            if not all(p is not None and p > 1.0 for p in raw.values()):
                continue
            prices = {k: float(v) for k, v in raw.items() if v is not None}
            if not odds_math.plausible_market(name, list(prices.values())):
                continue
            collected[market].append(prices)
            if name == "pinnacle":
                pinnacle[market] = prices
    average = {
        market: {k: round(mean(p[k] for p in rows), 4) for k in rows[0]} for market, rows in collected.items() if rows
    }
    prices_out: dict[str, Any] = {}
    if pinnacle:
        prices_out["pinnacle"] = pinnacle
    if average:
        prices_out["market_avg"] = average
    if collected["c10"]:
        prices_out["c10_books"] = len(collected["c10"])
    if card_books:
        prices_out["cards_lines"] = card_books
    if corner_books:
        prices_out["corners_books"] = corner_books
    if shots_on_books:
        prices_out["shots_on_books"] = shots_on_books
    for side, by_book in team_corner_books.items():
        if by_book:
            prices_out[f"{side}_corners_books"] = by_book
    prices_out.update(extra_books)
    return (len(collected["1x2"]) if average else 0), prices_out


CORNERS_BET = "Corners Over Under"  # linhas de escanteios por casa (a Pinnacle também fica em pinnacle.corners_lines)
HOME_CORNERS_BET = "Home Corners Over/Under"  # escanteios do mandante, por casa (conferido em 27/11/2026)
AWAY_CORNERS_BET = "Away Corners Over/Under"
SHOTS_ON_BET = "Total ShotOnGoal"  # chutes no gol no jogo (quase só Bet365), conferido em 27/11/2026
CARDS_BET = "Cards Over/Under"  # linhas de cartões pré-jogo (Pinnacle, Bet365, Betano...), conferido em 27/11/2026
EARLY_CORNERS_BET = "Corners. total between 0 and 10m"  # mais/menos 0,5 escanteio nos 10 primeiros minutos


def _extra_bets() -> dict[str, tuple[str, Callable[[list[dict[str, Any]]], Any]]]:
    """Chave nas odds pré-jogo → (nome do mercado na API-Football, leitor). Nomes conferidos em 28/11/2026."""
    return {
        "home_cards_books": ("Home Team Total Cards", _over_under_lines),
        "away_cards_books": ("Away Team Total Cards", _over_under_lines),
        "home_goals_books": ("Total - Home", _over_under_lines),
        "away_goals_books": ("Total - Away", _over_under_lines),
        "goals_ou_books": ("Goals Over/Under", _over_under_lines),
        "goals_ah_books": ("Asian Handicap", _handicap_lines),
        "goals_1x2_books": ("Match Winner", _three_way),
        "goals_dc_books": ("Double Chance", _double_chance),
        "btts_books": ("Both Teams Score", _yes_no),
        "corners_ah_books": ("Corners Asian Handicap", _handicap_lines),
        "corners_1x2_books": ("Corners 1x2", _three_way),
        "cards_ah_books": ("Cards Asian Handicap", _handicap_lines),
    }


def _handicap_lines(values: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """{"-1": {"home", "away"}} pela linha do mandante: a fonte escreve "Home -1" e "Away -1" para a mesma linha
    (o visitante com +1), conferido com a Pinnacle em 28/11/2026."""
    lines: dict[str, dict[str, float]] = {}
    for v in values:
        side, _, line = str(v.get("value") or "").partition(" ")
        odd = api_football._number(v.get("odd"))
        if side in ("Home", "Away") and odd and odd > 1 and line:
            try:
                key = f"{float(line):g}"
            except ValueError:
                continue
            lines.setdefault(key, {})[side.lower()] = float(odd)
    return {k: v for k, v in lines.items() if len(v) == 2}


def _named(values: list[dict[str, Any]], names: dict[str, str]) -> dict[str, float]:
    """Mercado de seleções nomeadas (1x2, dupla chance, ambos marcam), só completo."""
    out = {}
    for v in values:
        key = names.get(str(v.get("value") or ""))
        odd = api_football._number(v.get("odd"))
        if key and odd and odd > 1:
            out[key] = float(odd)
    return out if len(out) == len(names) else {}


def _three_way(values: list[dict[str, Any]]) -> dict[str, float]:
    return _named(values, {"Home": "home", "Draw": "draw", "Away": "away"})


def _double_chance(values: list[dict[str, Any]]) -> dict[str, float]:
    return _named(values, {"Home/Draw": "1x", "Home/Away": "12", "Draw/Away": "x2"})


def _yes_no(values: list[dict[str, Any]]) -> dict[str, float]:
    return _named(values, {"Yes": "yes", "No": "no"})


# Mercado de jogadores (Bet365, conferido em 30/11/2026): "Nome - N" = N ou mais. Só o lado "sim" existe, então a margem
# de cada linha não sai das odds; o estudo dos props usa a odd crua (folga de valor esperado, ver o protocolo).
PLAYER_BETS = {
    "player_shots": ("Home Player Shots", "Away Player Shots"),
    "player_fouls": ("Player Fouls Committed",),
    "player_saves": ("Goalkeeper Saves",),
}


def _player_lines(values: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """{"Nome": {"2": odd}}: N ou mais."""
    out: dict[str, dict[str, float]] = {}
    for v in values:
        name, sep, n = str(v.get("value") or "").strip().rpartition(" - ")
        odd = api_football._number(v.get("odd"))
        if sep and n.strip().isdigit() and odd and odd > 1:
            out.setdefault(name.strip(), {})[n.strip()] = float(odd)
    return out


def _over_under_lines(values: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """{"9.5": {"over", "under"}} só com as linhas que têm os dois lados (sem "Exactly")."""
    lines: dict[str, dict[str, float]] = {}
    for v in values:
        side, _, line = str(v.get("value") or "").partition(" ")
        odd = api_football._number(v.get("odd"))
        if side in ("Over", "Under") and odd and odd > 1 and line:
            lines.setdefault(line, {})[side.lower()] = float(odd)
    return {k: v for k, v in lines.items() if len(v) == 2}


EXTRA_BETS = _extra_bets()


def _odds_due(db: Session, match: Match, now: datetime) -> bool:
    kickoff = as_utc(match.kickoff_utc)
    if not (now < kickoff <= now + ODDS_FROM):
        return False
    row = db.get(PrematchOdds, (match.id, SOURCE))
    if row is None:
        return True
    return (
        row.books == 0 and kickoff - now <= ODDS_RETRY_WITHIN and as_utc(row.captured_at) < kickoff - ODDS_RETRY_WITHIN
    )


def early_refresh(match: Match, now: datetime) -> timedelta:
    """De quanto em quanto tempo renovar a foto antecipada. Nas competições dos estudos, sempre 3 h; nas novas, menos
    vezes enquanto o jogo está longe (economia de cota) e as mesmas 3 h nas últimas 8 h."""
    left = as_utc(match.kickoff_utc) - now
    if match.league in STUDY_LEAGUES or left <= timedelta(hours=8):
        return EARLY_REFRESH
    return timedelta(hours=12) if left > timedelta(hours=24) else timedelta(hours=6)


def run_early_odds(
    db: Session,
    settings: Settings,
    now: datetime,
    fetch: Callable[..., HttpResponse] = get_json,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Odds pré-jogo dos jogos das próximas 48 horas, renovadas a cada 3 horas (fonte `api_football_early`)."""
    if enabled(db, now) is False:
        return "plano grátis: odds antecipadas desligadas"
    try:
        key = load_secret(db, settings, API_FOOTBALL)
    except MissingCredentialError:
        return "sem chave da API-Football"
    candidates = db.scalars(
        select(Match)
        .where(
            Match.status == "scheduled",
            Match.api_football_id.is_not(None),
            Match.kickoff_utc > now + ODDS_FROM,
            Match.kickoff_utc <= now + EARLY_HORIZON,
        )
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    due = []
    for match in candidates:
        row = db.get(PrematchOdds, (match.id, EARLY_SOURCE))
        if row is None or as_utc(row.captured_at) <= now - early_refresh(match, now) + timedelta(minutes=10):
            due.append(match)
    due = due[: EARLY_MAX_WHILE_LIVE if window_matches(db, now) else EARLY_MAX_PER_RUN]
    asked = priced = 0
    for match in due:
        left = api_football.quota_left(db, now)
        if left is not None and left <= EARLY_QUOTA_FLOOR:
            break
        if asked:
            sleep(SPACING_SECONDS)
        items = api_football.call(db, key, f"/odds?fixture={match.api_football_id}", now, fetch)
        books, prices = parse_odds(items)
        row = db.get(PrematchOdds, (match.id, EARLY_SOURCE)) or PrematchOdds(match_id=match.id, source=EARLY_SOURCE)
        row.captured_at, row.books, row.prices = now, books, prices
        db.merge(row)
        db.commit()
        asked += 1
        priced += int(books > 0)
    return f"{asked} de {len(due)} jogos consultados, {priced} com odds"


def store_odds(db: Session, match: Match, items: list[dict[str, Any]], now: datetime) -> int:
    books, prices = parse_odds(items)
    row = db.get(PrematchOdds, (match.id, SOURCE)) or PrematchOdds(match_id=match.id, source=SOURCE)
    row.captured_at, row.books, row.prices = now, books, prices
    db.merge(row)
    return books


# --- Escalação e odds de props perto do apito (01/12/2026; escalação de todos os jogos desde 02/12) ----------------
# A escalação de todos os jogos acompanhados vem da consulta `/fixtures?ids=` (até 20 jogos por requisição; sai ~20 a
# 40 min antes do apito) e aparece na tela Jogadores (✓ / ✗). Só nos jogos em que a foto antecipada mostrou chutes de
# jogador na Bet365 (estudo dos chutes do jogador): com a escalação, uma foto de odds (decisão) e outra ~5 min antes do
# apito (fechamento, para o CLV). Desde 12/12/2026, a foto de ~5 min também sai nos jogos com entrada no diário.
LINEUP_SOURCE = "api_football_lineup"
CLOSE_SOURCE = "api_football_close"
LINEUP_FROM = timedelta(minutes=50)
LINEUP_RECHECK = timedelta(minutes=5)
LINEUP_ODDS_UNTIL = timedelta(minutes=8)  # a foto da decisão precisa de 8+ min até o apito
CLOSE_WITHIN = timedelta(minutes=6)
PROPS_PER_TICK = 6
LINEUP_PER_TICK = BATCH  # uma requisição traz até 20 jogos
_lineup_checked: dict[int, datetime] = {}


def parse_starting_xi(item: dict[str, Any]) -> dict[str, Any] | None:
    """{"home": [ids], "away": [ids], "names": {id: nome}} só quando os dois times têm os 11 titulares."""
    home_id = ((item.get("teams") or {}).get("home") or {}).get("id")
    out: dict[str, Any] = {"home": [], "away": [], "names": {}}
    for block in item.get("lineups") or []:
        side = "home" if (block.get("team") or {}).get("id") == home_id else "away"
        for entry in block.get("startXI") or []:
            player = entry.get("player") or {}
            if player.get("id"):
                out[side].append(int(player["id"]))
                out["names"][str(player["id"])] = str(player.get("name") or "")[:60]
    return out if len(out["home"]) == 11 and len(out["away"]) == 11 else None


def _has_player_props(db: Session, match: Match) -> bool:
    if match.league not in STUDY_LEAGUES:  # só o estudo dos chutes do jogador usa, e ele fica nas 11 competições
        return False
    row = db.get(PrematchOdds, (match.id, EARLY_SOURCE))
    return bool(((row.prices or {}).get("player_shots_books") or {}).get("bet365")) if row is not None else False


def _has_journal_entry(db: Session, match: Match) -> bool:
    """Jogo com entrada no diário pré-live (sistema ou método do usuário): ganha a foto de ~5 min antes do apito, para
    medir o CLV com um fechamento que se mexe (12/12/2026; ~1 requisição por jogo)."""
    from intellisports.models import PreliveJournalEntry

    found = db.scalar(select(PreliveJournalEntry.id).where(PreliveJournalEntry.match_id == match.id).limit(1))
    return found is not None


def store_lineup(
    db: Session, match: Match, xi: dict[str, Any], now: datetime, books: int = 0, prices: dict[str, Any] | None = None
) -> None:
    row = PrematchOdds(match_id=match.id, source=LINEUP_SOURCE)
    row.captured_at, row.books, row.prices = now, books, {**(prices or {}), "lineup": xi}
    db.merge(row)
    db.commit()


def props_candidates(db: Session, now: datetime) -> tuple[list[Match], list[Match]]:
    """(jogos para buscar a escalação, jogos para a foto de fechamento)."""
    rows = db.scalars(
        select(Match)
        .where(
            Match.api_football_id.is_not(None),
            Match.status == "scheduled",
            Match.kickoff_utc > now,
            Match.kickoff_utc <= now + LINEUP_FROM,
        )
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    lineup, close = [], []
    for match in rows:
        left = as_utc(match.kickoff_utc) - now
        if db.get(PrematchOdds, (match.id, LINEUP_SOURCE)) is None:
            checked = _lineup_checked.get(match.id)
            if checked is None or now - checked >= LINEUP_RECHECK:
                lineup.append(match)
        if (
            left <= CLOSE_WITHIN
            and (_has_player_props(db, match) or _has_journal_entry(db, match))
            and db.get(PrematchOdds, (match.id, CLOSE_SOURCE)) is None
        ):
            close.append(match)
    return lineup[:LINEUP_PER_TICK], close[:PROPS_PER_TICK]


def poll_props(
    db: Session,
    key: str,
    now: datetime,
    due: tuple[list[Match], list[Match]],
    fetch: Callable[..., HttpResponse],
    sleep: Callable[[float], None],
    first: bool,
) -> tuple[bool, int, int]:
    """Escalação + odds da decisão, e a foto de fechamento. Devolve (first, escalações gravadas, fechamentos)."""
    from intellisports.services import player_props_protocol  # tardia: o protocolo lê o modelo de props

    lineup, close = due
    ready: list[tuple[Match, dict[str, Any]]] = []
    if lineup:
        if not first:
            sleep(SPACING_SECONDS)
        first = False
        by_fixture = {m.api_football_id: m for m in lineup}
        for match in lineup:
            _lineup_checked[match.id] = now
        ids = "-".join(str(m.api_football_id) for m in lineup)
        for item in api_football.call(db, key, f"/fixtures?ids={ids}", now, fetch):
            found = by_fixture.get(int((item.get("fixture") or {}).get("id") or 0))
            xi = parse_starting_xi(item)
            if found is not None and xi is not None:
                ready.append((found, xi))
    for match, xi in ready:
        # Odds só para o estudo (jogo com chutes de jogador na Bet365 e tempo para decidir); os outros, só a escalação.
        study = _has_player_props(db, match) and as_utc(match.kickoff_utc) - now > LINEUP_ODDS_UNTIL
        books, prices = 0, dict[str, Any]()
        if study:
            sleep(SPACING_SECONDS)
            books, prices = parse_odds(api_football.call(db, key, f"/odds?fixture={match.api_football_id}", now, fetch))
        store_lineup(db, match, xi, now, books, prices)
        if study:
            player_props_protocol.decide_safely(db, match, now)
    for match in close:
        if not first:
            sleep(SPACING_SECONDS)
        first = False
        books, prices = parse_odds(api_football.call(db, key, f"/odds?fixture={match.api_football_id}", now, fetch))
        row = PrematchOdds(match_id=match.id, source=CLOSE_SOURCE)
        row.captured_at, row.books, row.prices = now, books, prices
        db.merge(row)
        db.commit()
    return first, len(ready), len(close)


# --- Odds ao vivo (só estudo; casa não informada pela fonte, provável bet365) ---------------------------------------

NEXT_GOAL = re.compile(r"^Which team will score the (\d+)\w* goal\?$")
# Escadas de linhas: o mercado "limite" (total atual + 0,5) precisa da linha do momento, não só da principal.
LADDERS = {
    "Match Goals": "goals_ladder",
    "Over/Under (1st Half)": "goals_ht_ladder",
    "Match Corners": "corners_ladder",  # 3 vias: Over N = mais de N; Exactly; Under
    "Total Corners (3 way) (1st Half)": "corners_ht_ladder",
}


def _ladder(values: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """{linha: {over, under[, exactly]}} só com linhas completas e sem suspensão."""
    by_line: dict[str, dict[str, float]] = {}
    broken: set[str] = set()
    for v in values:
        line = api_football._number(v.get("handicap"))
        price = api_football._number(v.get("odd"))
        key = {"Over": "over", "Under": "under", "Exactly": "exactly"}.get(str(v.get("value")))
        if line is None or key is None:
            continue
        label = f"{line:g}"
        if v.get("suspended") or price is None or price <= 1.0:
            broken.add(label)
            continue
        by_line.setdefault(label, {})[key] = price
    return {k: v for k, v in by_line.items() if k not in broken and "over" in v and "under" in v}


RACE_CORNER = re.compile(r"^Race to the (\d+)\w* corner\?$")
NEXT_CORNER = re.compile(r"^Which team will score the (\d+)\w* corner\? \(2 Way\)$")


def _prices(values: list[dict[str, Any]], names: dict[str, str]) -> dict[str, float] | None:
    """Preços de um mercado completo e sem suspensão; None se faltar seleção, se algo estiver suspenso ou absurdo."""
    out: dict[str, float] = {}
    for v in values:
        key = names.get(str(v.get("value")))
        price = api_football._number(v.get("odd"))
        if key is None:
            continue
        if v.get("suspended") or price is None or price <= 1.0:
            return None
        out[key] = price
    return out if set(out) == set(names.values()) else None


def parse_live_odds(item: dict[str, Any], match_id: int, now: datetime) -> LiveOdds:
    fixture = item.get("fixture") or {}
    teams = item.get("teams") or {}
    status = item.get("status") or {}
    markets: dict[str, Any] = {}
    for market in item.get("odds") or []:
        name = str(market.get("name") or "")
        values = market.get("values") or []
        if name == "Fulltime Result":
            prices = _prices(values, {"Home": "home", "Draw": "draw", "Away": "away"})
            if prices:
                markets["1x2"] = prices
        elif (found := NEXT_GOAL.match(name)) is not None:
            prices = _prices(values, {"1": "home", "No goal": "none", "2": "away"})
            if prices:
                markets["next_goal"] = {"n": int(found.group(1)), **prices}
        elif (found := NEXT_CORNER.match(name)) is not None:
            prices = _prices(values, {"1": "home", "2": "away"})
            if prices:
                markets["next_corner"] = {"n": int(found.group(1)), **prices}
        elif name == "Total Cards":
            card_values = [v for v in values if v.get("handicap") is not None]
            prices = (
                _prices(card_values, {"Over": "over", "Under": "under"})
                if len({str(v.get("handicap")) for v in card_values}) == 1
                else None
            )
            if prices:
                markets["cards"] = {"line": api_football._number(card_values[0].get("handicap")), **prices}
        elif name in LADDERS:
            ladder = _ladder(values)
            if ladder:
                markets[LADDERS[name]] = ladder
        elif (found := RACE_CORNER.match(name)) is not None:
            prices = _prices(values, {"1": "home", "2": "away", "Neither": "neither"})
            if prices:
                markets.setdefault("corner_race", {})[found.group(1)] = prices
        elif name in ("Total Corners (1st Half)", "Corners Asian Handicap (1st Half)") and "corners_ht" not in markets:
            ht_values = [v for v in values if v.get("handicap") is not None]
            if len({str(v.get("handicap")) for v in ht_values}) == 1:
                prices = _prices(ht_values, {"Over": "over", "Under": "under"})
                if prices:
                    markets["corners_ht"] = {"line": api_football._number(ht_values[0].get("handicap")), **prices}
        elif name in ("Asian Corners", "Total Corners") and "corners" not in markets:
            line_values = [v for v in values if v.get("handicap") is not None]
            corner_lines = {str(v.get("handicap")) for v in line_values}
            prices = _prices(line_values, {"Over": "over", "Under": "under"}) if len(corner_lines) == 1 else None
            if prices:
                markets["corners"] = {"line": api_football._number(line_values[0].get("handicap")), **prices}
        elif name == "Over/Under Line":
            lines = sorted({str(v.get("handicap")) for v in values if v.get("handicap") is not None})
            main = [v for v in values if v.get("main")] or (values if len(lines) == 1 else [])
            prices = _prices(main, {"Over": "over", "Under": "under"}) if main else None
            if prices:
                line = api_football._number(main[0].get("handicap"))
                markets["ou"] = {"line": line, **prices}
    updated = item.get("update")
    try:
        source_update = datetime.fromisoformat(str(updated)) if updated else None
    except ValueError:
        source_update = None
    return LiveOdds(
        match_id=match_id,
        captured_at=now,
        source_update=source_update,
        minute=(fixture.get("status") or {}).get("elapsed"),
        home_goals=(teams.get("home") or {}).get("goals"),
        away_goals=(teams.get("away") or {}).get("goals"),
        blocked=bool(status.get("blocked") or status.get("stopped")),
        markets=markets,
    )


# --- Fotos ---------------------------------------------------------------------------------------------------------


def _finished_ids(db: Session, match_ids: list[int]) -> set[int]:
    """Jogos cuja última foto desta fonte já é o apito final (o calendário grátis às vezes atrasa o status)."""
    done = set()
    for match_id in match_ids:
        last = db.scalar(
            select(LiveSnapshot.status)
            .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == SOURCE)
            .order_by(LiveSnapshot.captured_at.desc())
            .limit(1)
        )
        if last in STOPPED:
            done.add(match_id)
    return done


PLAYER_EVENT_KEYS = ("sh", "sho", "g", "a", "kp", "tk", "fc", "fd", "yc", "rc", "duw", "drs", "sv", "xi", "sub")
_players_signature: dict[int, str] = {}


def _drop_unchanged_players(match_id: int, state: api_football.FixtureState) -> None:
    """Só grava o bloco de jogadores quando algum número de lance mudou (minutos, nota e passes andam sempre e
    ficariam repetidos em toda foto). O primeiro bloco depois de um reinício sempre é gravado."""
    players: Any = state.stats.get("players")
    if not isinstance(players, dict):
        return
    signature = repr(sorted((pid, tuple(p.get(k) for k in PLAYER_EVENT_KEYS)) for pid, p in players.items()))
    if _players_signature.get(match_id) == signature:
        state.stats.pop("players", None)
        state.stats.pop("formation", None)
    else:
        _players_signature[match_id] = signature


def window_matches(db: Session, now: datetime) -> list[Match]:
    rows = list(
        db.scalars(
            select(Match)
            .where(
                Match.api_football_id.is_not(None),
                Match.league.in_(list(api_football.FEED_LEAGUE_IDS)),
                Match.status.in_(("scheduled", "live")),
                Match.kickoff_utc >= now - WINDOW_AFTER,
                Match.kickoff_utc <= now + WINDOW_BEFORE,
            )
            .order_by(Match.kickoff_utc, Match.id)
        )
    )
    done = _finished_ids(db, [m.id for m in rows])
    return [m for m in rows if m.id not in done]


def missing_finals(db: Session, now: datetime) -> list[Match]:
    """Jogos que já deviam ter acabado e cuja última foto não é a final (ou que nem têm foto)."""
    rows = list(
        db.scalars(
            select(Match)
            .where(
                Match.api_football_id.is_not(None),
                Match.league.in_(list(api_football.FEED_LEAGUE_IDS)),
                Match.status.not_in(("postponed", "cancelled")),
                Match.kickoff_utc >= now - RECOVER_LOOKBACK,
                Match.kickoff_utc < now - WINDOW_AFTER,
                # jogos criados pelo histórico já vêm com as estatísticas finais: não precisam de foto
                or_(
                    Match.league.in_(STUDY_LEAGUES),
                    Match.league.not_in(API_STATS_LEAGUES),
                    Match.home_corners.is_(None),
                ),
            )
            .order_by(Match.kickoff_utc, Match.id)
        )
    )
    done = _finished_ids(db, [m.id for m in rows])
    return [m for m in rows if m.id not in done]


def recover_finals(
    db: Session,
    settings: Settings,
    now: datetime,
    fetch: Callable[..., HttpResponse] = get_json,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Busca a foto final dos jogos que o coletor perdeu. Só grava ficha de jogo encerrado; devolve quantas gravou."""
    if _state.last_recover is not None and now - _state.last_recover < RECOVER_EVERY:
        return 0
    if _state.backoff_until is not None and now < _state.backoff_until:
        return 0
    if enabled(db, now) is not True:
        return 0
    _state.last_recover = now
    matches = missing_finals(db, now)
    if not matches:
        return 0
    try:
        key = load_secret(db, settings, API_FOOTBALL)
    except MissingCredentialError:
        return 0
    by_fixture = {m.api_football_id: m for m in matches}
    stored = 0
    try:
        for start in range(0, len(matches), BATCH):
            if start:
                sleep(SPACING_SECONDS)
            ids = "-".join(str(m.api_football_id) for m in matches[start : start + BATCH])
            for item in api_football.call(db, key, f"/fixtures?ids={ids}", now, fetch):
                state = api_football.parse_fixture(item)
                match = by_fixture.get(state.fixture_id)
                if match is None or state.status not in api_football.FINISHED:
                    continue
                live.store_state(db, match, state, now, SOURCE, one_per_minute=True)
                stored += 1
            db.commit()
    except api_football.ApiFootballError as error:
        db.rollback()
        if error.code == "rate_limited":
            _rate_limited(db, now)
        else:
            logger.warning("fotos finais: erro da API-Football", extra={"code": error.code})
        return stored
    if stored:
        logger.info("fotos finais recuperadas", extra={"n": stored})
    return stored


def odds_candidates(db: Session, now: datetime) -> list[Match]:
    rows = db.scalars(
        select(Match)
        .where(
            Match.api_football_id.is_not(None),
            Match.league.in_(list(api_football.FEED_LEAGUE_IDS)),
            Match.status == "scheduled",
            Match.kickoff_utc > now,
            Match.kickoff_utc <= now + ODDS_FROM,
        )
        .order_by(Match.kickoff_utc, Match.id)
    )
    return [m for m in rows if _odds_due(db, m, now)][:ODDS_PER_TICK]


def _alert_users(db: Session) -> list[uuid.UUID]:
    return list(db.scalars(select(AlertRule.user_id).where(AlertRule.active).distinct()))


def _rate_limited(db: Session, now: datetime) -> None:
    _state.backoff = min(BACKOFF_MAX, (_state.backoff or BACKOFF_START / 2) * 2)
    _state.backoff_until = now + _state.backoff
    minutes = int(_state.backoff.total_seconds() // 60)
    _record(db, FEED_JOB, now, False, f"429 da API-Football: pausa de {minutes} min")
    if _state.backoff == BACKOFF_START:  # avisa uma vez por episódio
        for user_id in db.scalars(select(LiveTrack.user_id).distinct()):
            notifications.notify(
                db,
                user_id,
                "live",
                "API-Football: excesso de requisições",
                "A fonte recusou por limite por minuto. O coletor pausou e tenta de novo sozinho. Se repetir com "
                "cota sobrando, pode ser IP compartilhado (VPN ou provedor).",
                "/ao-vivo",
                now,
            )
        db.commit()


def poll_due(
    db: Session,
    settings: Settings,
    now: datetime,
    fetch: Callable[..., HttpResponse] = get_json,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Uma volta do coletor, se venceu o minuto. Devolve quantas fotos foram gravadas."""
    if _state.last_tick is not None and now - _state.last_tick < TICK_FAST:
        return 0
    if _state.last_tick is not None and now - _state.last_tick < TICK:
        left = api_football.quota_left(db, now)
        if left is None or left < FAST_QUOTA_FLOOR:
            return 0
    if _state.backoff_until is not None and now < _state.backoff_until:
        return 0
    if enabled(db, now) is not True:
        return 0
    _state.last_tick = now
    matches = window_matches(db, now)
    odds = odds_candidates(db, now)
    props_due = props_candidates(db, now)
    if not matches and not odds and not any(props_due):
        return 0
    try:
        key = load_secret(db, settings, API_FOOTBALL)
    except MissingCredentialError:
        return 0
    by_fixture = {m.api_football_id: m for m in matches}
    stored: list[Match] = []
    first = True
    try:
        for start in range(0, len(matches), BATCH):
            chunk = matches[start : start + BATCH]
            if not first:
                sleep(SPACING_SECONDS)
            first = False
            ids = "-".join(str(m.api_football_id) for m in chunk)
            for item in api_football.call(db, key, f"/fixtures?ids={ids}", now, fetch):
                state = api_football.parse_fixture(item)
                match = by_fixture.get(state.fixture_id)
                if match is None or state.status in ("NS", "TBD") or state.status in api_football.PAUSED:
                    continue
                if db.get(PrematchOdds, (match.id, LINEUP_SOURCE)) is None and (xi := parse_starting_xi(item)):
                    store_lineup(db, match, xi, now)
                _drop_unchanged_players(match.id, state)
                live.store_state(db, match, state, now, SOURCE, one_per_minute=True)
                for track in live.active_tracks(db, source=SOURCE):
                    if track.match_id == match.id:
                        live.track_polled(db, track, state, now)
                stored.append(match)
            db.commit()
        odds_stored = 0
        for match in odds:
            if not first:
                sleep(SPACING_SECONDS)
            first = False
            items = api_football.call(db, key, f"/odds?fixture={match.api_football_id}", now, fetch)
            odds_stored += int(store_odds(db, match, items, now) > 0)
            db.commit()
            prelive.evaluate_match(db, match, now)
        first, lineups, closes = poll_props(db, key, now, props_due, fetch, sleep, first)
        in_play = {m.api_football_id: m for m in stored if m.status == "live"}
        live_odds_stored = 0
        odds_due = _state.last_live_odds is None or now - _state.last_live_odds >= LIVE_ODDS_EVERY
        if in_play and odds_due:  # uma requisição traz as odds ao vivo de todos os jogos do mundo
            _state.last_live_odds = now
            if not first:
                sleep(SPACING_SECONDS)
            for item in api_football.call(db, key, "/odds/live", now, fetch):
                fixture_id = int((item.get("fixture") or {}).get("id") or 0)
                match = in_play.get(fixture_id)
                if match is not None:
                    db.add(parse_live_odds(item, match.id, now))
                    live_odds_stored += 1
            db.commit()
    except api_football.ApiFootballError as error:
        db.rollback()
        if error.code == "rate_limited":
            _rate_limited(db, now)
        else:
            _record(db, FEED_JOB, now, False, f"erro da API-Football: {error.code}")
        return len(stored)
    _state.backoff = _state.backoff_until = None
    for match in stored:
        for user_id in _alert_users(db):
            alerts.evaluate_safely(db, user_id, match, now, SOURCE)
    _record(
        db, FEED_JOB, now, True,
        f"{len(stored)} fotos, {odds_stored} odds pré-jogo, {live_odds_stored} odds ao vivo, "
        f"{lineups} escalações com props, {closes} fechamentos de props",
    )  # fmt: skip
    return len(stored)
