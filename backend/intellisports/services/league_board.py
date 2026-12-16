"""Tela Futebol › Competições (redesenho de 02/12/2026, opção B): a liga inteira lado a lado.

Passos: competição (ou "Todas", o comparador de ligas) → o que ver (Tabela, Rodadas, Times em números, Árbitros) →
recorte. Tudo do banco, sem requisição nova; a classificação continua da API-Football (cache de 3 h), agora com casa e
fora, que já vinham na mesma resposta.

É descrição da liga, não sinal: nenhuma odd, nenhuma linha de mercado, nenhum "time para apostar".
"""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from intellisports.forecasting.counts import RefereeNames
from intellisports.models import Match, Team, as_utc
from intellisports.services.explore import COMPETITIONS, ORDER, db_season
from intellisports.services.games import BRASILIA, COUNTRY_PT
from intellisports.services.leagues import CUPS, STUDY_LEAGUES

HISTORY_SEASONS = 3  # referência histórica: as 3 temporadas anteriores da mesma liga
MIN_SAMPLE = 5
REFEREE_MIN_GAMES = 3


def _cards(m: Match, side: str) -> int | None:
    y, r = getattr(m, f"{side}_yellow"), getattr(m, f"{side}_red")
    return None if y is None else int(y) + 2 * int(r or 0)


# estatística → (rótulo, leitor do valor de um lado no jogo)
STATS: dict[str, tuple[str, Callable[[Match, str], float | None]]] = {
    "goals": ("Gols", lambda m, s: getattr(m, f"{s}_goals")),
    "xg": ("xG", lambda m, s: getattr(m, f"{s}_xg")),
    "shots": ("Chutes", lambda m, s: getattr(m, f"{s}_shots")),
    "shots_on": ("Chutes no gol", lambda m, s: getattr(m, f"{s}_shots_on_target")),
    "corners": ("Escanteios", lambda m, s: getattr(m, f"{s}_corners")),
    "fouls": ("Faltas", lambda m, s: getattr(m, f"{s}_fouls")),
    "cards": ("Cartões (amarelo 1, vermelho 2)", _cards),
}
PERIODS = {"season": None, "last10": 10, "last5": 5}


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _share(flags: list[bool]) -> float | None:
    return round(sum(flags) / len(flags), 3) if flags else None


def _finished(db: Session, code: str, seasons: list[str]) -> list[Match]:
    return list(
        db.scalars(
            select(Match)
            .where(
                Match.league == code,
                # "2026/27#2" = mesmo confronto repetido na temporada (Escócia, playoffs, copas)
                or_(Match.season.in_(seasons), *(Match.season.like(f"{s}#%") for s in seasons)),
                Match.status == "finished",
                Match.home_goals.is_not(None),
                Match.away_goals.is_not(None),
            )
            .order_by(Match.kickoff_utc, Match.id)
        )
    )


def _previous_seasons(code: str, n: int = HISTORY_SEASONS) -> list[str]:
    league = COMPETITIONS[code]
    current = db_season(league)
    if league.calendar == "europe":
        start = int(current[:4])
        return [f"{y}/{str(y + 1)[2:]}" for y in range(start - n, start)]
    return [str(int(current) - k) for k in range(1, n + 1)]


def numbers(games: list[Match]) -> dict[str, Any]:
    """Perfil de um conjunto de jogos: gols, resultados e as médias por jogo (os dois times somados)."""
    n = len(games)
    out: dict[str, Any] = {"games": n}
    if not n:
        return out
    goals = [int(m.home_goals or 0) + int(m.away_goals or 0) for m in games]
    out.update(
        goals=_avg([float(g) for g in goals]),
        over_2_5=_share([g > 2.5 for g in goals]),
        btts=_share([(m.home_goals or 0) > 0 and (m.away_goals or 0) > 0 for m in games]),
        home_win=_share([(m.home_goals or 0) > (m.away_goals or 0) for m in games]),
        draw=_share([m.home_goals == m.away_goals for m in games]),
        away_win=_share([(m.home_goals or 0) < (m.away_goals or 0) for m in games]),
    )
    for key, (_, read) in STATS.items():
        if key == "goals":
            continue
        totals = [
            float(h) + float(a)
            for m in games
            if (h := read(m, "home")) is not None and (a := read(m, "away")) is not None
        ]
        out[key] = _avg(totals) if len(totals) >= min(MIN_SAMPLE, n) else None
        out[f"{key}_n"] = len(totals)
    return out


# --- Lista e comparador -----------------------------------------------------------------------------------------------


def _status(code: str, played: int, upcoming: datetime | None, now: datetime) -> tuple[bool, str | None]:
    """(ativa, motivo quando não está): sem jogos no banco nem marcados nos próximos 30 dias, fica em "+ mais"."""
    if played >= 3 or (upcoming is not None and upcoming - now < timedelta(days=30)):
        return True, None
    if code in CUPS:
        return False, "mata-mata ou fase sem jogos marcados; acompanhamos só os jogos ao vivo"
    return False, "fora de temporada ou poucos jogos no nosso banco"


def overview(db: Session, now: datetime) -> list[dict[str, Any]]:
    out = []
    from intellisports.services import api_football

    for code in ORDER:
        league = COMPETITIONS[code]
        season = db_season(league)
        games = int(
            db.scalar(
                select(func.count())
                .select_from(Match)
                .where(Match.league == code, Match.season.like(f"{season}%"), Match.status == "finished")
            )
            or 0
        )
        live = db.scalars(select(Match.id).where(Match.league == code, Match.status == "live")).all()
        upcoming = db.scalar(
            select(Match.kickoff_utc)
            .where(Match.league == code, Match.status == "scheduled", Match.kickoff_utc > now)
            .order_by(Match.kickoff_utc)
            .limit(1)
        )
        active, reason = _status(code, games, as_utc(upcoming) if upcoming else None, now)
        out.append({
            "code": code, "name": league.name, "country": COUNTRY_PT.get(league.country, league.country),
            "season": season, "cup": code in CUPS, "games": games, "live": len(live),
            "api_id": api_football.FEED_LEAGUE_IDS[code],
            "next_kickoff": as_utc(upcoming).isoformat() if upcoming else None, "active": active, "reason": reason,
        })  # fmt: skip
    return out


def compare(db: Session, now: datetime) -> dict[str, Any]:
    """Uma linha por liga: a temporada atual e a média das 3 anteriores (referência), mais a média das ligas."""
    rows = []
    for item in overview(db, now):
        code = item["code"]
        if item["cup"]:
            continue
        current = numbers(_finished(db, code, [db_season(COMPETITIONS[code])]))
        if current["games"] < MIN_SAMPLE:
            continue
        history = numbers(_finished(db, code, _previous_seasons(code)))
        rows.append({"code": code, "name": item["name"], "country": item["country"], "season": item["season"],
                     "now": current, "history": history})  # fmt: skip
    keys = ("goals", "over_2_5", "btts", "home_win", "draw", "away_win", "xg", "shots", "shots_on", "corners",
            "fouls", "cards")  # fmt: skip
    average = {k: _avg([r["now"][k] for r in rows if r["now"].get(k) is not None]) for k in keys}
    return {"leagues": rows, "average": average}


# --- Rodadas ----------------------------------------------------------------------------------------------------------


def rounds(db: Session, code: str, now: datetime, key: str | None = None) -> dict[str, Any]:
    """Jogos da temporada por rodada (ou por dia, quando a fonte não traz a rodada: copas e Championship)."""
    league = COMPETITIONS[code]
    matches = list(
        db.scalars(
            select(Match)
            .where(Match.league == code, Match.season.like(f"{db_season(league)}%"))
            .order_by(Match.kickoff_utc, Match.id)
        )
    )
    by_matchday = all(m.matchday is not None for m in matches) and bool(matches)
    groups: dict[str, list[Match]] = defaultdict(list)
    if by_matchday:
        for m in matches:
            groups[str(m.matchday)].append(m)
    else:
        # Sem rodada na fonte: sexta a segunda é uma rodada; terça a quinta, outra (o calendário do futebol).
        for m in matches:
            day = as_utc(m.kickoff_utc).astimezone(BRASILIA).date()
            wd = day.weekday()  # segunda = 0
            first = day - timedelta(days=wd - 4 if wd >= 4 else 3 if wd == 0 else wd - 1)
            groups[first.isoformat()].append(m)
    keys = sorted(groups, key=lambda k: int(k) if by_matchday else k)
    last_day = {k: as_utc(v[-1].kickoff_utc).astimezone(BRASILIA).date().isoformat() for k, v in groups.items()}
    if key not in groups:
        # Padrão: a primeira rodada com jogo por terminar; sem nenhuma, a última.
        key = next((k for k in keys if any(m.status != "finished" for m in groups[k])), keys[-1] if keys else None)
    chosen = groups.get(key or "", [])
    teams = _team_names(db, chosen)
    return {
        "by": "matchday" if by_matchday else "day",
        "rounds": [
            {
                "key": k,
                "games": len(groups[k]),
                "done": sum(m.status == "finished" for m in groups[k]),
                "until": last_day[k],
            }
            for k in keys
        ],  # fmt: skip
        "key": key,
        "matches": [_game(m, teams) for m in chosen],
    }


def _team_names(db: Session, matches: list[Match]) -> dict[int, Team]:
    ids = {m.home_team_id for m in matches} | {m.away_team_id for m in matches}
    return {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(ids)))} if ids else {}


def _game(m: Match, teams: dict[int, Team]) -> dict[str, Any]:
    home, away = teams.get(m.home_team_id), teams.get(m.away_team_id)
    return {
        "match_id": m.id, "kickoff": as_utc(m.kickoff_utc).isoformat(), "status": m.status,
        "home": home.name if home else "", "away": away.name if away else "", "home_id": m.home_team_id,
        "away_id": m.away_team_id, "home_api_id": home.api_football_id if home else None,
        "away_api_id": away.api_football_id if away else None, "home_goals": m.home_goals,
        "away_goals": m.away_goals, "referee": m.referee,
    }  # fmt: skip


# --- Times em números -------------------------------------------------------------------------------------------------


def team_numbers(db: Session, code: str, stat: str, period: str = "season", venue: str = "all") -> dict[str, Any]:
    """Por time, a favor e contra por jogo na estatística (temporada atual), com o recorte de período e de mando."""
    label, read = STATS[stat]
    games = _finished(db, code, [db_season(COMPETITIONS[code])])
    per_team: dict[int, list[tuple[Match, str]]] = defaultdict(list)
    for m in games:
        per_team[m.home_team_id].append((m, "home"))
        per_team[m.away_team_id].append((m, "away"))
    teams = _team_names(db, games)
    n_games = PERIODS.get(period)
    rows: list[dict[str, Any]] = []
    for team_id, items in per_team.items():
        if venue in ("home", "away"):
            items = [(m, s) for m, s in items if s == venue]
        if n_games:
            items = items[-n_games:]
        pairs = [
            (float(f), float(a))
            for m, s in items
            if (f := read(m, s)) is not None and (a := read(m, "away" if s == "home" else "home")) is not None
        ]
        if not pairs:
            continue
        team = teams.get(team_id)
        rows.append({
            "team_id": team_id, "name": team.name if team else "", "api_id": team.api_football_id if team else None,
            "games": len(pairs), "for": _avg([f for f, _ in pairs]), "against": _avg([a for _, a in pairs]),
            "total": _avg([f + a for f, a in pairs]), "form": [f for f, _ in pairs[-10:]],
        })  # fmt: skip
    rows.sort(key=lambda r: (-(r["for"] or 0), r["name"]))
    league_avg = _avg([r["for"] for r in rows if r["for"] is not None])
    return {"stat": stat, "label": label, "period": period, "venue": venue, "teams": rows, "league_avg": league_avg}


# --- Árbitros ---------------------------------------------------------------------------------------------------------


def referees(db: Session, code: str, now: datetime) -> dict[str, Any]:
    """Árbitros da liga: esta temporada e o histórico (3 temporadas anteriores), cartões por jogo contra a média, e os
    próximos jogos com árbitro anunciado. Nomes unificados como no modelo de cartões."""
    league = COMPETITIONS[code]
    season = db_season(league)
    games = [m for m in _finished(db, code, [season, *_previous_seasons(code)]) if m.referee]
    names = RefereeNames()
    for m in games:
        names.add(code, names.key(code, m.referee or ""))
    groups: dict[tuple[str, ...], list[Match]] = defaultdict(list)
    shown: dict[tuple[str, ...], str] = {}
    for m in games:
        k = names.key(code, m.referee or "")
        groups[k].append(m)
        if len(m.referee or "") >= len(shown.get(k, "")):
            shown[k] = m.referee or ""

    def cards(ms: list[Match]) -> float | None:
        totals = [
            float(h + a) for m in ms if (h := _cards(m, "home")) is not None and (a := _cards(m, "away")) is not None
        ]
        return _avg(totals)

    def fouls(ms: list[Match]) -> float | None:
        return _avg(
            [float(m.home_fouls + m.away_fouls) for m in ms if m.home_fouls is not None and m.away_fouls is not None]
        )

    league_cards = cards(games)
    rows: list[dict[str, Any]] = []
    for k, ms in groups.items():
        if len(ms) < REFEREE_MIN_GAMES:
            continue
        this = [m for m in ms if m.season.split("#")[0] == season]
        avg = cards(ms)
        rows.append({
            "name": shown[k], "games": len(ms), "cards": avg, "fouls": fouls(ms),
            "diff": round(avg - league_cards, 2) if avg is not None and league_cards is not None else None,
            "season_games": len(this), "season_cards": cards(this),
            "last": as_utc(ms[-1].kickoff_utc).isoformat(),
        })  # fmt: skip
    rows.sort(key=lambda r: (-r["season_games"], -r["games"]))
    upcoming = list(
        db.scalars(
            select(Match)
            .where(Match.league == code, Match.status == "scheduled", Match.kickoff_utc > now,
                   Match.referee.is_not(None))
            .order_by(Match.kickoff_utc)
            .limit(20)
        )
    )  # fmt: skip
    teams = _team_names(db, upcoming)
    by_name = {r["name"]: r for r in rows}
    assigned = []
    for m in upcoming:
        k = names.key(code, m.referee or "")
        if k not in groups and len(k) >= 2:
            same = [g for g in groups if len(g) >= 2 and g[-1] == k[-1] and g[0][0] == k[0][0]]
            k = same[0] if len(same) == 1 else k
        ref = by_name.get(shown.get(k, ""))
        assigned.append({**_game(m, teams), "referee_cards": ref["cards"] if ref else None,
                         "referee_games": ref["games"] if ref else 0})  # fmt: skip
    return {"referees": rows, "league_cards": league_cards, "games": len(games), "upcoming": assigned,
            "seasons": [season, *_previous_seasons(code)]}  # fmt: skip


# --- O que cada time ainda disputa (aba Tabela) -----------------------------------------------------------------------


# Faixas de cada liga (aproximação pré-registrada em `forecasting/table_context.py`; regulamentos mudam).
# (última posição da faixa, nome); a última faixa vai até o fim da tabela.
def _zones(code: str, n: int) -> list[tuple[int, str]]:
    if code == "BRASILEIRAO":
        return [(1, "título"), (4, "Libertadores (G4)"), (6, "Libertadores (pré)"), (12, "Sul-Americana"),
                (n - 4, "meio da tabela"), (n, "rebaixamento")]  # fmt: skip
    if code == "CHAMPIONSHIP":
        return [(2, "acesso direto"), (6, "playoff de acesso"), (n - 3, "meio da tabela"), (n, "rebaixamento")]
    relegation = "rebaixamento (ou playoff)" if code == "BUNDESLIGA" else "rebaixamento"
    return [(1, "título"), (4, "Champions"), (6, "Liga Europa"), (n - 3, "meio da tabela"), (n, relegation)]


def stakes(code: str, table: dict[int, tuple[int, int]]) -> dict[int, dict[str, Any]]:
    """Por time (código da API): melhor e pior colocação ainda possíveis e as faixas que ainda alcança. Matemático,
    sem desempate por saldo (conservador): "garantido" só quando é certo."""
    from intellisports.forecasting.table_context import possible_positions

    n = len(table)
    # Faixas conhecidas só nas ligas acompanhadas antes de 15/12/2026; as novas têm playoffs e grupos próprios.
    if n < 4 or code in CUPS or code not in STUDY_LEAGUES:
        return {}
    games = 2 * (n - 1)
    zones = _zones(code, n)
    out = {}
    for team in table:
        best, worst = possible_positions(table, team, games)
        start, reach = 1, []
        for end, name in zones:
            if best <= end and worst >= start:
                reach.append(name)
            start = end + 1
        others = [z for z in reach if z != "meio da tabela"]
        if len(reach) == 1:
            only = reach[0]
            text = ("sem objetivo" if only == "meio da tabela"
                    else "rebaixado" if only.startswith("rebaixamento") else f"garantido: {only}")  # fmt: skip
            kind = "settled"
        else:
            down = [z for z in others if z.startswith("rebaixamento")]
            up = [z for z in others if not z.startswith("rebaixamento")]
            if len(others) >= 3:  # começo ou meio de temporada: quase tudo ainda é possível
                text = f"em aberto: de {others[0]} a {others[-1]}"
                kind = "open"
            elif down:
                text = "luta contra o rebaixamento" + (f" · ainda pode: {' ou '.join(up)}" if up else "")
                kind = "relegation"
            else:
                text = "briga por: " + " ou ".join(up) + (" (ou fica no meio)" if "meio da tabela" in reach else "")
                kind = "fight"
        out[team] = {"best": best, "worst": worst, "zones": reach, "text": text, "kind": kind}
    return out


def _db_table(db: Session, code: str) -> dict[int, tuple[int, int]]:
    """Tabela pelos resultados do banco (pontos e jogos por time do banco), quando não há classificação em cache."""
    table: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for m in _finished(db, code, [db_season(COMPETITIONS[code])]):
        h, a = int(m.home_goals or 0), int(m.away_goals or 0)
        for team, mine, theirs in ((m.home_team_id, h, a), (m.away_team_id, a, h)):
            table[team][0] += 3 if mine > theirs else 1 if mine == theirs else 0
            table[team][1] += 1
    return {t: (p, j) for t, (p, j) in table.items()}


def match_stakes(db: Session, match: Match, cache: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """O que cada time do jogo ainda disputa. Da classificação já guardada (cache da API-Football, sem requisição) ou,
    sem ela, da tabela montada pelos resultados do banco. Calculado pelos dados, nunca pelo Claude."""
    from intellisports.models import ApiCache
    from intellisports.services import api_football
    from intellisports.services.explore import api_season, parse_standings

    code = match.league
    if code not in COMPETITIONS or code in CUPS:
        return None
    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    if home is None or away is None:
        return None
    league = COMPETITIONS[code]
    # `cache` (opcional): a tabela de cada liga calculada uma vez quando muitos jogos são vistos juntos.
    context = (cache or {}).get(code)
    if context is None:
        key = f"standings:/standings?league={api_football.FEED_LEAGUE_IDS[code]}&season={api_season(league)}"
        cached = db.get(ApiCache, key)
        rows = parse_standings(list(cached.payload)) if cached is not None else []
        if rows and len({r.group for r in rows}) == 1:
            table = {r.api_team_id: (r.points, r.played) for r in rows}
            ranks = {r.api_team_id: r.rank for r in rows}
            by_api = True
            source, updated = "classificação da API-Football", as_utc(cached.fetched_at).isoformat() if cached else None
        else:
            table = _db_table(db, code)
            order = sorted(table, key=lambda t: -table[t][0])
            ranks = {t: i + 1 for i, t in enumerate(order)}
            by_api = False
            source, updated = "resultados do nosso banco", None
        context = (table, ranks, by_api, source, updated, stakes(code, table))
        if cache is not None:
            cache[code] = context
    table, ranks, by_api, source, updated, found = context
    ids = {"home": home.api_football_id, "away": away.api_football_id} if by_api else {"home": home.id, "away": away.id}
    out: dict[str, Any] = {"source": source, "updated_at": updated, "league": league.name}
    for side, team in (("home", home), ("away", away)):
        tid = ids[side]
        if tid is None or tid not in found:
            return None
        points, played = table[tid]
        out[side] = {"team": team.name, "position": ranks.get(tid), "points": points, "played": played,
                     "games_left": 2 * (len(table) - 1) - played, **found[tid]}  # fmt: skip
    return out


def stakes_line(view: dict[str, Any] | None) -> str:
    """Uma linha em português para o contexto do agente de notícias."""
    if not view:
        return ""
    parts = [
        f"{view[s]['team']}: {view[s]['position']}º com {view[s]['points']} pontos, faltam {view[s]['games_left']} "
        f"jogos; {view[s]['text']}"
        for s in ("home", "away")
    ]
    return "Situação na tabela (calculada pelos dados): " + " | ".join(parts)
