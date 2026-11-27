"""Junção de times duplicados e detecção de duplicados pela prova dos jogos.

Os duplicados nascem porque cada fonte escreve o nome de um jeito ("Atletico Goianiense" na API-Football, "Atletico
GO" nos CSVs). A prova mais segura não é o nome: é o jogo. Para um código de time da API-Football, os jogos que a API
lista (data e placar) batem com os jogos de qual time do banco? Se esse time não é o que hoje carrega o código, os
dois são o mesmo clube.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from intellisports.models import Match, NewsNote, Team, TeamAlias, TeamGame, as_utc

SOURCE = "api_football"
WINDOW = timedelta(hours=30)
MIN_VOTES = 10  # jogos com mesma data e placar
MIN_LEAD = 3  # o vencedor precisa de 3× os votos do segundo (no mesmo dia, outros jogos têm o mesmo placar)


class MergeConflictError(Exception):
    """Juntar criaria dois jogos iguais (mesma competição, temporada e times): fica para conferência manual."""


@dataclass(frozen=True)
class ApiGame:
    kickoff_utc: datetime
    team_id: int  # código do time na API-Football
    is_home: bool
    score: tuple[int, int]


@dataclass(frozen=True)
class Duplicate:
    api_id: int
    name: str
    keep: int  # time com o histórico (os jogos batem com ele)
    drop: int | None  # time que hoje carrega o código; None = só falta gravar o código
    votes: int
    second: int


def vote(games: list[ApiGame], matches: list[Match]) -> dict[int, Counter[int]]:
    """{código da API: votos por time do banco}, só com jogos de mesma data (±30 h) e mesmo placar."""
    by_score: dict[tuple[int, int], list[Match]] = defaultdict(list)
    for m in matches:
        if m.home_goals is not None and m.away_goals is not None:
            by_score[(m.home_goals, m.away_goals)].append(m)
    votes: dict[int, Counter[int]] = defaultdict(Counter)
    for g in games:
        near = [m for m in by_score.get(g.score, []) if abs(as_utc(m.kickoff_utc) - g.kickoff_utc) <= WINDOW]
        for m in near:
            votes[g.team_id][m.home_team_id if g.is_home else m.away_team_id] += 1
    return votes


def find(db: Session, games: list[ApiGame], names: dict[int, str], countries: list[str]) -> list[Duplicate]:
    teams = {t.id: t for t in db.scalars(select(Team).where(Team.country.in_(countries)))}
    matches = [
        m
        for m in db.scalars(select(Match).where(Match.home_team_id.in_(list(teams)), Match.status == "finished"))
        if m.away_team_id in teams
    ]
    holders = {t.api_football_id: t.id for t in db.scalars(select(Team).where(Team.api_football_id.is_not(None)))}
    out = []
    for api_id, counter in vote(games, matches).items():
        ranked = counter.most_common(2)
        keep, best = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0
        if best < MIN_VOTES or best < MIN_LEAD * second:
            continue
        holder = holders.get(api_id)
        if holder == keep:
            continue
        if holder is None and teams[keep].api_football_id is not None:
            continue  # o time já tem outro código: não mexe sem prova melhor
        out.append(Duplicate(api_id, names.get(api_id, ""), keep, holder, best, second))
    return out


def merge(db: Session, drop: Team, keep: Team) -> None:
    """Passa jogos, notas, jogos recentes e apelidos de `drop` para `keep`; o nome de `drop` vira apelido."""
    existing = {
        (m.league, m.season, m.home_team_id, m.away_team_id)
        for m in db.scalars(select(Match).where((Match.home_team_id == keep.id) | (Match.away_team_id == keep.id)))
    }
    for m in db.scalars(select(Match).where((Match.home_team_id == drop.id) | (Match.away_team_id == drop.id))):
        home = keep.id if m.home_team_id == drop.id else m.home_team_id
        away = keep.id if m.away_team_id == drop.id else m.away_team_id
        if (m.league, m.season, home, away) in existing:
            raise MergeConflictError(f"jogo repetido: {m.league} {m.season} (id {m.id})")
    db.execute(update(Match).where(Match.home_team_id == drop.id).values(home_team_id=keep.id))
    db.execute(update(Match).where(Match.away_team_id == drop.id).values(away_team_id=keep.id))
    db.execute(update(NewsNote).where(NewsNote.team_id == drop.id).values(team_id=keep.id))
    known = set(db.scalars(select(TeamGame.fixture_id).where(TeamGame.team_id == keep.id)))
    if known:
        db.execute(delete(TeamGame).where(TeamGame.team_id == drop.id, TeamGame.fixture_id.in_(known)))
    db.execute(update(TeamGame).where(TeamGame.team_id == drop.id).values(team_id=keep.id))
    for alias in db.scalars(select(TeamAlias).where(TeamAlias.team_id == drop.id)):
        same = db.scalar(
            select(TeamAlias).where(
                TeamAlias.source == alias.source,
                TeamAlias.country == alias.country,
                TeamAlias.alias == alias.alias,
                TeamAlias.team_id == keep.id,
            )
        )
        if same is not None:
            db.delete(alias)
        else:
            alias.team_id = keep.id
    db.flush()
    has_alias = db.scalar(
        select(TeamAlias).where(TeamAlias.source == SOURCE, TeamAlias.alias == drop.name, TeamAlias.team_id == keep.id)
    )
    if has_alias is None:
        db.add(TeamAlias(source=SOURCE, country=drop.country, alias=drop.name, team_id=keep.id))
    code, fetched = drop.api_football_id, drop.history_fetched_at
    drop.api_football_id = None
    db.flush()
    if keep.api_football_id is None:
        keep.api_football_id = code
    if keep.history_fetched_at is None:
        keep.history_fetched_at = fetched
    db.delete(drop)
    db.flush()
