"""Gravação dos jogos e odds históricos no banco. Importar o mesmo arquivo de novo não duplica nada."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from intellisports.models import DataImport, Match, OddsQuote, Team, as_utc
from intellisports.services.football_data_co_uk import SOURCE, ParseResult
from intellisports.services.leagues import League

_INSERT_BATCH = 5000
# Importação incremental (coleta automática, Fase 9): jogos com odds já gravadas e apito há mais de 14 dias ficam como
# estão. Regravá-los descomprimia as partes antigas da tabela (o TimescaleDB recusou 291 mil linhas na Premier League)
# e o football-data.co.uk não costuma corrigir odds de jogos antigos. A regravação completa continua com `full=True`.
RECENT_DAYS = 14


@dataclass(frozen=True)
class ImportSummary:
    league: str
    season: str
    matches: int
    new_matches: int
    quotes: int
    skipped_rows: int


def _team_ids(db: Session, country: str, names: set[str]) -> dict[str, int]:
    existing = {t.name: t.id for t in db.scalars(select(Team).where(Team.country == country, Team.name.in_(names)))}
    for name in sorted(names - existing.keys()):
        team = Team(country=country, name=name)
        db.add(team)
        db.flush()
        existing[name] = team.id
    return existing


def store(
    db: Session,
    league: League,
    season: str,
    parsed: ParseResult,
    raw: bytes,
    full: bool = True,
    now: datetime | None = None,
) -> ImportSummary:
    teams = _team_ids(db, league.country, {m.home for m in parsed.matches} | {m.away for m in parsed.matches})
    existing = {
        (m.home_team_id, m.away_team_id): m
        for m in db.scalars(select(Match).where(Match.league == league.id, Match.season == season))
    }
    # Horários antes da atualização: as odds antigas estão gravadas com eles (a tabela é particionada pelo horário).
    previous_kickoffs = [m.kickoff_utc for m in existing.values()]
    previous_by_id = {m.id: m.kickoff_utc for m in existing.values()}
    previous_ids = {m.id for m in existing.values()}
    new_matches = 0
    rows: list[tuple[Match, list[dict[str, object]]]] = []
    for item in parsed.matches:
        key = (teams[item.home], teams[item.away])
        match = existing.get(key)
        if match is None:
            match = Match(league=league.id, season=season, home_team_id=key[0], away_team_id=key[1])
            db.add(match)
            new_matches += 1
        match.kickoff_utc = item.kickoff_utc
        match.kickoff_has_time = item.kickoff_has_time
        match.status = "finished"
        match.home_goals, match.away_goals = item.home_goals, item.away_goals
        match.home_goals_ht, match.away_goals_ht = item.home_goals_ht, item.away_goals_ht
        for name, value in item.stats.items():
            setattr(match, name, value)
        match.home_xg, match.away_xg = item.home_xg, item.away_xg
        match.referee = item.referee
        match.source = SOURCE
        quotes = [
            {
                "source": SOURCE,
                "bookmaker": q.bookmaker,
                "market": q.market,
                "line": q.line,
                "selection": q.selection,
                "phase": q.phase,
                "price": q.price,
            }
            for q in item.quotes
        ]
        rows.append((match, quotes))
    db.flush()

    # As odds do arquivo substituem as anteriores da mesma fonte: o arquivo é a verdade daquele momento. Só jogos que
    # já existiam podem ter odds antigas, e o filtro de horário faz o TimescaleDB abrir só as partes daquele período:
    # sem ele, apagar descomprime a tabela inteira (estourou o limite de 100 mil linhas na primeira importação nova).
    match_ids = [match.id for match, _ in rows if match.id in previous_ids]
    if match_ids:
        low = min(previous_kickoffs) - timedelta(days=2)
        high = max(previous_kickoffs) + timedelta(days=2)
    if match_ids and not full:
        cutoff = (now or datetime.now(UTC)) - timedelta(days=RECENT_DAYS)
        with_quotes = set(
            db.scalars(
                select(OddsQuote.match_id)
                .distinct()
                .where(
                    OddsQuote.match_id.in_(match_ids),
                    OddsQuote.source == SOURCE,
                    OddsQuote.kickoff_utc.between(low, high),
                )
            )
        )
        keep = {m.id for m, _ in rows if m.id in with_quotes and as_utc(m.kickoff_utc) < cutoff}
        rows = [(m, q) if m.id not in keep else (m, []) for m, q in rows]
        match_ids = [i for i in match_ids if i in with_quotes and i not in keep]  # sem odds: nada a apagar
    if match_ids:
        # Janela só dos jogos regravados: o TimescaleDB separa as partes pelo horário, não pelo jogo.
        low = min(previous_by_id[i] for i in match_ids) - timedelta(days=2)
        high = max(previous_by_id[i] for i in match_ids) + timedelta(days=2)
        for start in range(0, len(match_ids), 900):
            chunk = match_ids[start : start + 900]
            db.execute(
                delete(OddsQuote).where(
                    OddsQuote.match_id.in_(chunk),
                    OddsQuote.source == SOURCE,
                    OddsQuote.kickoff_utc.between(low, high),
                )
            )
    payload = [
        {**quote, "match_id": match.id, "kickoff_utc": match.kickoff_utc} for match, quotes in rows for quote in quotes
    ]
    for start in range(0, len(payload), _INSERT_BATCH):
        db.execute(insert(OddsQuote), payload[start : start + _INSERT_BATCH])

    db.add(
        DataImport(
            source=SOURCE,
            league=league.id,
            season=season,
            file_sha256=hashlib.sha256(raw).hexdigest(),
            matches=len(rows),
            quotes=len(payload),
            skipped_rows=parsed.skipped_rows,
        )
    )
    db.commit()
    return ImportSummary(league.id, season, len(rows), new_matches, len(payload), parsed.skipped_rows)
