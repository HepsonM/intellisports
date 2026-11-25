"""Compressão do TimescaleDB na tabela de odds.

A compressão só existe em hypertables, que são particionadas por tempo. A tabela de odds não tinha coluna de tempo:
ganha o horário do jogo (`kickoff_utc`, copiado de `matches`). Toda chave única de uma hypertable precisa conter a
coluna de tempo, então a chave natural passa a incluí-la e a coluna `id` (que nada usava) sai.

- Partes (chunks) de 90 dias pelo horário do jogo.
- Compressão agrupada por casa e mercado (`segmentby`), que é como os relatórios leem, e ordenada por jogo.
- Política: comprime as partes com jogos de mais de 120 dias. A temporada atual, que ainda recebe atualizações,
  fica sem comprimir. Inserir ou apagar em parte comprimida continua funcionando, só fica mais lento.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE odds_quotes ADD COLUMN kickoff_utc timestamptz")
    op.execute("UPDATE odds_quotes q SET kickoff_utc = m.kickoff_utc FROM matches m WHERE m.id = q.match_id")
    op.execute("ALTER TABLE odds_quotes ALTER COLUMN kickoff_utc SET NOT NULL")
    op.execute("ALTER TABLE odds_quotes DROP CONSTRAINT odds_quotes_pkey")
    op.execute("ALTER TABLE odds_quotes DROP COLUMN id")
    op.execute(
        "ALTER TABLE odds_quotes DROP CONSTRAINT odds_quotes_match_id_source_bookmaker_market_line_selection_key"
    )
    op.execute(
        "ALTER TABLE odds_quotes ADD CONSTRAINT odds_quotes_pkey "
        "PRIMARY KEY (match_id, source, bookmaker, market, line, selection, phase, kickoff_utc)"
    )
    op.execute(
        "SELECT create_hypertable('odds_quotes', by_range('kickoff_utc', INTERVAL '90 days'), migrate_data => true)"
    )
    op.execute(
        "ALTER TABLE odds_quotes SET (timescaledb.compress, "
        "timescaledb.compress_segmentby = 'bookmaker, market', "
        "timescaledb.compress_orderby = 'match_id, source, phase, line, selection')"
    )
    op.execute("SELECT add_compression_policy('odds_quotes', compress_after => INTERVAL '120 days')")


def downgrade() -> None:
    # Uma hypertable não volta a ser tabela comum no lugar: seria preciso copiar tudo para uma tabela nova.
    # Os dados são reproduzíveis a partir de backend/data/raw (reimportação), então não há volta automática.
    raise NotImplementedError("Para desfazer, recrie a tabela e reimporte os dados de backend/data/raw.")
