"""Walk-forward sem vazamento: uma linha do tempo de eventos.

Cada jogo gera dois eventos:
1. **decidir**, no momento da coleta da odd de pré-fechamento (`MatchInfo.decision_utc`): o modelo prevê só com
   `MatchInfo` e a regra de apostas decide com a banca daquele momento;
2. **revelar**, 2h15 depois do apito: as apostas são liquidadas e o modelo recebe o `MatchResult` (`update`).

Os eventos são processados em ordem de horário. Num empate de horário, revelar vem antes de decidir (o resultado
já existe naquele instante). Assim, por construção, nenhum modelo vê um placar que ainda não aconteceu. As
temporadas de aquecimento passam pelo modelo (ele aprende), mas não geram apostas nem entram nas métricas.
"""

import heapq
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from intellisports.evaluation.dataset import EvalMatch, MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast
from intellisports.evaluation.settlement import profit
from intellisports.evaluation.staking import BetDecision, BettingConfig, decide

REVEAL_AFTER_KICKOFF = timedelta(hours=2, minutes=15)
INITIAL_BANKROLL = 1000.0  # banca fictícia, em unidades


class Model(Protocol):
    def predict(self, match: MatchInfo) -> Forecast | None: ...

    def update(self, result: MatchResult) -> None: ...


@dataclass
class Bet:
    match: EvalMatch
    decision: BetDecision
    bankroll_before: float
    profit: float = 0.0
    settled_utc: datetime | None = None


@dataclass
class EngineResult:
    predictions: list[tuple[EvalMatch, Forecast | None]] = field(default_factory=list)
    bets: list[Bet] = field(default_factory=list)
    bankroll: list[tuple[datetime, float]] = field(default_factory=list)
    final_bankroll: float = INITIAL_BANKROLL
    # Banca quebrada: o saldo não cobre mais uma aposta do tamanho mínimo. A partir daí, nenhuma aposta nova.
    ruined_at: datetime | None = None
    skipped_for_funds: int = 0  # apostas que não couberam no saldo livre (dinheiro já preso em apostas abertas)


def run(
    matches: list[EvalMatch],
    model: Model,
    betting: BettingConfig,
    evaluation_seasons: Iterable[str],
    initial_bankroll: float = INITIAL_BANKROLL,
) -> EngineResult:
    evaluated = set(evaluation_seasons)
    events: list[tuple[datetime, int, int]] = []
    for index, match in enumerate(matches):
        # Com preço de fechamento, a decisão é no apito (1 minuto antes): é quando esse preço existe.
        decide_at = (
            match.info.kickoff_utc - timedelta(minutes=1)
            if betting.price_phase == "closing"
            else match.info.decision_utc
        )
        events.append((decide_at, 1, index))  # 1 = decidir
        events.append((match.info.kickoff_utc + REVEAL_AFTER_KICKOFF, 0, index))  # 0 = revelar (vem antes no empate)
    heapq.heapify(events)

    result = EngineResult(final_bankroll=initial_bankroll)
    bankroll = initial_bankroll
    at_risk = 0.0
    minimum_stake = betting.limits.stake_fraction * initial_bankroll
    open_bets: dict[int, list[Bet]] = {}
    while events:
        moment, kind, index = heapq.heappop(events)
        match = matches[index]
        if kind == 1:
            forecast = model.predict(match.info)
            if match.info.season not in evaluated:
                continue
            result.predictions.append((match, forecast))
            if result.ruined_at is not None:
                continue
            bets = []
            for decision in decide(betting, match.info, forecast, bankroll, initial_bankroll, match.closing):
                if decision.stake > bankroll - at_risk:
                    result.skipped_for_funds += 1  # não se aposta dinheiro que não se tem
                    continue
                at_risk += decision.stake
                bets.append(Bet(match, decision, bankroll))
            if bets:
                open_bets[index] = bets
        else:
            for bet in open_bets.pop(index, []):
                d = bet.decision
                bet.profit = d.stake * profit(
                    d.market, d.line, d.selection, d.odd, match.result.home_goals, match.result.away_goals
                )
                bet.settled_utc = moment
                bankroll += bet.profit
                at_risk -= d.stake
                result.bets.append(bet)
                result.bankroll.append((moment, bankroll))
            if result.ruined_at is None and bankroll < minimum_stake:
                result.ruined_at = moment
            model.update(match.result)
    result.final_bankroll = bankroll
    return result
