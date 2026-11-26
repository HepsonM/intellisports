"""Junta os times de copa duplicados: o time "World" criado pelo ao vivo e o mesmo time das ligas de pesquisa.

O coletor das copas (Champions, Liga Europa, Libertadores) só procurava par nos países das 5 ligas; times de outras
ligas importadas (Süper Lig, Primeira Liga, Eredivisie, Ligue 1...) viravam um registro novo com país "World".

Par: nome igual depois de normalizar (ou igual a um apelido), ou parecido o bastante e sem ambiguidade (mesmas regras
do coletor). Junção: jogos, apelidos, jogos recentes (`team_games`) e notas passam para o time da liga; o nome da
copa vira apelido da API-Football; o código da API-Football passa junto; o registro "World" é apagado.

Uso: `python scripts/merge_cup_teams.py` (só lista) e `python scripts/merge_cup_teams.py --apply` (junta).
"""

import argparse
import difflib

from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from intellisports.config import get_settings
from intellisports.models import Match, NewsNote, Team, TeamAlias, TeamGame
from intellisports.services.team_matching import normalize_name

MIN_SCORE = 0.8
MARGIN = 0.1
SOURCE = "api_football"
# Pares que a regra automática não pega (apelidos curtos dos CSVs), conferidos à mão em 26/11/2026.
MANUAL = {"Paris Saint Germain": ("Paris SG", "France"), "Sporting CP": ("Sp Lisbon", "Portugal")}


def labels(db: Session) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {}
    for t in db.scalars(select(Team).where(Team.country != "World")):
        out.setdefault(t.id, set()).add(t.name)
    for a in db.scalars(select(TeamAlias)):
        if a.team_id in out:
            out[a.team_id].add(a.alias)
    return out


def best_pair(name: str, pool: dict[int, set[str]]) -> tuple[int | None, float, str]:
    target = normalize_name(name)
    exact = [tid for tid, names in pool.items() if target in {normalize_name(n) for n in names}]
    if len(exact) == 1:
        return exact[0], 1.0, "nome igual"
    if len(exact) > 1:
        return None, 1.0, f"ambíguo ({len(exact)} times com o mesmo nome)"
    scored = sorted(
        (
            (max(difflib.SequenceMatcher(None, target, normalize_name(n)).ratio() for n in names), tid)
            for tid, names in pool.items()
        ),
        reverse=True,
    )
    if scored and scored[0][0] >= MIN_SCORE and scored[0][0] - (scored[1][0] if len(scored) > 1 else 0) >= MARGIN:
        return scored[0][1], scored[0][0], "parecido"
    return None, scored[0][0] if scored else 0.0, "sem par seguro"


def merge(db: Session, world: Team, target: Team) -> None:
    db.execute(update(Match).where(Match.home_team_id == world.id).values(home_team_id=target.id))
    db.execute(update(Match).where(Match.away_team_id == world.id).values(away_team_id=target.id))
    db.execute(update(NewsNote).where(NewsNote.team_id == world.id).values(team_id=target.id))
    known = set(db.scalars(select(TeamGame.fixture_id).where(TeamGame.team_id == target.id)))
    if known:
        db.execute(delete(TeamGame).where(TeamGame.team_id == world.id, TeamGame.fixture_id.in_(known)))
    db.execute(update(TeamGame).where(TeamGame.team_id == world.id).values(team_id=target.id))
    for alias in db.scalars(select(TeamAlias).where(TeamAlias.team_id == world.id)):
        clash = db.scalar(
            select(TeamAlias)
            .where(TeamAlias.source == alias.source, TeamAlias.country == alias.country, TeamAlias.alias == alias.alias)
            .where(TeamAlias.team_id == target.id)
        )
        if clash is not None:
            db.delete(alias)
        else:
            alias.team_id = target.id
    db.flush()
    has_alias = db.scalar(
        select(TeamAlias).where(
            TeamAlias.source == SOURCE, TeamAlias.alias == world.name, TeamAlias.team_id == target.id
        )
    )
    if has_alias is None:
        db.add(TeamAlias(source=SOURCE, country="World", alias=world.name, team_id=target.id))
    if target.api_football_id is None:
        target.api_football_id = world.api_football_id
    if target.history_fetched_at is None:
        target.history_fetched_at = world.history_fetched_at
    db.flush()
    db.delete(world)
    db.flush()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        pool = labels(db)
        names = {t.id: t for t in db.scalars(select(Team).where(Team.id.in_(list(pool))))}
        merged = 0
        for world in db.scalars(select(Team).where(Team.country == "World").order_by(Team.name)).all():
            target_id, score, why = best_pair(world.name, pool)
            target = names.get(target_id) if target_id else None
            if target is None and world.name in MANUAL:
                name, country = MANUAL[world.name]
                target = db.scalar(select(Team).where(Team.name == name, Team.country == country))
                score, why = 1.0, "par manual"
            where = f"{target.name} ({target.country})" if target else "—"
            print(f"{world.name:30} -> {where:40} {why} {score:.2f}")
            if target is not None and args.apply:
                merge(db, world, target)
                merged += 1
        if args.apply:
            db.commit()
            print(f"juntados: {merged}")


if __name__ == "__main__":
    main()
