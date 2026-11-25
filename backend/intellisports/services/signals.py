"""Sinais do Modo Aprovação: só componentes **aprovados** no Avaliador geram sinais (regra 6).

Um componente é um teste pré-registrado (estratégia ou modelo) cujo resultado oficial tem veredito "aprovado".
Controles nunca geram sinais. Hoje nenhum componente foi aprovado (Fase 4: Elo, Dixon-Coles e o contexto da tabela
foram reprovados), então a fila fica vazia, e isso é o sistema funcionando, não um defeito.

Geração, para cada componente:
1. o modelo aprende com todos os jogos já disputados das ligas dele, em ordem de horário (só `update`, nada do futuro);
2. para cada jogo dos próximos dias com foto de odds recente, o modelo prevê com o que se sabe agora
   (`MatchInfo` com a foto como odd de decisão) e a mesma regra de apostas do pré-registro decide;
3. cada decisão vira um sinal pendente, com a justificativa em português. O tamanho e o veto ficam com o Agente de
   Risco na hora da aprovação, com a odd daquele momento.

Aprovar re-precifica pela foto mais recente: se a odd caiu, o valor calculado não vale mais e o sinal é vetado (gere
de novo com as odds novas). Se a odd subiu ou ficou igual, o valor só melhora.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from intellisports.evaluation import dataset
from intellisports.evaluation.config import TrialConfig, build_model
from intellisports.evaluation.dataset import MatchInfo
from intellisports.evaluation.engine import Model
from intellisports.evaluation.staking import decide
from intellisports.evaluation.trials import official_run
from intellisports.models import ComponentStatus, Match, Signal, Team, Trial, User, as_utc
from intellisports.risk_limits import MAX_ODDS_AGE_MINUTES
from intellisports.services import notifications, paper_betting, risk
from intellisports.services.leagues import ALL_LEAGUES, LEAGUES, seasons_for
from intellisports.services.odds_math import fair_probabilities
from intellisports.services.the_odds_api import latest_book

HORIZON = timedelta(days=7)
SELECTION_NAMES = {
    "home": "mandante",
    "draw": "empate",
    "away": "visitante",
    "over": "mais gols",
    "under": "menos gols",
}
MARKET_NAMES = {"1x2": "1X2", "ou": "mais/menos", "ah": "handicap asiático"}


@dataclass
class GenerateSummary:
    components: int = 0
    matches: int = 0
    created: int = 0
    notes: list[str] = field(default_factory=list)


def approved_components(
    db: Session, user_id: uuid.UUID, include_disabled: bool = False
) -> list[tuple[Trial, TrialConfig]]:
    """Testes com resultado oficial "aprovado". Os desligados pelo monitor de drift ficam de fora, salvo pedido."""
    result = []
    for trial in db.scalars(select(Trial).where(Trial.user_id == user_id, Trial.counts_in_n)):
        if not include_disabled:
            status = db.get(ComponentStatus, trial.id)
            if status is not None and status.status == "disabled":
                continue
        run = official_run(db, trial.id)
        if run is None or ((run.report or {}).get("verdict") or {}).get("status") != "aprovado":
            continue
        try:
            result.append((trial, TrialConfig.model_validate(trial.config)))
        except ValueError:
            continue
    return result


def expire(db: Session, user_id: uuid.UUID, now: datetime) -> None:
    """Sinais pendentes de jogos que já começaram expiram (só apostas pré-jogo)."""
    pending = db.execute(
        select(Signal, Match.kickoff_utc)
        .join(Match, Match.id == Signal.match_id)
        .where(Signal.user_id == user_id, Signal.status == "pending")
    ).all()
    changed = False
    for signal, kickoff in pending:
        if as_utc(kickoff) <= now:
            signal.status, signal.decided_at = "expired", now
            changed = True
    if changed:
        db.commit()


def _selection_label(market: str, line: float, selection: str) -> str:
    if market == "ou":
        return f"{'mais' if selection == 'over' else 'menos'} de {line:g} gols".replace(".", ",")
    if market == "ah":
        handicap = line if selection == "home" else -line
        return f"{SELECTION_NAMES[selection]} {handicap:+g}".replace(".", ",")
    return SELECTION_NAMES[selection]


def explain(
    model_name: str,
    info: MatchInfo,
    market: str,
    line: float,
    selection: str,
    odd: float,
    model_probability: float | None,
    market_probability: float | None,
    expected_profit: float,
) -> str:
    parts = [
        f"{model_name} aposta em {_selection_label(market, line, selection)} ({MARKET_NAMES[market]}) em "
        f"{info.home} × {info.away}, à odd {risk.odd_text(odd)} (média das casas)."
    ]
    if model_probability is not None and market_probability is not None:
        parts.append(
            f"O modelo estima {risk.pct(model_probability)} de chance; o mercado, sem a margem, "
            f"{risk.pct(market_probability)}."
        )
    parts.append(
        f"Lucro esperado pelo modelo: {risk.pct(expected_profit)} por real apostado. É uma estimativa: o modelo "
        "passou no Avaliador, mas cada aposta isolada ainda tem muita variância."
    )
    return " ".join(parts)


def _upcoming(db: Session, leagues: list[str], now: datetime) -> list[tuple[Match, str, str]]:
    home, away = aliased(Team), aliased(Team)
    return [
        (m, h, a)
        for m, h, a in db.execute(
            select(Match, home.name, away.name)
            .join(home, home.id == Match.home_team_id)
            .join(away, away.id == Match.away_team_id)
            .where(
                Match.league.in_(leagues),
                Match.status == "scheduled",
                Match.kickoff_utc > now,
                Match.kickoff_utc <= now + HORIZON,
            )
            .order_by(Match.kickoff_utc)
        ).all()
    ]


def _rounds(db: Session, match: Match) -> tuple[int, int]:
    rows = [
        (m.id, m.league, m.season, as_utc(m.kickoff_utc), m.home_team_id, m.away_team_id)
        for m in db.scalars(select(Match).where(Match.league == match.league, Match.season == match.season))
    ]
    return dataset.season_rounds(rows).get(match.id, (1, 38))


def _market_probability(
    book: dict[tuple[str, str, float], dict[str, float]], market: str, line: float, selection: str
) -> float | None:
    prices = book.get(("pinnacle", market, line)) or book.get(("market_avg", market, line))
    if not prices or selection not in prices:
        return None
    names = list(prices)
    return dict(zip(names, fair_probabilities([prices[n] for n in names]), strict=True))[selection]


def generate(
    db: Session,
    user: User,
    now: datetime,
    build: Callable[..., Model] = build_model,
) -> GenerateSummary:
    summary = GenerateSummary()
    components = approved_components(db, user.id)
    summary.components = len(components)
    if not components:
        summary.notes.append(
            "Nenhum componente aprovado no Avaliador: sem sinais. É a regra 6 funcionando: o que não provou valor "
            "fora da amostra e depois da margem fica desligado."
        )
        return summary
    bankroll = paper_betting.get_bankroll(db, user.id)
    current_balance = paper_betting.balance(db, bankroll)
    for trial, config in components:
        leagues = [league for league in config.leagues if league in LEAGUES]
        if not leagues:
            summary.notes.append(f"{trial.name}: aprovado só em ligas de pesquisa, sem calendário ao vivo.")
            continue
        upcoming = _upcoming(db, leagues, now)
        fresh = []
        for match, home_name, away_name in upcoming:
            snapshot = latest_book(db, match.id)
            if snapshot and now - snapshot[0] <= timedelta(minutes=MAX_ODDS_AGE_MINUTES):
                fresh.append((match, home_name, away_name, snapshot))
        if not fresh:
            summary.notes.append(f"{trial.name}: nenhum jogo dos próximos dias com foto de odds recente.")
            continue
        model = build(config.model, config.devig_method)
        seasons = sorted({s for league in leagues for s in seasons_for(ALL_LEAGUES[league])})
        for past in dataset.load(db, leagues, seasons, ("market_avg", "pinnacle"), ("1x2", "ou", "ah")):
            if past.info.kickoff_utc < now:
                model.update(past.result)
        betting = config.betting_config()
        for match, home_name, away_name, (captured_at, book) in fresh:
            round_no, total = _rounds(db, match)
            info = MatchInfo(
                id=match.id,
                league=match.league,
                season=match.season,
                kickoff_utc=as_utc(match.kickoff_utc),
                decision_utc=now,
                home_team_id=match.home_team_id,
                away_team_id=match.away_team_id,
                home=home_name,
                away=away_name,
                round=round_no,
                rounds_total=total,
                pre_closing=book,
            )
            summary.matches += 1
            forecast = model.predict(info)
            for d in decide(betting, info, forecast, current_balance, bankroll.initial):
                exists = db.scalar(
                    select(Signal).where(
                        Signal.user_id == user.id,
                        Signal.trial_id == trial.id,
                        Signal.match_id == match.id,
                        Signal.market == d.market,
                    )
                )
                if exists is not None or d.expected_profit is None:
                    continue
                market_probability = _market_probability(book, d.market, d.line, d.selection)
                db.add(
                    Signal(
                        user_id=user.id,
                        trial_id=trial.id,
                        match_id=match.id,
                        created_at=now,
                        market=d.market,
                        line=d.line,
                        selection=d.selection,
                        odd=d.odd,
                        price_source=betting.price_source,
                        odds_captured_at=captured_at,
                        model_probability=d.model_probability,
                        market_probability=market_probability,
                        expected_profit=d.expected_profit,
                        explanation=explain(
                            trial.name,
                            info,
                            d.market,
                            d.line,
                            d.selection,
                            d.odd,
                            d.model_probability,
                            market_probability,
                            d.expected_profit,
                        ),
                        status="pending",
                        veto_reasons=[],
                    )
                )
                summary.created += 1
    if summary.created:
        notifications.notify(
            db,
            user.id,
            "signal",
            f"{summary.created} sinal(is) novo(s)",
            "Componentes aprovados no Avaliador viram valor. Aprove ou rejeite antes do jogo.",
            "/apostas",
            now,
        )
    db.commit()
    return summary


def approve(db: Session, user: User, signal: Signal, now: datetime, betting_mode: str) -> Any:
    """Aprova o sinal: re-precifica pela foto atual e passa pelo Agente de Risco. Devolve a aposta registrada."""
    if signal.status != "pending":
        raise paper_betting.BettingError("not_pending", "Este sinal já foi decidido ou expirou.")
    request = paper_betting.BetRequest(signal.match_id, signal.market, signal.line, signal.selection)
    odd, _, _ = paper_betting.current_price(db, request)
    if odd + 1e-9 < signal.odd:
        reason = (
            f"A odd caiu de {risk.odd_text(signal.odd)} para {risk.odd_text(odd)}: o valor calculado não vale mais. "
            "Gere os sinais de novo com as odds atuais."
        )
        signal.status, signal.decided_at, signal.veto_reasons = "vetoed", now, [reason]
        paper_betting.log_event(db, user.id, "veto", reason, now)
        db.commit()
        raise paper_betting.BettingError("odds_dropped", reason)
    try:
        bet = paper_betting.place(
            db,
            user,
            request,
            now,
            betting_mode,
            origin="signal",
            signal_id=signal.id,
            # Com a odd igual ou maior, o lucro esperado do sinal é um piso conservador.
            expected_profit=signal.expected_profit,
        )
    except paper_betting.BetVetoedError as vetoed:
        signal.status, signal.decided_at, signal.veto_reasons = "vetoed", now, vetoed.decision.reasons
        db.commit()
        raise
    signal.status, signal.decided_at = "approved", now
    db.commit()
    return bet


def reject(db: Session, signal: Signal, now: datetime) -> None:
    if signal.status != "pending":
        raise paper_betting.BettingError("not_pending", "Este sinal já foi decidido ou expirou.")
    signal.status, signal.decided_at = "rejected", now
    db.commit()
