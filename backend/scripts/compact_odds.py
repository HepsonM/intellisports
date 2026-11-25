"""Recomprime e reindexa a tabela de odds depois de uma importação grande em períodos antigos.

Uso (dentro do container da API):
    docker compose exec api-dev python scripts/compact_odds.py

Por quê: odds novas de jogos antigos entram em partes já comprimidas como um pedaço sem compressão, e os índices
dessas partes incham. A rotina automática do TimescaleDB não recomprime partes já marcadas como comprimidas, e VACUUM
não encolhe índice. Medido em 23/11/2026, depois de importar as 11 ligas de pesquisa: 896 MB → 135 MB.
"""

from sqlalchemy import create_engine, text

from intellisports.config import get_settings


def main() -> int:
    engine = create_engine(get_settings().database_url.get_secret_value(), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        before = conn.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))")).scalar_one()
        old = conn.execute(text("SELECT show_chunks('odds_quotes', older_than => interval '120 days')")).scalars().all()
        for chunk in old:
            conn.execute(text("SELECT compress_chunk(CAST(:c AS regclass), recompress => true)"), {"c": str(chunk)})
        for chunk in conn.execute(text("SELECT show_chunks('odds_quotes')")).scalars().all():
            conn.execute(text(f"REINDEX TABLE {chunk}"))  # nome vindo do próprio TimescaleDB, não de entrada externa
        after = conn.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))")).scalar_one()
    print(f"{len(old)} partes recomprimidas; banco: {before} → {after}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
