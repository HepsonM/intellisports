"""Pareamento dos times entre fontes de dados ("Arsenal FC", "Arsenal", "Arsenal London"...).

O nome canônico é o do football-data.co.uk. Para cada outra fonte, o pareamento usa os próprios jogos como
evidência: um jogo da fonte e um jogo já gravado no mesmo horário (e com o mesmo placar, quando a fonte traz placar)
são votos de que os mandantes são o mesmo time, e os visitantes também. Ao longo de uma temporada, o par verdadeiro
acumula muito mais votos que as coincidências de horário. Times sem jogos em comum (início de temporada) caem na
comparação de nomes, que só aceita semelhança alta e sem empate. Os pares aceitos ficam gravados em TeamAlias.
"""

import difflib
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import Match, Team, TeamAlias
from intellisports.services.leagues import League

MIN_VOTES = 2
NAME_SIMILARITY = 0.8
NAME_MARGIN = 0.1
# Siglas e anos de fundação que só um dos lados usa ("Bologna FC 1909" × "Bologna").
_NOISE_TOKENS = frozenset(
    {"fc", "cf", "ac", "sc", "afc", "ssc", "as", "us", "cd", "rcd", "sd", "ud", "ca", "se", "ec", "cr", "fbpa"}
    | {"club", "calcio", "de", "do", "da", "bc", "vfb", "vfl", "tsg", "sv", "rb"}
    | {"1846", "1899", "1900", "1901", "1904", "1907", "1909", "1910", "1913", "1919"}
)


@dataclass(frozen=True)
class SourceGame:
    """Um jogo como a outra fonte o descreve. `home`/`away` são as chaves dos times naquela fonte."""

    kickoff_utc: datetime
    home: Hashable
    away: Hashable
    score: tuple[int, int] | None = None


@dataclass(frozen=True)
class KnownMatch:
    """Jogo já gravado no banco, usado como evidência."""

    kickoff_utc: datetime
    home_team_id: int
    away_team_id: int
    score: tuple[int, int] | None = None


def as_utc(value: datetime) -> datetime:
    """O Postgres devolve datas com fuso; o SQLite dos testes, sem. As duas estão em UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def normalize_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    tokens = [t for t in re.split(r"[^a-z0-9]+", text) if t and t not in _NOISE_TOKENS]
    return " ".join(tokens)


def _candidates(
    games: Iterable[SourceGame], known: list[KnownMatch], window: timedelta, use_score: bool
) -> list[tuple[Hashable, Hashable, list[KnownMatch]]]:
    """Para cada jogo da fonte, os jogos do banco compatíveis (mesmo horário e, se for o caso, mesmo placar)."""
    by_day: dict[date, list[KnownMatch]] = defaultdict(list)
    for match in known:
        if not use_score or match.score is not None:
            by_day[match.kickoff_utc.date()].append(match)
    days = range(-(window.days + 1), window.days + 2)
    result = []
    for game in games:
        if use_score and game.score is None:
            continue
        day = game.kickoff_utc.date()
        compatible = [
            match
            for offset in days
            for match in by_day.get(day + timedelta(days=offset), [])
            if abs(match.kickoff_utc - game.kickoff_utc) <= window and (not use_score or match.score == game.score)
        ]
        if compatible:
            result.append((game.home, game.away, compatible))
    return result


def vote_by_games(
    games: Iterable[SourceGame],
    known: list[KnownMatch],
    window: timedelta,
    use_score: bool,
    initial: dict[Hashable, int] | None = None,
) -> dict[Hashable, int]:
    """Devolve {chave do time na fonte: id do time no banco} para os pares com evidência clara.

    Eliminação progressiva: a cada rodada, os times do banco já pareados deixam de ser candidatos para os outros.
    Com 5 jogos simultâneos num sábado, quando 4 mandantes já estão pareados, o voto do quinto jogo vai inteiro
    para o único mandante que sobrou. `initial` traz pares já conhecidos (apelidos gravados).
    """
    candidates = _candidates(games, known, window, use_score)
    mapping: dict[Hashable, int] = dict(initial or {})
    while True:
        taken = set(mapping.values())
        votes: dict[Hashable, Counter[int]] = defaultdict(Counter)
        for home, away, compatible in candidates:
            for match in compatible:
                if home not in mapping and match.home_team_id not in taken:
                    votes[home][match.home_team_id] += 1
                if away not in mapping and match.away_team_id not in taken:
                    votes[away][match.away_team_id] += 1
        found: dict[Hashable, int] = {}
        for key, counter in votes.items():
            ranked = counter.most_common(2)
            best_id, best = ranked[0]
            second = ranked[1][1] if len(ranked) > 1 else 0
            if best >= MIN_VOTES and best >= 2 * second:
                found[key] = best_id
        # Dois times da fonte apontando para o mesmo time do banco: nenhum dos dois é aceito nesta rodada.
        repeated = {team_id for team_id, n in Counter(found.values()).items() if n > 1}
        found = {key: team_id for key, team_id in found.items() if team_id not in repeated}
        if not found:
            break
        mapping.update(found)
    return {key: team_id for key, team_id in mapping.items() if initial is None or key not in initial}


def match_by_name(name: str, candidates: dict[int, str]) -> int | None:
    """Só aceita um nome muito parecido e claramente melhor que o segundo colocado."""
    target = normalize_name(name)
    scored = sorted(
        (
            (difflib.SequenceMatcher(None, target, normalize_name(candidate)).ratio(), team_id)
            for team_id, candidate in candidates.items()
        ),
        reverse=True,
    )
    if not scored:
        return None
    best, team_id = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    return team_id if best >= NAME_SIMILARITY and best - second >= NAME_MARGIN else None


def known_matches(db: Session, league: League, seasons: Iterable[str], exclude_source: str) -> list[KnownMatch]:
    return [
        KnownMatch(
            as_utc(m.kickoff_utc),
            m.home_team_id,
            m.away_team_id,
            (m.home_goals, m.away_goals) if m.home_goals is not None and m.away_goals is not None else None,
        )
        for m in db.scalars(
            select(Match).where(
                Match.league == league.id,
                Match.season.in_(list(seasons)),
                Match.source != exclude_source,
                Match.kickoff_has_time.is_(True),
            )
        )
    ]


def resolve_teams(
    db: Session,
    source: str,
    league: League,
    team_names: dict[Hashable, str],
    games: list[SourceGame],
    known: list[KnownMatch],
    window: timedelta,
    use_score: bool,
) -> tuple[dict[Hashable, int], list[str]]:
    """Devolve {chave na fonte: time do banco} e os nomes sem par. Grava os apelidos novos (sem commit)."""
    aliases = {
        a.alias: a.team_id
        for a in db.scalars(select(TeamAlias).where(TeamAlias.source == source, TeamAlias.country == league.country))
    }
    mapping = {key: aliases[name] for key, name in team_names.items() if name in aliases}
    taken = set(mapping.values())
    for key, team_id in vote_by_games(games, known, window, use_score, initial=dict(mapping)).items():
        if key in team_names and key not in mapping and team_id not in taken:
            mapping[key] = team_id
            taken.add(team_id)

    country_teams = {t.id: t.name for t in db.scalars(select(Team).where(Team.country == league.country))}
    for key, name in sorted(team_names.items(), key=lambda item: item[1]):
        if key in mapping:
            continue
        by_name = match_by_name(name, {tid: n for tid, n in country_teams.items() if tid not in taken})
        if by_name is not None:
            mapping[key] = by_name
            taken.add(by_name)

    for key, team_id in mapping.items():
        if team_names[key] not in aliases:
            db.add(TeamAlias(source=source, country=league.country, alias=team_names[key], team_id=team_id))
            aliases[team_names[key]] = team_id
    unmatched = sorted(name for key, name in team_names.items() if key not in mapping)
    return mapping, unmatched
