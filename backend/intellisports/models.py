"""Tabelas da aplicação."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """O SQLite devolve datas sem fuso; o PostgreSQL já as devolve em UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    totp_secret_encrypted: Mapped[str | None] = mapped_column(Text)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_last_counter: Mapped[int | None] = mapped_column(Integer)
    # Declaração de maioridade feita no cadastro (jogo responsável: público 18+).
    adult_confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Pausa voluntária: até esta data o sistema não registra apostas, nem no papel. Não pode ser encurtada.
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginFailure(Base):
    __tablename__ = "login_failures"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), index=True)
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Credential(Base):
    """Credenciais e estado de uma integração. `ciphertext` nulo significa chaves vindas do .env."""

    __tablename__ = "credentials"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(50))
    ciphertext: Mapped[str | None] = mapped_column(Text)
    masked: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20))
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(50))


class OnboardingProgress(Base):
    __tablename__ = "onboarding_progress"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    current_step: Mapped[int] = mapped_column(Integer, default=1)
    completed_steps: Mapped[list[int]] = mapped_column(JSON, default=list)


# --- Dados de futebol (Fase 2) -----------------------------------------------------------------------------------


class Team(Base):
    """Time com nome canônico (o do football-data.co.uk). Nomes de outras fontes ficam em TeamAlias."""

    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("country", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    country: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(100))
    # Código do time na API-Football, aprendido pela agenda do ao vivo (para buscar o histórico de times de copa).
    api_football_id: Mapped[int | None] = mapped_column(Integer, index=True)
    # Última busca dos jogos recentes do time na API-Football (no máximo uma por dia).
    history_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TeamGame(Base):
    """Jogo recente de um time, de qualquer competição, pela API-Football.

    Completa a amostra da tabela de frequências e das regras pré-live quando o time não tem jogos suficientes no
    banco (times de copa de fora das ligas coletadas). Gols do tempo normal (90 minutos), como nos mercados.
    """

    __tablename__ = "team_games"
    __table_args__ = (UniqueConstraint("team_id", "fixture_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True)
    fixture_id: Mapped[int] = mapped_column(Integer)
    kickoff_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_home: Mapped[bool] = mapped_column(Boolean)
    goals_for: Mapped[int] = mapped_column(SmallInteger)
    goals_against: Mapped[int] = mapped_column(SmallInteger)
    ht_for: Mapped[int | None] = mapped_column(SmallInteger)
    ht_against: Mapped[int | None] = mapped_column(SmallInteger)
    competition: Mapped[str] = mapped_column(String(80))
    opponent: Mapped[str] = mapped_column(String(100))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TeamAlias(Base):
    __tablename__ = "team_aliases"
    __table_args__ = (UniqueConstraint("source", "country", "alias"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(40))
    country: Mapped[str] = mapped_column(String(40))
    alias: Mapped[str] = mapped_column(String(100))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True)


class Match(Base):
    """Um jogo. Cada confronto acontece uma vez por temporada (turno e returno): a chave natural evita duplicatas."""

    __tablename__ = "matches"
    __table_args__ = (
        UniqueConstraint("league", "season", "home_team_id", "away_team_id"),
        Index("ix_matches_league_kickoff", "league", "kickoff_utc"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    league: Mapped[str] = mapped_column(String(20))
    season: Mapped[str] = mapped_column(String(9))  # "2025/26" na Europa, "2025" no Brasil
    kickoff_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # False quando a fonte só traz a data (temporadas antigas): o horário gravado é meia-noite de Londres.
    kickoff_has_time: Mapped[bool] = mapped_column(Boolean, default=True)
    home_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    away_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    # finished | scheduled | live | postponed | cancelled (só 'finished' entra em backtest e cobertura)
    status: Mapped[str] = mapped_column(String(12))
    matchday: Mapped[int | None] = mapped_column(SmallInteger)
    neutral: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # campo neutro (final)
    # Identificador do jogo no football-data.org, que traz o calendário da temporada atual.
    football_data_org_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    # Identificador do jogo na API-Football (ao vivo, Fase 7), gravado quando o jogo é acompanhado.
    api_football_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    # Quando os eventos históricos (gols, cartões, substituições) foram gravados; vazio = ainda não baixados.
    history_events_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Identificador do jogo na Sportmonks (ao vivo grátis da Premier League e da Bundesliga).
    sportmonks_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    home_goals: Mapped[int | None] = mapped_column(SmallInteger)
    away_goals: Mapped[int | None] = mapped_column(SmallInteger)
    home_goals_ht: Mapped[int | None] = mapped_column(SmallInteger)
    away_goals_ht: Mapped[int | None] = mapped_column(SmallInteger)
    home_shots: Mapped[int | None] = mapped_column(SmallInteger)
    away_shots: Mapped[int | None] = mapped_column(SmallInteger)
    home_shots_on_target: Mapped[int | None] = mapped_column(SmallInteger)
    away_shots_on_target: Mapped[int | None] = mapped_column(SmallInteger)
    home_corners: Mapped[int | None] = mapped_column(SmallInteger)
    away_corners: Mapped[int | None] = mapped_column(SmallInteger)
    home_fouls: Mapped[int | None] = mapped_column(SmallInteger)
    away_fouls: Mapped[int | None] = mapped_column(SmallInteger)
    home_yellow: Mapped[int | None] = mapped_column(SmallInteger)
    away_yellow: Mapped[int | None] = mapped_column(SmallInteger)
    home_red: Mapped[int | None] = mapped_column(SmallInteger)
    away_red: Mapped[int | None] = mapped_column(SmallInteger)
    home_xg: Mapped[float | None] = mapped_column(Double)
    away_xg: Mapped[float | None] = mapped_column(Double)
    referee: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OddsQuote(Base):
    """Odd histórica de uma casa num mercado.

    `phase`: 'pre_closing' (coletada antes do jogo; no football-data.co.uk, sexta ou terça à tarde) ou 'closing'
    (a última antes do apito). Um modelo pré-jogo nunca pode usar 'closing' como entrada: ela só existe no apito.

    No Postgres é uma hypertable do TimescaleDB, particionada e comprimida pelo horário do jogo (migração 0004).
    Por isso a chave é a natural e inclui `kickoff_utc`, cópia do horário de `matches`.
    """

    __tablename__ = "odds_quotes"
    __table_args__ = (Index("ix_odds_quotes_market", "market", "bookmaker", "phase"),)

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True, index=True)
    source: Mapped[str] = mapped_column(String(40), primary_key=True)
    bookmaker: Mapped[str] = mapped_column(String(40), primary_key=True)
    market: Mapped[str] = mapped_column(String(12), primary_key=True)  # 1x2 | ou | ah
    # Linha do mercado: 2.5 no mais/menos; handicap do mandante no asiático; 0 no 1X2 (nunca nulo, por causa da chave).
    line: Mapped[float] = mapped_column(Double, primary_key=True, default=0.0)
    selection: Mapped[str] = mapped_column(String(8), primary_key=True)  # home | draw | away | over | under
    phase: Mapped[str] = mapped_column(String(12), primary_key=True)
    kickoff_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    price: Mapped[float] = mapped_column(Double)


class DataImport(Base):
    """Registro de cada importação (auditoria e tela Dados)."""

    __tablename__ = "data_imports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(40))
    league: Mapped[str] = mapped_column(String(20))
    season: Mapped[str] = mapped_column(String(9))
    file_sha256: Mapped[str] = mapped_column(String(64))
    matches: Mapped[int] = mapped_column(Integer)
    quotes: Mapped[int] = mapped_column(Integer)
    skipped_rows: Mapped[int] = mapped_column(Integer)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Avaliador (Fase 3) --------------------------------------------------------------------------------------------


class Trial(Base):
    """Um teste pré-registrado (regra 7): hipótese, configuração e critérios congelados antes de rodar.

    Nunca é apagado nem editado. Mudar a configuração cria outro teste, que soma no N de tentativas. Controles
    (`kind = control`) medem o motor e não contam no N: não podem ser aprovados.
    """

    __tablename__ = "trials"
    __table_args__ = (UniqueConstraint("user_id", "config_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(12))  # strategy | model | control
    name: Mapped[str] = mapped_column(String(120))
    hypothesis: Mapped[str] = mapped_column(Text)
    expected_result: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(64))
    counts_in_n: Mapped[bool] = mapped_column(Boolean)


class BacktestRun(Base):
    """Uma execução de um teste. O relatório da primeira execução concluída é o resultado oficial."""

    __tablename__ = "backtest_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    trial_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trials.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # running | done | error | invalid. "invalid" = concluída, mas com um defeito descoberto depois (ex.: dado
    # corrompido na fonte). Fica no histórico com o motivo em `error_code`; deixa de ser o resultado oficial.
    status: Mapped[str] = mapped_column(String(12), default="running")
    trials_at_run: Mapped[int] = mapped_column(Integer, default=0)  # N usado no Sharpe deflacionado
    report: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(50))


# --- Banca fictícia, apostas no papel e sinais (Fase 5) ---------------------------------------------------------


class OddsSnapshotRun(Base):
    """Uma coleta de odds atuais (The Odds API) de uma liga, com o consumo de créditos informado pela fonte."""

    __tablename__ = "odds_snapshot_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    league: Mapped[str] = mapped_column(String(20))
    events: Mapped[int] = mapped_column(Integer)
    linked: Mapped[int] = mapped_column(Integer)
    unmatched: Mapped[list[str]] = mapped_column(JSON, default=list)
    credits_used: Mapped[int | None] = mapped_column(Integer)  # custo desta chamada
    credits_remaining: Mapped[int | None] = mapped_column(Integer)


class OddsSnapshot(Base):
    """Odd de um momento ("foto"), já resumida: Pinnacle, Betfair Exchange e média das casas (`books` = quantas).

    É a odd que uma aposta no papel registra. As odds de fechamento continuam vindo do histórico (`odds_quotes`).
    """

    __tablename__ = "odds_snapshots"
    __table_args__ = (Index("ix_odds_snapshots_match_time", "match_id", "captured_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("odds_snapshot_runs.id", ondelete="CASCADE"), index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    bookmaker: Mapped[str] = mapped_column(String(40))  # pinnacle | betfair_exchange | market_avg
    market: Mapped[str] = mapped_column(String(12))
    line: Mapped[float] = mapped_column(Double, default=0.0)
    selection: Mapped[str] = mapped_column(String(8))
    price: Mapped[float] = mapped_column(Double)
    books: Mapped[int] = mapped_column(SmallInteger, default=1)


class Bankroll(Base):
    """A banca fictícia do usuário. O saldo não é gravado: é a banca inicial mais o lucro das apostas liquidadas."""

    __tablename__ = "bankrolls"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    initial: Mapped[float] = mapped_column(Double)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Pico do saldo, para medir a queda. Só sobe; a revisão depois de uma pausa por queda o traz para o saldo atual.
    peak_balance: Mapped[float] = mapped_column(Double)
    # Limites do usuário (UserRiskLimits); vazio = os tetos do código.
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    kill_switch: Mapped[bool] = mapped_column(Boolean, default=False)
    kill_switch_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    drawdown_paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Modo Automático (Fase 8): aprova sozinho os sinais pendentes, sempre no papel e sob o Agente de Risco.
    auto_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_mode_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Signal(Base):
    """Sinal de um componente aprovado no Avaliador, esperando aprovação manual (Modo Aprovação)."""

    __tablename__ = "signals"
    __table_args__ = (UniqueConstraint("user_id", "trial_id", "match_id", "market"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    trial_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trials.id", ondelete="CASCADE"))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    market: Mapped[str] = mapped_column(String(12))
    line: Mapped[float] = mapped_column(Double, default=0.0)
    selection: Mapped[str] = mapped_column(String(8))
    odd: Mapped[float] = mapped_column(Double)
    price_source: Mapped[str] = mapped_column(String(40))
    odds_captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    model_probability: Mapped[float | None] = mapped_column(Double)
    market_probability: Mapped[float | None] = mapped_column(Double)  # do mercado, sem a margem
    expected_profit: Mapped[float] = mapped_column(Double)
    explanation: Mapped[str] = mapped_column(Text)
    # pending | approved | rejected | vetoed | expired
    status: Mapped[str] = mapped_column(String(10), default="pending")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    veto_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)


class PaperBet(Base):
    """Aposta no papel. Registrada com a odd da foto do momento; nunca editada depois (só liquidada)."""

    __tablename__ = "paper_bets"
    # Uma aposta por mercado por jogo (regra 4), garantida também pelo banco.
    __table_args__ = (UniqueConstraint("user_id", "match_id", "market"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    origin: Mapped[str] = mapped_column(String(10))  # signal | manual
    signal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("signals.id", ondelete="SET NULL"))
    market: Mapped[str] = mapped_column(String(12))
    line: Mapped[float] = mapped_column(Double, default=0.0)
    selection: Mapped[str] = mapped_column(String(8))
    odd: Mapped[float] = mapped_column(Double)
    price_source: Mapped[str] = mapped_column(String(40))
    odds_captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expected_profit: Mapped[float | None] = mapped_column(Double)
    stake: Mapped[float] = mapped_column(Double)
    balance_before: Mapped[float] = mapped_column(Double)
    risk_checks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(8), default="open")  # open | settled | void
    outcome: Mapped[str | None] = mapped_column(String(12))  # ganhou, meio ganho, devolvida, meia perda, perdeu
    profit: Mapped[float | None] = mapped_column(Double)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RiskEvent(Base):
    """Histórico do Agente de Risco: kill switch, pausas, revisões, limites alterados e vetos."""

    __tablename__ = "risk_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(24))
    detail: Mapped[str] = mapped_column(Text)


# --- Claude: Notícias, Escalações e Professor (Fase 6) ----------------------------------------------------------


class LlmSettings(Base):
    """Orçamento mensal e modelo de cada uso do Claude, por usuário."""

    __tablename__ = "llm_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    monthly_budget_usd: Mapped[float] = mapped_column(Double, default=10.0)
    news_model: Mapped[str] = mapped_column(String(40))
    professor_model: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class LlmUsage(Base):
    """Cada chamada ao Claude, com tokens e custo em dólares (para o teto do orçamento e a tela de custos)."""

    __tablename__ = "llm_usage"
    __table_args__ = (Index("ix_llm_usage_user_at", "user_id", "at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    purpose: Mapped[str] = mapped_column(String(20))  # news | professor
    model: Mapped[str] = mapped_column(String(40))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    web_searches: Mapped[int] = mapped_column(Integer, default=0)  # buscas na web (US$ 0,01 cada)
    cost_usd: Mapped[float] = mapped_column(Double, default=0.0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error_code: Mapped[str | None] = mapped_column(String(40))


class NewsItem(Base):
    """Item de um feed RSS: só título, link, data e o resumo do próprio feed (a página da notícia nunca é baixada)."""

    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("source", "link"),
        Index("ix_news_items_league_published", "league", "published_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(30))
    league: Mapped[str] = mapped_column(String(20))
    link: Mapped[str] = mapped_column(String(600))
    title: Mapped[str] = mapped_column(String(400))
    summary: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NewsFeedFetch(Base):
    """Última leitura de cada feed (para respeitar o intervalo mínimo e mostrar o estado na tela)."""

    __tablename__ = "news_feed_fetches"

    source: Mapped[str] = mapped_column(String(30), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))  # ok | error code
    items: Mapped[int] = mapped_column(Integer, default=0)


class NewsNote(Base):
    """Fato extraído das notícias pelo Claude (desfalque, volta, escalação, rodízio). Contexto, fora dos modelos."""

    __tablename__ = "news_notes"
    __table_args__ = (Index("ix_news_notes_user_league", "user_id", "league", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    league: Mapped[str] = mapped_column(String(20))
    item_id: Mapped[int] = mapped_column(ForeignKey("news_items.id", ondelete="CASCADE"))
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", ondelete="SET NULL"))
    match_id: Mapped[int | None] = mapped_column(ForeignKey("matches.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(12))  # injury | suspension | return | lineup | rotation | coach | other
    status: Mapped[str] = mapped_column(String(12))  # out | doubtful | available | confirmed | unknown
    player: Mapped[str | None] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    model: Mapped[str] = mapped_column(String(40))


class ProfessorNote(Base):
    """Texto do Professor. Gerado uma vez por assunto e guardado: abrir de novo não gasta créditos."""

    __tablename__ = "professor_notes"
    __table_args__ = (UniqueConstraint("user_id", "kind", "ref"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(12))  # bet | signal | weekly
    ref: Mapped[str] = mapped_column(String(64))  # id da aposta/sinal ou a semana ("2026-W48")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    model: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    cost_usd: Mapped[float] = mapped_column(Double, default=0.0)


# --- Ao vivo: acompanhamento, fotos, eventos e alertas (Fase 7) ------------------------------------------------


class LiveTrack(Base):
    """Um jogo acompanhado ao vivo. No plano grátis da API-Football, um por vez (cota de 100 requisições por dia)."""

    __tablename__ = "live_tracks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    api_fixture_id: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interval_seconds: Mapped[int] = mapped_column(Integer, default=120)
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | finished | stopped | error
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    polls: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(40))
    # Fonte dos dados ao vivo: api_football (Fase 7, protocolo v1 da pressão) ou sportmonks (Premier League e
    # Bundesliga).
    source: Mapped[str] = mapped_column(String(20), default="api_football")


class LiveSnapshot(Base):
    """Foto do jogo num instante: minuto, placar e estatísticas acumuladas de cada time (como a fonte entrega)."""

    __tablename__ = "live_snapshots"
    __table_args__ = (Index("ix_live_snapshots_match_time", "match_id", "captured_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(6))  # 1H, HT, 2H, ET, P, FT...
    minute: Mapped[int] = mapped_column(SmallInteger)
    extra: Mapped[int | None] = mapped_column(SmallInteger)
    home_goals: Mapped[int] = mapped_column(SmallInteger)
    away_goals: Mapped[int] = mapped_column(SmallInteger)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # {"home": {...}, "away": {...}}
    source: Mapped[str] = mapped_column(String(20), default="api_football")


class LiveEvent(Base):
    """Gol, cartão ou substituição, como a fonte registra."""

    __tablename__ = "live_events"
    __table_args__ = (UniqueConstraint("match_id", "source", "minute", "extra", "side", "type", "detail", "player"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    minute: Mapped[int] = mapped_column(SmallInteger)
    extra: Mapped[int] = mapped_column(SmallInteger, default=0)
    side: Mapped[str] = mapped_column(String(4))  # home | away
    type: Mapped[str] = mapped_column(String(12))  # Goal | Card | subst | Var
    detail: Mapped[str] = mapped_column(String(60), default="")
    player: Mapped[str] = mapped_column(String(120), default="")
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    source: Mapped[str] = mapped_column(String(20), default="api_football")


class LivePlayer(Base):
    """Estatísticas de um jogador no jogo, na última foto (Sportmonks: dezenas de dados por jogador, ao vivo)."""

    __tablename__ = "live_players"

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    player_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    side: Mapped[str] = mapped_column(String(4))
    name: Mapped[str] = mapped_column(String(120))
    number: Mapped[int | None] = mapped_column(SmallInteger)
    starter: Mapped[bool] = mapped_column(Boolean, default=True)
    formation_field: Mapped[str | None] = mapped_column(String(10))
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LineProjection(Base):
    """Eventos esperados de um jogo num mercado (cartões, escanteios...) pelo modelo de contagem
    (`forecasting/counts.py`), só com dados de antes do jogo. Calculado pela tarefa `line_projections`; estudo."""

    __tablename__ = "line_projections"

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    market: Mapped[str] = mapped_column(String(16), primary_key=True)  # cards | corners
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lam: Mapped[float] = mapped_column(Double)  # eventos esperados (cartões: amarelo 1, vermelho 2)
    alpha: Mapped[float] = mapped_column(Double)  # variação além da Poisson (binomial negativa)
    league_mean: Mapped[float] = mapped_column(Double)
    referee: Mapped[str | None] = mapped_column(String(80))
    referee_games: Mapped[int] = mapped_column(Integer)
    h2h_games: Mapped[int] = mapped_column(Integer)
    factors: Mapped[dict[str, Any]] = mapped_column(JSON)  # {fator: {"x": log da razão, "w": peso}}


class ProtocolRegistration(Base):
    """Hipótese pré-registrada depois do início da observação (ex.: pressão v2). Congelada pelo hash; o resultado,
    uma vez atingida a regra de parada, também fica congelado. Soma no N quando `protocol["counts_in_n"]`."""

    __tablename__ = "protocol_registrations"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    protocol: Mapped[dict[str, Any]] = mapped_column(JSON)
    protocol_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuleExploration(Base):
    """Uma variação de regra de alerta testada no replay. Cada configuração diferente é uma tentativa e soma no N
    (regra 7): explorar parâmetros olhando o passado é tentar até achar."""

    __tablename__ = "rule_explorations"
    __table_args__ = (UniqueConstraint("user_id", "config_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    config_hash: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PreliveBacktest(Base):
    """Backtest de uma regra pré-live nos jogos históricos. O oficial é a primeira execução de cada configuração;
    as seguintes ficam registradas, mas não o substituem. Nada é apagado."""

    __tablename__ = "prelive_backtests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("alert_rules.id", ondelete="CASCADE"), index=True)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    config_hash: Mapped[str] = mapped_column(String(64))
    official: Mapped[bool] = mapped_column(Boolean)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class LabCycle(Base):
    """Um ciclo do laboratório adaptativo das regras de alerta: treino nos jogos anteriores, candidatas congeladas e
    validação só nos jogos depois do início do ciclo. Protocolo congelado com hash; nada é apagado."""

    __tablename__ = "lab_cycles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(12))  # validating | finished
    train_games: Mapped[int] = mapped_column(Integer)
    variations: Mapped[int] = mapped_column(Integer)
    new_trials: Mapped[int] = mapped_column(Integer)
    protocol: Mapped[dict[str, Any]] = mapped_column(JSON)
    protocol_hash: Mapped[str] = mapped_column(String(64))
    candidates: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LiveOdds(Base):
    """Odds ao vivo de um jogo coletado, uma foto por minuto (API-Football, `/odds/live`). **Só para estudo.**

    A fonte não diz de que casa são; pelo formato (odds fracionárias, nomes de mercado) é provavelmente a bet365, sem
    confirmação (decisão do usuário em 25/11/2026). Nunca viram preço de aposta no papel nem são publicadas.
    `markets`: {"1x2": {home, draw, away}, "next_goal": {n, home, none, away}, "ou": {line, over, under}}; mercado
    suspenso fica de fora.
    """

    __tablename__ = "live_odds"
    __table_args__ = (Index("ix_live_odds_match_time", "match_id", "captured_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_update: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    minute: Mapped[int | None] = mapped_column(SmallInteger)
    home_goals: Mapped[int | None] = mapped_column(SmallInteger)
    away_goals: Mapped[int | None] = mapped_column(SmallInteger)
    blocked: Mapped[bool] = mapped_column(Boolean, default=False)  # a casa travou as apostas (lance perigoso, gol)
    markets: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class PrematchOdds(Base):
    """Odds pré-jogo de um jogo acompanhado ao vivo, só para medir a força dos times no modelo ao vivo.

    Vêm da API-Football (Pinnacle e média das casas), uma foto até 1 hora antes do apito. Nunca viram preço de aposta
    no papel: essas continuam vindo de `odds_snapshots` (The Odds API). `books = 0` registra que a fonte não tinha odds.
    `prices`: {"pinnacle" | "market_avg": {"1x2": {"home", "draw", "away"}, "ou2.5": {"over", "under"}}}.
    """

    __tablename__ = "prematch_odds"

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(20), primary_key=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    books: Mapped[int] = mapped_column(SmallInteger, default=0)
    prices: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class SourceQuota(Base):
    """Saldo de requisições informado pela fonte na última resposta (para não estourar a cota do dia)."""

    __tablename__ = "source_quotas"

    source: Mapped[str] = mapped_column(String(30), primary_key=True)
    remaining: Mapped[int | None] = mapped_column(Integer)
    limit_day: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Plano e fim da assinatura pelo `/status` (API-Football), para avisar antes de vencer (não renova sozinho).
    plan_name: Mapped[str | None] = mapped_column(String(40))
    plan_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plan_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AlertRule(Base):
    """Regra de alerta do usuário. Pela regra 7, toda regra registrada soma no N de tentativas."""

    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    name: Mapped[str] = mapped_column(String(120))
    hypothesis: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AlertEvent(Base):
    """Um disparo de regra num jogo."""

    __tablename__ = "alert_events"
    __table_args__ = (Index("ix_alert_events_rule_match", "rule_id", "match_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("alert_rules.id", ondelete="CASCADE"))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    minute: Mapped[int] = mapped_column(SmallInteger)
    home_goals: Mapped[int] = mapped_column(SmallInteger)
    away_goals: Mapped[int] = mapped_column(SmallInteger)
    message: Mapped[str] = mapped_column(Text)
    # Mercado ao vivo no momento do disparo (odds ao vivo da API-Football, só estudo): para medir o que a regra teria
    # rendido. Sem odd naquele minuto (mercado travado ou sem foto recente), ficam vazios.
    side: Mapped[str | None] = mapped_column(String(4))
    market: Mapped[str | None] = mapped_column(String(32))  # next_goal_side | over_main | corners_asian_next...
    line: Mapped[float | None] = mapped_column(Double)
    odd: Mapped[float | None] = mapped_column(Double)
    fair: Mapped[float | None] = mapped_column(Double)  # chance pelo mercado, sem margem
    # Chance do modelo ao vivo v2 no disparo (só registro, 30/12/2026; vazio fora dos mercados de gols ou nos
    # alertas anteriores). Não decide nada: serve para comparar modelo × casa nos alertas.
    model_p: Mapped[float | None] = mapped_column(Double)


class AlertBlock(Base):
    """Regra que cumpriu as condições mas não disparou por causa do preço (30/12/2026, só registro): sem odd do
    mercado-alvo, foto de odds travada ou velha, ou odd fora da faixa da regra. Uma linha por regra, jogo e motivo;
    `count` soma as voltas do coletor em que o bloqueio se repetiu. Serve para ver se as regras perdem justamente as
    melhores entradas; não entra em estudo, banca nem N."""

    __tablename__ = "alert_blocks"
    __table_args__ = (UniqueConstraint("rule_id", "match_id", "reason", name="uq_alert_blocks_rule_match_reason"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("alert_rules.id", ondelete="CASCADE"))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    # odds_missing | odds_blocked | odds_stale | market_missing | odd_below_min | odd_above_max
    reason: Mapped[str] = mapped_column(String(16))
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_minute: Mapped[int] = mapped_column(SmallInteger)
    last_minute: Mapped[int] = mapped_column(SmallInteger)
    home_goals: Mapped[int] = mapped_column(SmallInteger)  # placar na primeira vez
    away_goals: Mapped[int] = mapped_column(SmallInteger)
    count: Mapped[int] = mapped_column(Integer, default=1)
    side: Mapped[str | None] = mapped_column(String(4))
    market: Mapped[str | None] = mapped_column(String(32))
    line: Mapped[float | None] = mapped_column(Double)  # da última vez (vazio sem preço)
    odd: Mapped[float | None] = mapped_column(Double)
    fair: Mapped[float | None] = mapped_column(Double)
    model_p: Mapped[float | None] = mapped_column(Double)


# --- Notificações, Modo Automático e monitor dos componentes (Fase 8) --------------------------------------------


class Notification(Base):
    """Aviso ao usuário: título, texto curto e o link da tela que explica o que aconteceu."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(200))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationSettings(Base):
    __tablename__ = "notification_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    muted_kinds: Mapped[list[str]] = mapped_column(JSON, default=list)
    browser: Mapped[bool] = mapped_column(Boolean, default=False)


class ComponentStatus(Base):
    """Estado de um componente aprovado em operação (monitor de drift): ligado ou desligado por piora."""

    __tablename__ = "component_status"

    trial_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trials.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | disabled
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worse_streak: Mapped[int] = mapped_column(SmallInteger, default=0)
    last_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Observação no papel e coleta automática (Fase 9) ------------------------------------------------------------


class Observation(Base):
    """O período de observação no papel (Fase 9): protocolo congelado no início, data mínima e relatório final.

    O protocolo (perguntas, critérios, regra de escolha dos jogos ao vivo) é gravado com hash no início e nunca muda.
    O relatório final só pode ser gerado depois da data mínima e, uma vez gerado, também fica congelado.
    """

    __tablename__ = "observations"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    min_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    protocol: Mapped[dict[str, Any]] = mapped_column(JSON)
    protocol_hash: Mapped[str] = mapped_column(String(64))
    # Acompanhar sozinho um jogo por dia (regra de escolha do protocolo), para a amostra do teste da pressão.
    auto_track: Mapped[bool] = mapped_column(Boolean, default=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    final_report: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class JobRun(Base):
    """Última execução de cada tarefa periódica do coletor (calendário, fechamento, CSVs), para a tela mostrar a saúde
    da coleta."""

    __tablename__ = "job_runs"

    name: Mapped[str] = mapped_column(String(30), primary_key=True)
    last_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool] = mapped_column(Boolean)
    detail: Mapped[str] = mapped_column(Text, default="")
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # falhas seguidas (0 = última ok)


class PlayerMatchStat(Base):
    """Números de um jogador num jogo (API-Football, `/fixtures?ids=`: escalação e estatísticas por jogador), base do
    mercado de jogadores (props). Campo vazio na fonte fica vazio aqui: a fonte às vezes manda nulo onde seria 0, e
    isso é tratado no modelo por liga e temporada (30/11/2026)."""

    __tablename__ = "player_match_stats"
    __table_args__ = (
        Index("ix_player_match_stats_player_kickoff", "player_id", "kickoff"),
        Index("ix_player_match_stats_team_kickoff", "team_api_id", "kickoff"),
    )

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    player_id: Mapped[int] = mapped_column(Integer, primary_key=True)  # código do jogador na API-Football
    kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    league: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))  # home | away
    team_api_id: Mapped[int | None] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[str | None] = mapped_column(String(2))  # G, D, M, F
    starter: Mapped[bool] = mapped_column(Boolean)
    minutes: Mapped[int | None] = mapped_column(SmallInteger)
    shots: Mapped[int | None] = mapped_column(SmallInteger)
    shots_on: Mapped[int | None] = mapped_column(SmallInteger)
    goals: Mapped[int | None] = mapped_column(SmallInteger)
    assists: Mapped[int | None] = mapped_column(SmallInteger)
    fouls_committed: Mapped[int | None] = mapped_column(SmallInteger)
    fouls_drawn: Mapped[int | None] = mapped_column(SmallInteger)
    yellow: Mapped[int | None] = mapped_column(SmallInteger)
    red: Mapped[int | None] = mapped_column(SmallInteger)
    tackles: Mapped[int | None] = mapped_column(SmallInteger)
    interceptions: Mapped[int | None] = mapped_column(SmallInteger)
    saves: Mapped[int | None] = mapped_column(SmallInteger)
    key_passes: Mapped[int | None] = mapped_column(SmallInteger)
    rating: Mapped[float | None] = mapped_column(Double)


class PlayerProjection(Base):
    """Projeção de todos os jogadores de um jogo (`player_props.match_players`), pré-calculada pela tarefa
    `player_projections` para a aba Jogos de Jogadores (calcular na hora leva ~3 s por jogo). Só dados de antes do
    apito; estudo, não sugestão (01/12/2026)."""

    __tablename__ = "player_projections"

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class Injury(Base):
    """Desfalque de um jogador num jogo (API-Football `/injuries`, fonte licenciada; 20 jogos por requisição): "fora"
    (Missing Fixture) ou "dúvida" (Questionable), com o motivo. Contexto: não entra em modelo, sinal nem risco (a
    estratégia de desfalques foi reprovada: o fechamento já embute a escalação). 03/12/2026."""

    __tablename__ = "injuries"

    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    player_id: Mapped[int] = mapped_column(Integer, primary_key=True)  # código do jogador na API-Football
    team_api_id: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12))  # out | doubtful
    reason: Mapped[str] = mapped_column(String(80))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StudyProgress(Base):
    """Andamento diário de cada estudo (só números de coleta), para o ritmo e a data prevista (`services/health.py`).
    A mesma chave em outra fase (ajuste → teste) tem outra unidade."""

    __tablename__ = "study_progress"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    unit: Mapped[str] = mapped_column(String(40), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    done: Mapped[int] = mapped_column(Integer)
    target: Mapped[int] = mapped_column(Integer)


class ApiCache(Base):
    """Respostas da API-Football guardadas para os menus (classificação, elenco, jogador, busca).

    Cada consulta paga é feita uma vez e reaproveitada até vencer (`fetched_at` + validade definida no serviço).
    """

    __tablename__ = "api_cache"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[list[Any]] = mapped_column(JSON, default=list)


class PreliveJournalEntry(Base):
    """Diário pré-live: o candidato de valor de cada mercado num jogo, congelado 70 min antes do apito à odd da foto
    antecipada, e liquidado depois do jogo. Entrada simulada de 1 unidade para estudo e aprendizado: fora da banca,
    do Agente de Risco e do N (descritivo; escolher depois o que deu certo exige pré-registro novo)."""

    __tablename__ = "prelive_journal"
    __table_args__ = (UniqueConstraint("match_id", "market", "method"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    market: Mapped[str] = mapped_column(String(32))
    # "system" (o candidato de valor do modelo calibrado) ou "user_l10" (o método do usuário: histórico jogo a jogo,
    # `services/user_method.py`, pré-registrado em 12/12/2026).
    method: Mapped[str] = mapped_column(String(16), default="system", server_default="system")
    line: Mapped[float | None] = mapped_column(Double)
    side: Mapped[str] = mapped_column(String(8))
    selection_label: Mapped[str] = mapped_column(String(80))
    odd: Mapped[float] = mapped_column(Double)
    book: Mapped[str] = mapped_column(String(32))
    model: Mapped[float] = mapped_column(Double)
    market_prob: Mapped[float] = mapped_column(Double)
    edge: Mapped[float] = mapped_column(Double)
    kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    home_n: Mapped[int | None] = mapped_column(Integer)
    away_n: Mapped[int | None] = mapped_column(Integer)
    profit: Mapped[float | None] = mapped_column(Double)
    closing_odd: Mapped[float | None] = mapped_column(Double)
    clv: Mapped[float | None] = mapped_column(Double)
    void: Mapped[str | None] = mapped_column(String(80))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_minute: Mapped[int | None] = mapped_column(Integer)  # resultado garantido ao vivo neste minuto
    # Medição descritiva (12/12/2026): a mesma odd na foto de ~5 min antes do apito; a de 1 h quase nunca se mexe.
    close5_odd: Mapped[float | None] = mapped_column(Double)
    clv5: Mapped[float | None] = mapped_column(Double)


class PredictionLog(Base):
    """Registro de previsões para a calibração contínua: em cada jogo, no momento da decisão do diário pré-live, a
    chance do modelo e a da casa sem margem em cada linha com preço; depois do jogo, a fração ganha e perdida do lado
    (devolução e meia aposta contam). Lado canônico por linha (mais, mandante, sim; no 1x2 e na dupla chance, todos)."""

    __tablename__ = "prediction_log"
    __table_args__ = (UniqueConstraint("match_id", "market", "line", "side"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    market: Mapped[str] = mapped_column(String(32))
    line: Mapped[float] = mapped_column(Double, default=0.0)  # 0 nos mercados sem linha (1x2, dupla chance...)
    side: Mapped[str] = mapped_column(String(8))
    model: Mapped[float] = mapped_column(Double)  # chance do modelo antes da correção de calibração
    market_prob: Mapped[float] = mapped_column(Double)
    book: Mapped[str] = mapped_column(String(32))
    kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    won: Mapped[float | None] = mapped_column(Double)
    lost: Mapped[float | None] = mapped_column(Double)
    void: Mapped[str | None] = mapped_column(String(80))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CalibrationShift(Base):
    """Correção de calibração de um mercado (deslocamento no logit da chance do modelo), ajustada só com previsões já
    liquidadas. Uma linha por ajuste: o histórico mostra quando e quanto a correção mudou."""

    __tablename__ = "calibration_shifts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market: Mapped[str] = mapped_column(String(32), index=True)
    fitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    samples: Mapped[int] = mapped_column(Integer)
    shift: Mapped[float] = mapped_column(Double)
    # Peso da discordância com a casa (calibração v2); vazio nas linhas da v1 (só deslocamento).
    slope: Mapped[float | None] = mapped_column(Double)
    model_mean: Mapped[float] = mapped_column(Double)
    real_mean: Mapped[float] = mapped_column(Double)
    market_mean: Mapped[float] = mapped_column(Double)
    brier_model: Mapped[float] = mapped_column(Double)
    brier_fixed: Mapped[float] = mapped_column(Double)  # depois da correção (na mesma amostra)
    brier_market: Mapped[float] = mapped_column(Double)


class MultipleEntry(Base):
    """Múltipla simulada (estudo, fora da banca e do N): 2 ou 3 jogos próximos no horário, de uma família (gols,
    vitória, escanteios), congelada 70 min antes do primeiro apito. Perde quando uma perna perde; ganha com todas."""

    __tablename__ = "multiples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    family: Mapped[str] = mapped_column(String(16), index=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_kickoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    legs: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # jogo, mercado, linha, lado, odd, chances, resultado
    odd: Mapped[float] = mapped_column(Double)
    model_prob: Mapped[float] = mapped_column(Double)
    market_prob: Mapped[float] = mapped_column(Double)
    profit: Mapped[float | None] = mapped_column(Double)
    void: Mapped[str | None] = mapped_column(String(80))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StrategySeason(Base):
    """Temporada do ranking de bancas por estratégia. "Zerar" abre uma nova; as anteriores continuam consultáveis."""

    __tablename__ = "strategy_seasons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(200))


class StrategyState(Base):
    """Estado de uma estratégia descritiva (regra ao vivo, Diário pré-live ou Múltiplas de uma família): corte
    automático (acerto abaixo do que a casa previa, com 100+ entradas) e ajustes aprovados pelo usuário a partir da
    revisão dos analistas. Nada é apagado: reativar só limpa o corte e guarda quando."""

    __tablename__ = "strategy_states"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)  # rule:37 | journal:cartoes | multiple:corners
    cut_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cut_reason: Mapped[str | None] = mapped_column(Text)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    adjustments: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StrategyReview(Base):
    """Revisão dos analistas de uma estratégia: números calculados pelo código (por faixa de odd, minuto, mercado,
    casa...), propostas determinísticas e o texto do Claude explicando (ele não cria propostas nem decide)."""

    __tablename__ = "strategy_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40), index=True)
    label: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    trigger: Mapped[str] = mapped_column(String(16))  # weekly | cut | manual
    facts: Mapped[dict[str, Any]] = mapped_column(JSON)
    proposals: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    text: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(40))
    cost_usd: Mapped[float | None] = mapped_column(Double)
    llm_error: Mapped[str | None] = mapped_column(String(40))


class TimeMachineRun(Base):
    """Uma exploração ou validação da Máquina do tempo. O teste (`trial_id`) já soma no N; nada é apagado."""

    __tablename__ = "time_machine_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    trial_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trials.id"), unique=True)  # só no pré-jogo
    kind: Mapped[str] = mapped_column(String(8), default="prelive")  # prelive | live
    role: Mapped[str] = mapped_column(String(12))  # explore | validate
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("time_machine_runs.id"), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    conditions: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # ao vivo: resumo do replay da exploração
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MatchEventHistory(Base):
    """Evento de um jogo antigo, como a API-Football registra (gol contra fica do lado do time beneficiado).

    Separado de `live_events`: o ao vivo, o replay e os protocolos só usam o que foi gravado em tempo real.
    """

    __tablename__ = "match_events_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    minute: Mapped[int] = mapped_column(SmallInteger)
    extra: Mapped[int] = mapped_column(SmallInteger, default=0)
    side: Mapped[str] = mapped_column(String(4))  # home | away
    type: Mapped[str] = mapped_column(String(12))  # Goal | Card | subst | Var
    detail: Mapped[str] = mapped_column(String(60), default="")
    player: Mapped[str] = mapped_column(String(120), default="")


class WhatsappSent(Base):
    """Mensagens já enviadas ao WhatsApp do usuário (aviso pessoal, 26/12/2026): uma linha por aviso, pela chave do
    que foi avisado (ex.: "alert:308", "alert_result:308", "journal:2026-12-26T14:50"). Garante que nada sai duas vezes,
    mesmo com o coletor reiniciado. O texto da mensagem não é guardado; o id dela no WhatsApp sim (27/12/2026), para
    editar a entrada ao vivo com o resultado ou responder citando a entrada."""

    __tablename__ = "whatsapp_sent"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool] = mapped_column(Boolean)
    detail: Mapped[str] = mapped_column(String(80), default="")
    message_id: Mapped[str | None] = mapped_column(String(64))
