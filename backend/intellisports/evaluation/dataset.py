"""Carrega os jogos e as odds do banco num formato que separa o que se sabia antes do jogo do que só veio depois.

- `MatchInfo`: o que um modelo pode ver antes de decidir (times, horário, rodada, odds de pré-fechamento). Não tem
  placar, nem estatísticas do jogo, nem odd de fechamento.
- `MatchResult`: o que só existe depois do apito (placar e estatísticas). O motor entrega ao modelo só depois do jogo.
- `EvalMatch`: tudo junto, inclusive o fechamento. Fica só com o motor e as métricas; nunca chega ao modelo.

Momento da decisão: o football-data.co.uk coleta o pré-fechamento na sexta à tarde (jogos de sábado a segunda) e na
terça à tarde (jogos de terça a quinta). O modelo decide nesse momento, com a odd desse momento. Saber o resultado de
sábado para "apostar" no domingo com a odd de sexta seria usar o futuro.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from intellisports.evaluation.settlement import SELECTIONS
from intellisports.models import Match, OddsQuote, Team
from intellisports.services.odds_math import plausible_market

# (casa, mercado, linha) -> {seleção: odd}
OddsBook = dict[tuple[str, str, float], dict[str, float]]

# Sexta e terça às 12:00 UTC: antes de qualquer jogo desses dias nas 5 ligas.
_COLLECTION_WEEKDAYS = (1, 4)  # terça, sexta
_COLLECTION_HOUR_UTC = 12


@dataclass(frozen=True)
class MatchInfo:
    id: int
    league: str
    season: str
    kickoff_utc: datetime
    decision_utc: datetime
    home_team_id: int
    away_team_id: int
    home: str
    away: str
    round: int  # rodada aproximada: o maior número de jogos já disputados pelos dois times, contando este
    rounds_total: int  # rodadas da temporada (2 × (times − 1))
    pre_closing: OddsBook = field(default_factory=dict)


@dataclass(frozen=True)
class MatchResult:
    info: MatchInfo
    home_goals: int
    away_goals: int
    stats: dict[str, float | None] = field(default_factory=dict)


@dataclass(frozen=True)
class EvalMatch:
    info: MatchInfo
    result: MatchResult
    closing: OddsBook = field(default_factory=dict)

    @property
    def final_stretch(self) -> bool:
        """Reta final: as 3 últimas rodadas da temporada, quando a motivação dos times muda (Fase 4 mede separado)."""
        return self.info.round > self.info.rounds_total - 3


def decision_time(kickoff: datetime, has_pre_closing: bool) -> datetime:
    """Última coleta de pré-fechamento (terça ou sexta, 12:00 UTC) antes do jogo; sem pré-fechamento, o apito."""
    kickoff = kickoff.astimezone(UTC)
    if not has_pre_closing:
        return kickoff
    for back in range(8):
        day = kickoff - timedelta(days=back)
        moment = day.replace(hour=_COLLECTION_HOUR_UTC, minute=0, second=0, microsecond=0)
        if day.weekday() in _COLLECTION_WEEKDAYS and moment <= kickoff:
            return moment
    return kickoff  # inalcançável: sempre há uma terça ou sexta na última semana


_STAT_COLUMNS = (
    "home_shots",
    "away_shots",
    "home_shots_on_target",
    "away_shots_on_target",
    "home_corners",
    "away_corners",
    "home_yellow",
    "away_yellow",
    "home_red",
    "away_red",
    "home_xg",
    "away_xg",
)


def season_rounds(rows: list[tuple[int, str, str, datetime, int, int]]) -> dict[int, tuple[int, int]]:
    """Rodada aproximada de cada jogo, pela contagem de jogos de cada time na temporada."""
    by_season: dict[tuple[str, str], list[tuple[datetime, int, int, int]]] = defaultdict(list)
    for match_id, league, season, kickoff, home, away in rows:
        by_season[(league, season)].append((kickoff, match_id, home, away))
    result: dict[int, tuple[int, int]] = {}
    for games in by_season.values():
        teams = {t for _, _, h, a in games for t in (h, a)}
        total = 2 * (len(teams) - 1)
        played: dict[int, int] = defaultdict(int)
        for _, match_id, home, away in sorted(games):
            played[home] += 1
            played[away] += 1
            result[match_id] = (max(played[home], played[away]), total)
    return result


def load(
    db: Session,
    leagues: Iterable[str],
    seasons: Iterable[str],
    bookmakers: Iterable[str],
    markets: Iterable[str] = ("1x2", "ou", "ah"),
) -> list[EvalMatch]:
    """Jogos disputados das ligas e temporadas, em ordem de horário, com as odds das casas pedidas."""
    leagues, seasons, bookmakers, markets = list(leagues), list(seasons), list(bookmakers), list(markets)
    home_team, away_team = aliased(Team), aliased(Team)
    matches = db.execute(
        select(Match, home_team.name, away_team.name)
        .join(home_team, home_team.id == Match.home_team_id)
        .join(away_team, away_team.id == Match.away_team_id)
        .where(
            Match.league.in_(leagues),
            Match.season.in_(seasons),
            Match.status == "finished",
            Match.home_goals.is_not(None),
            Match.away_goals.is_not(None),
        )
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    wanted = {m.id for m, _, _ in matches}
    by_period: dict[tuple[str, str], list[datetime]] = defaultdict(list)
    for m, _, _ in matches:
        by_period[(m.league, m.season)].append(m.kickoff_utc)

    # Uma consulta por liga e temporada, pelo intervalo de datas: o TimescaleDB só abre as partes daquele período e,
    # dentro delas, só os grupos comprimidos das casas e mercados pedidos. Uma lista grande de jogos obrigaria a
    # descomprimir tudo (e estourou a memória do banco no primeiro teste).
    books: dict[int, dict[str, OddsBook]] = defaultdict(lambda: {"pre_closing": {}, "closing": {}})
    for (league, season), kickoffs in sorted(by_period.items()):
        for quote in db.execute(
            select(
                OddsQuote.match_id,
                OddsQuote.bookmaker,
                OddsQuote.market,
                OddsQuote.line,
                OddsQuote.selection,
                OddsQuote.phase,
                OddsQuote.price,
            )
            .join(Match, Match.id == OddsQuote.match_id)
            .where(
                Match.league == league,
                Match.season == season,
                OddsQuote.kickoff_utc >= min(kickoffs) - timedelta(days=2),
                OddsQuote.kickoff_utc <= max(kickoffs) + timedelta(days=2),
                OddsQuote.bookmaker.in_(bookmakers),
                OddsQuote.market.in_(markets),
            )
        ):
            match_id, bookmaker, market, line, selection, phase, price = quote
            if match_id not in wanted:
                continue
            books[match_id][phase].setdefault((bookmaker, market, float(line)), {})[selection] = float(price)

    # Defesa em profundidade: mercado com soma de probabilidades impossível é erro de dado e nunca entra no backtest
    # (o primeiro controle "lucrou" em cima desses erros antes desta regra).
    for phases in books.values():
        for phase, book in phases.items():
            phases[phase] = {
                key: prices
                for key, prices in book.items()
                if len(prices) == len(SELECTIONS[key[1]]) and plausible_market(key[0], list(prices.values()))
            }

    rounds = season_rounds(
        [(m.id, m.league, m.season, m.kickoff_utc, m.home_team_id, m.away_team_id) for m, _, _ in matches]
    )
    result: list[EvalMatch] = []
    for m, home_name, away_name in matches:
        kickoff = m.kickoff_utc if m.kickoff_utc.tzinfo else m.kickoff_utc.replace(tzinfo=UTC)
        pre = books[m.id]["pre_closing"] if m.id in books else {}
        round_no, total = rounds[m.id]
        info = MatchInfo(
            id=m.id,
            league=m.league,
            season=m.season,
            kickoff_utc=kickoff,
            decision_utc=decision_time(kickoff, bool(pre)),
            home_team_id=m.home_team_id,
            away_team_id=m.away_team_id,
            home=home_name,
            away=away_name,
            round=round_no,
            rounds_total=total,
            pre_closing=pre,
        )
        stats = {name: getattr(m, name) for name in _STAT_COLUMNS}
        outcome = MatchResult(info, int(m.home_goals or 0), int(m.away_goals or 0), stats)  # nulos filtrados acima
        closing = books[m.id]["closing"] if m.id in books else {}
        result.append(EvalMatch(info, outcome, closing))
    return result
