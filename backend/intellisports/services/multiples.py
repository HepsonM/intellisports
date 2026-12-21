"""Múltiplas pré-live de valor (gols, vitória, escanteios): 2 ou 3 jogos próximos no horário, odd acima da justa.

Pedido do usuário em 28/11/2026: múltiplas de 2 ou 3 jogos, próximos no horário, em que "o que importa é ter odds
justas de valor". Não existe múltipla segura, e a margem da casa se multiplica (~5% por perna vira ~15% na múltipla):
por isso cada perna precisa de valor pelo modelo e a múltipla precisa pagar bem acima da odd justa (1 ÷ chance
combinada do modelo). O valor é a opinião do modelo; o registro mede se ele se confirma. Estudo: fora da banca, do
Agente de Risco e do N; sem notificação (regra 5: nada que empurre a apostar).

Regra v1 (fixa no código desde as primeiras múltiplas registradas):
- pernas de jogos diferentes, com apito dentro de 3 h a partir do primeiro;
- gols: mais ou menos de 1,5, 2,5 ou 3,5 no jogo; vitória: mandante ou visitante (1x2); escanteios: mais ou menos de
  X,5 no jogo;
- cada perna: chance do modelo (com a correção de calibração em vigor) de 55%+, pelo menos 3 pontos acima da casa sem
  margem e odd 1,25–2,30; uma perna por jogo (a de maior valor esperado);
- múltipla: valor esperado pelo modelo (chance combinada × odd total − 1) de +10% ou mais e odd total 1,60–8,00; entre
  as que passam, a de maior chance combinada (2 ou 3 jogos);
- congelada 70 min antes do primeiro apito, na foto antecipada de odds; antes disso, só prévia;
- perde quando uma perna perde; ganha quando todas ganham; perna anulada (jogo cancelado, prorrogação) sai da conta.

Desde 30/11/2026: chances com a calibração v2 (encolhidas na direção da casa) e só escanteios (gols e vitória usam o
modelo de gols reprovado).

Múltipla "Time marca" (pedido do usuário em 11/12/2026; soma 1 no N, registro `multiple_team_scores_v1`). Não usa
modelo: a ideia é que o time que marcou em quase todos os jogos recentes "sempre marca". Regra fixa:
- perna: time que marcou em 9 ou 10 dos últimos 10 jogos no mesmo mando (só jogos antes do apito), "mais de 0,5 gols
  do time" com odd 1,20–2,30 na casa de referência (Pinnacle, Bet365, Betano, 1xBet, nessa ordem, com os dois lados);
  uma perna por jogo (a de maior chance da casa sem margem);
- múltipla: 2 ou 3 jogos com apito dentro de 1 h a partir do primeiro (mesmo horário ou próximos), odd total
  2,00–8,00; entre as que passam, a de maior chance combinada da casa sem margem;
- 1 unidade fixa, sem progressão (regra 5); congelada 70 min antes do primeiro apito, como as outras;
- avaliação: acerto contra a chance combinada da casa sem margem, e lucro (critério no registro).
A análise de 11/12/2026 no histórico (2019/20–2022/23) não achou vantagem para quem marcou 9 ou 10 de 10: o mercado
já precifica. O registro mede daqui para frente, com odds reais.

Múltipla "Gols no jogo" (pedido do usuário em 20/12/2026; soma 1 no N, registro `multiple_over15_v1`), no mesmo
formato da "Time marca", sem modelo, "com a mesma régua" em todas as pernas:
- perna: "mais de 1,5" ou "mais de 0,5 gols no jogo" quando a média das frequências dessa linha é de 80%+ (mandante
  nos últimos 10 jogos em casa e visitante nos últimos 10 fora, só jogos antes do apito) e a odd fica em 1,15–1,40 na
  casa de referência (Pinnacle, Bet365, Betano, 1xBet, nessa ordem, com os dois lados); uma perna por jogo (a de
  maior chance da casa sem margem);
- múltipla: 2 ou 3 jogos com apito dentro de 1 h, odd total 2,00–3,00; a de maior chance combinada da casa sem margem;
- 1 unidade fixa, congelada 70 min antes do primeiro apito.
A análise do mesmo dia (`explore_high_chance_overs_v1`) não achou vantagem: as pernas acertam o que a casa prevê.

Múltipla de valor (pedido do usuário em 21/12/2026; soma 1 no N, registro `multiple_value_v1`): a versão do método
do usuário ("pequenas múltiplas para somar odd 2") em que as pernas não são escolhidas por frequência, e sim pelo
valor contra a casa sem margem. A múltipla só multiplica a vantagem ou a margem de cada perna:
- perna: uma entrada do Diário do sistema (a regra dele em vigor: +5 pts sobre a casa sem margem, odd 1,40–5,00, uma
  por família por jogo, calibração v2), já congelada (70 min antes do apito), de jogo que ainda não começou;
- múltipla: 2 pernas de jogos diferentes, odd total até 3,00; entre as possíveis, a de maior chance combinada pela
  calibração; cada jogo em uma múltipla só; jogos com apito depois do registro;
- liquidação como a casa: perna de handicap com meia vitória ou meia derrota entra pelo fator (1 + lucro da perna).
"""

import itertools
import math
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.models import (
    LiveSnapshot,
    Match,
    MultipleEntry,
    PreliveJournalEntry,
    PrematchOdds,
    ProtocolRegistration,
    Team,
    as_utc,
)
from intellisports.services import calibration, frequencies, grid_lines, lines, prelive_journal

FAMILIES = {
    "goals": "Múltipla de gols",
    "wins": "Múltipla de vitória",
    "corners": "Múltipla de escanteios",
    "team_scores": "Múltipla time marca",
    "over15": "Múltipla gols no jogo (+0,5 / +1,5)",
    "over25": "Múltipla mais de 2,5 gols",
    "value": "Múltipla de valor (Diário)",
}
# Gols e vitória usam o modelo de gols por time, reprovado no histórico: sem múltiplas novas desde 30/11/2026 (as
# registradas continuam na avaliação). Volta quando um modelo de gols passar no Avaliador.
ACTIVE = ("corners", "team_scores", "over15", "over25", "value")
TEAM_SCORES_KEY = "multiple_team_scores_v1"
TEAM_MIN_SCORED = 9  # de 10 jogos no mesmo mando
TEAM_LEG_ODDS = (1.20, 2.30)
TEAM_TOTAL_ODDS = (2.00, 8.00)
TEAM_WINDOW = timedelta(hours=1)
TEAM_TARGET = 100
TEAM_DEADLINE = "2027-05-31"
TEAM_PROTOCOL: dict[str, Any] = {
    "key": TEAM_SCORES_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Múltipla time marca (mais de 0,5 gols do time)",
    "hypothesis": (
        "Times que marcaram em 9 ou 10 dos últimos 10 jogos no mesmo mando marcam mais do que a casa sem margem "
        "prevê; a múltipla de 2 ou 3 deles ganha mais do que a chance combinada da casa e dá lucro."
    ),
    "rule": (
        "Perna: 9+ de 10 no mesmo mando, mais de 0,5 gols do time, odd 1,20–2,30 (Pinnacle, Bet365, Betano, 1xBet, "
        "nessa ordem); uma por jogo. Múltipla: 2 ou 3 jogos com apito dentro de 1 h, odd total 2,00–8,00, a de maior "
        "chance combinada da casa sem margem; congelada 70 min antes do primeiro apito; jogos depois do registro."
    ),
    "stake": "1 unidade fixa por múltipla, sem progressão (regra 5).",
    "criterion": (
        f"Com {TEAM_TARGET} múltiplas liquidadas: lucro médio > 0 com teste t unilateral p < 0,05 e acerto acima da "
        "chance combinada da casa sem margem."
    ),
    "stop_rule": f"{TEAM_TARGET} múltiplas liquidadas; sem isso até {TEAM_DEADLINE}, inconclusivo.",
    "visibility": "Resultado de cada múltipla visível, como as outras múltiplas (decisão do usuário, 11/12/2026).",
    "deadline": TEAM_DEADLINE,
}
# A exploração do analista no histórico (11/12/2026) também é tentativa (regra 7): fica registrada, já concluída.
TEAM_EXPLORATION_KEY = "explore_team_scores_hist_v1"
TEAM_EXPLORATION: dict[str, Any] = {
    "key": TEAM_EXPLORATION_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Exploração: time que sempre marca, no histórico",
    "hypothesis": "Marcar em k dos últimos 10 jogos no mesmo mando acrescenta à chance de marcar que o mercado dá.",
    "rule": (
        "45.576 casos (time × jogo), 2019/20–2022/23, chance do mercado por duas Poisson ajustadas ao 1X2 e ao mais/"
        "menos 2,5 de fechamento da Pinnacle sem margem; temporadas reservadas intocadas."
    ),
    "criterion": "Descritivo: a diferença real − mercado cresce com k?",
    "deadline": "2026-12-11",
}
TEAM_EXPLORATION_RESULT = {
    "verdict": "rejected",
    "summary": (
        "Não cresce: 0–5 de 10 +1,8 pts; 6–7 +1,4; 8 +0,7; 9 +1,1; 10 de 10 +0,7 (80,3% previstos, 80,9% reais). A "
        "sobra comum de ~1 pt vem do método; o mercado já precifica quem sempre marca."
    ),
}
OVER15_KEY = "multiple_over15_v1"
OVER15_MIN_RATE = 0.80  # média das frequências do mandante (em casa) e do visitante (fora)
OVER15_LEG_ODDS = (1.15, 1.40)
OVER15_TOTAL_ODDS = (2.00, 3.00)
OVER15_PROTOCOL: dict[str, Any] = {
    "key": OVER15_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Múltipla gols no jogo: mais de 0,5 ou 1,5 (média do histórico 80%+)",
    "hypothesis": (
        "Jogos em que a média das frequências de mais de 0,5 ou 1,5 gols (mandante nos últimos 10 em casa, visitante "
        "nos últimos 10 fora) é de 80%+ passam dessa linha mais do que a casa sem margem prevê; a múltipla de 2 ou 3 "
        "deles ganha mais do que a chance combinada da casa e dá lucro."
    ),
    "rule": (
        "Perna: mais de 0,5 ou 1,5 gols no jogo com média das frequências dessa linha 80%+ e odd 1,15–1,40 (Pinnacle, "
        "Bet365, Betano, 1xBet, nessa ordem); uma por jogo, a de maior chance da casa sem margem. Múltipla: 2 ou 3 "
        "jogos com apito dentro de 1 h, odd total 2,00–3,00, a de maior chance combinada da casa sem margem; "
        "congelada 70 min antes do primeiro apito; jogos depois do registro."
    ),
    "stake": "1 unidade fixa por múltipla, sem progressão (regra 5).",
    "criterion": (
        f"Com {TEAM_TARGET} múltiplas liquidadas: lucro médio > 0 com teste t unilateral p < 0,05 e acerto acima da "
        "chance combinada da casa sem margem."
    ),
    "stop_rule": f"{TEAM_TARGET} múltiplas liquidadas; sem isso até {TEAM_DEADLINE}, inconclusivo.",
    "visibility": "Resultado de cada múltipla visível, como as outras múltiplas.",
    "note": (
        "A análise de 20/12/2026 (explore_high_chance_overs_v1) não achou vantagem: com odd 1,15–1,40 as pernas "
        "acertam 77–82%, o que a casa já prevê; registrada a pedido do usuário para medir daqui para frente."
    ),
    "deadline": TEAM_DEADLINE,
}
# Mais de 2,5 gols com a mesma régua (pedido do usuário em 20/12/2026, depois do registro da over15): família própria,
# para não mudar a regra já registrada; soma 1 no N. Com odd 1,15–1,40 a perna é rara (jogos de muitos gols).
OVER25_KEY = "multiple_over25_v1"
OVER25_PROTOCOL: dict[str, Any] = {
    **OVER15_PROTOCOL,
    "key": OVER25_KEY,
    "name": "Múltipla mais de 2,5 gols (média do histórico 80%+)",
    "hypothesis": (
        "Jogos em que a média das frequências de mais de 2,5 gols (mandante nos últimos 10 em casa, visitante nos "
        "últimos 10 fora) é de 80%+ passam de 2,5 gols mais do que a casa sem margem prevê; a múltipla de 2 ou 3 deles "
        "ganha mais do que a chance combinada da casa e dá lucro."
    ),
    "rule": (
        "Perna: mais de 2,5 gols no jogo com média das frequências 80%+ e odd 1,15–1,40 (Pinnacle, Bet365, Betano, "
        "1xBet, nessa ordem); uma por jogo. Múltipla: 2 ou 3 jogos com apito dentro de 1 h, odd total 2,00–3,00, a de "
        "maior chance combinada da casa sem margem; congelada 70 min antes do primeiro apito; jogos depois do registro."
    ),
    "note": (
        "Mesma régua da múltipla gols no jogo (multiple_over15_v1). A análise de 20/12/2026 achou pouquíssimas "
        "pernas de mais de 2,5 com odd 1,15–1,40 e nenhuma vantagem nas linhas baixas."
    ),
}
# v2 (pedido do usuário no mesmo dia, antes de qualquer múltipla do v1): "odd baixa não é resultado garantido";
# sem limite de odd na perna nem na múltipla (2 ou 3 jogos, a de maior chance combinada). O v1 fica encerrado sem
# entradas; o v2 soma 1 no N.
OVER25_V2_KEY = "multiple_over25_v2"
OVER25_V2_PROTOCOL: dict[str, Any] = {
    **OVER25_PROTOCOL,
    "key": OVER25_V2_KEY,
    "version": 2,
    "name": "Múltipla mais de 2,5 gols, sem limite de odd (média do histórico 65%+)",
    "hypothesis": (
        "Jogos em que a média das frequências de mais de 2,5 gols (mandante nos últimos 10 em casa, visitante nos "
        "últimos 10 fora) é de 65%+ passam de 2,5 gols mais do que a casa sem margem prevê; a múltipla de 2 ou 3 deles "
        "ganha mais do que a chance combinada da casa e dá lucro."
    ),
    "rule": (
        "Perna: mais de 2,5 gols no jogo com média das frequências 65%+, qualquer odd (Pinnacle, Bet365, Betano, "
        "1xBet, nessa ordem); uma por jogo. Múltipla: 2 ou 3 jogos com apito dentro de 1 h, sem limite de odd "
        "total, a de maior chance combinada da casa sem margem; congelada 70 min antes do primeiro apito; jogos "
        "depois do registro."
    ),
    "note": "Substitui o v1 (multiple_over25_v1, odd 1,15–1,40 e total 2,00–3,00), encerrado sem nenhuma múltipla.",
}
VALUE_KEY = "multiple_value_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
VALUE_MAX_ODD = 3.00
VALUE_PROTOCOL: dict[str, Any] = {
    "key": VALUE_KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "Múltipla de valor: duplas com pernas do Diário do sistema",
    "hypothesis": (
        "Duplas pequenas (odd total até 3,00) montadas só com pernas que o Diário do sistema marca com valor contra a "
        "casa sem margem ganham mais do que a chance combinada da casa prevê e dão lucro. A múltipla multiplica a "
        "vantagem de cada perna, se houver; montada por frequência, só multiplica a margem."
    ),
    "rule": (
        "Perna: entrada do Diário do sistema (a regra dele em vigor: +5 pts sobre a casa sem margem, odd 1,40–5,00, "
        "uma por família por jogo, calibração v2), já congelada 70 min antes do apito, de jogo que ainda não começou. "
        f"Múltipla: 2 pernas de jogos diferentes, odd total até {VALUE_MAX_ODD:.2f}".replace(".", ",")
        + ", a de maior chance combinada pela calibração; cada jogo em uma múltipla só; jogos com apito depois do "
        "registro. Liquidação como a casa (meia vitória ou meia derrota no handicap entra pelo fator da perna)."
    ),
    "stake": "1 unidade fixa por múltipla, sem progressão (regra 5).",
    "criterion": (
        f"Com {TEAM_TARGET} múltiplas liquidadas: lucro médio > 0 com teste t unilateral p < 0,05 e acerto acima da "
        "chance combinada da casa sem margem."
    ),
    "stop_rule": f"{TEAM_TARGET} múltiplas liquidadas; sem isso até 31/05/2027, inconclusivo.",
    "visibility": "Resultado de cada múltipla visível, como as outras múltiplas.",
    "note": (
        "Não é independente do Diário nem do estudo do Diário de cartões (journal_cards_v1): as pernas são as mesmas "
        "entradas. Se a revisão semanal cortar uma família do Diário, ela deixa de dar pernas (a perna é o que o "
        "Diário anotar). A revisão não corta nem ajusta esta múltipla enquanto ela corre."
    ),
    "deadline": TEAM_DEADLINE,
}
NO_LIMIT = (1.01, 1000.0)
LEG_ODDS_OF = {"over15": OVER15_LEG_ODDS, "over25": NO_LIMIT}
MIN_RATE_OF = {"over15": OVER15_MIN_RATE, "over25": 0.65}  # média dos dois clubes (pedido do usuário)
TOTAL_ODDS_OF = {"over15": OVER15_TOTAL_ODDS, "over25": NO_LIMIT}
MIN_LEG_PROB = 0.55
MIN_LEG_EDGE = 0.03  # modelo − casa sem margem, em cada perna
LEG_ODDS = (1.25, 2.30)
TOTAL_ODDS = (1.60, 8.00)
MIN_VALUE = 0.10  # chance combinada × odd total − 1
WINDOW = timedelta(hours=3)
HORIZON = timedelta(hours=24)
FREEZE_BEFORE = timedelta(minutes=70)
SETTLE_AFTER = timedelta(hours=3)
SETTLE_AFTER_FINAL = timedelta(minutes=15)
GIVE_UP_AFTER = timedelta(days=7)
SOURCE = "api_football_early"


def _leg_options(
    db: Session, match: Match, family: str, table: dict[str, calibration.Correction]
) -> list[dict[str, Any]]:
    keys: tuple[str, ...] = ("corners",) if family == "corners" else ()
    found = prelive_journal.candidates(db, match.id, SOURCE, keys=keys)
    market = {"goals": "goals_ou", "wins": "goals_1x2", "corners": "corners"}[family]
    if market not in found:
        return []
    book, raw = found[market]
    out = []
    for p in calibration.correct(market, raw, table):
        if family == "goals" and p["line"] not in (1.5, 2.5, 3.5):
            continue
        if family == "wins" and p["side"] not in ("home", "away"):
            continue
        if family == "corners" and float(p["line"]) % 1 != 0.5:
            continue
        odd = p["odd"]
        if odd is None or not (LEG_ODDS[0] <= odd <= LEG_ODDS[1]):
            continue
        if p["model"] < MIN_LEG_PROB or p["model"] - p["market_prob"] < MIN_LEG_EDGE:
            continue
        out.append(
            {
                "match_id": match.id,
                "kickoff": as_utc(match.kickoff_utc).isoformat(),
                "market": market,
                "line": p["line"],
                "side": p["side"],
                "selection_label": p["selection_label"],
                "odd": float(odd),
                "model": float(p["model"]),
                "market_prob": float(p["market_prob"]),
                "book": book,
            }
        )
    return out


REGISTRATION_KEY = {"team_scores": TEAM_SCORES_KEY, "over15": OVER15_KEY, "over25": OVER25_V2_KEY, "value": VALUE_KEY}
OVER_LINES = {"over15": (0.5, 1.5), "over25": (2.5,)}


def _registered_at(db: Session, family: str) -> datetime | None:
    reg = db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == REGISTRATION_KEY[family]))
    return as_utc(reg.registered_at) if reg is not None else None


def _over_rate(db: Session, match: Match, before: datetime, line: float) -> float | None:
    """Média das frequências de mais de `line` gols: mandante nos últimos 10 em casa, visitante nos últimos 10 fora."""
    rates = []
    for team_id, home in ((match.home_team_id, True), (match.away_team_id, False)):
        games = frequencies._recent(db, team_id, home, before)
        if len(games) < frequencies.GAMES_PER_SIDE:
            return None
        rates.append(sum(1 for g in games if int(g.home_goals or 0) + int(g.away_goals or 0) > line) / len(games))
    return sum(rates) / len(rates)


def _over15_leg_options(
    db: Session,
    match: Match,
    lines_: tuple[float, ...] = (0.5, 1.5),
    odds: tuple[float, float] = OVER15_LEG_ODDS,
    min_rate: float = OVER15_MIN_RATE,
) -> list[dict[str, Any]]:
    """Pernas "mais de X gols no jogo" (por padrão 0,5 e 1,5) com média do histórico 80%+ e odd 1,15–1,40."""
    row = db.get(PrematchOdds, (match.id, SOURCE))
    if row is None:
        return []
    books = (row.prices or {}).get("goals_ou_books") or {}
    kickoff = as_utc(match.kickoff_utc)
    out = []
    for line in lines_:
        label = f"{line:g}"
        book = next(
            (b for b in lines.BOOK_ORDER if (books.get(b) or {}).get(label, {}).keys() >= {"over", "under"}), None
        )
        if book is None:
            continue
        over, under = float(books[book][label]["over"]), float(books[book][label]["under"])
        if not (odds[0] <= over <= odds[1]) or under <= 1:
            continue
        rate = _over_rate(db, match, kickoff, line)
        if rate is None or rate < min_rate - 1e-9:
            continue
        fair = (1 / over) / (1 / over + 1 / under)
        out.append(
            {
                "match_id": match.id,
                "kickoff": kickoff.isoformat(),
                "market": "goals_ou",
                "line": line,
                "side": "over",
                "selection_label": f"Mais de {label.replace('.', ',')} gols",
                "odd": over,
                "model": fair,  # sem modelo: a chance de referência é a da casa sem margem
                "market_prob": fair,
                "history_rate": round(rate, 3),
                "book": book,
            }
        )
    return out


def _team_scored(db: Session, team_id: int, home: bool, before: datetime) -> int | None:
    """Em quantos dos últimos 10 jogos no mesmo mando o time marcou (None sem 10 jogos)."""
    games = frequencies._recent(db, team_id, home, before)
    if len(games) < frequencies.GAMES_PER_SIDE:
        return None
    return sum(1 for g in games if int((g.home_goals if home else g.away_goals) or 0) > 0)


def _team_leg_options(db: Session, match: Match) -> list[dict[str, Any]]:
    """Pernas "mais de 0,5 gols do time" para o mandante e o visitante que marcaram em 9+ dos últimos 10."""
    row = db.get(PrematchOdds, (match.id, SOURCE))
    if row is None:
        return []
    kickoff = as_utc(match.kickoff_utc)
    out = []
    for side, team_id, key in (
        ("home", match.home_team_id, "home_goals"),
        ("away", match.away_team_id, "away_goals"),
    ):
        books = (row.prices or {}).get(lines.MARKETS[key].book_key) or {}
        book = next(
            (b for b in lines.BOOK_ORDER if (books.get(b) or {}).get("0.5", {}).keys() >= {"over", "under"}), None
        )
        if book is None:
            continue
        quote = books[book]["0.5"]
        over, under = float(quote["over"]), float(quote["under"])
        if not (TEAM_LEG_ODDS[0] <= over <= TEAM_LEG_ODDS[1]) or under <= 1:
            continue
        scored = _team_scored(db, team_id, side == "home", kickoff)
        if scored is None or scored < TEAM_MIN_SCORED:
            continue
        fair = (1 / over) / (1 / over + 1 / under)
        out.append(
            {
                "match_id": match.id,
                "kickoff": kickoff.isoformat(),
                "market": key,
                "line": 0.5,
                "side": "over",
                "team_side": side,
                "selection_label": f"{'Mandante' if side == 'home' else 'Visitante'} marca (mais de 0,5)",
                "odd": over,
                "model": fair,  # sem modelo: a chance de referência é a da casa sem margem
                "market_prob": fair,
                "scored_last10": scored,
                "book": book,
            }
        )
    return out


def best_team_combo(
    options: list[dict[str, Any]], total_odds: tuple[float, float] = TEAM_TOTAL_ODDS
) -> list[dict[str, Any]] | None:
    """2 ou 3 jogos com apito dentro de 1 h, odd total na faixa; a de maior chance combinada da casa sem margem."""
    best: tuple[float, list[dict[str, Any]]] | None = None
    for i, first in enumerate(options):
        start = datetime.fromisoformat(first["kickoff"])
        window = [o for o in options[i:] if datetime.fromisoformat(o["kickoff"]) <= start + TEAM_WINDOW]
        window = sorted(window, key=lambda o: -o["market_prob"])[:8]
        for size in (2, 3):
            for combo in itertools.combinations(window, size):
                if first not in combo:
                    continue
                odd = math.prod(o["odd"] for o in combo)
                prob = math.prod(o["market_prob"] for o in combo)
                if not (total_odds[0] <= odd <= total_odds[1]):
                    continue
                if best is None or prob > best[0]:
                    best = (prob, sorted(combo, key=lambda o: o["kickoff"]))
        if best is not None:
            return best[1]  # a primeira janela com múltipla: as seguintes ficam para as próximas
    return None


def value_legs(db: Session, now: datetime, exclude: set[int]) -> list[dict[str, Any]]:
    """Entradas do Diário do sistema já congeladas, de jogos depois do registro que ainda não começaram."""
    registered = _registered_at(db, "value")
    if registered is None:
        return []
    rows = db.scalars(
        select(PreliveJournalEntry).where(
            PreliveJournalEntry.method == "system",
            PreliveJournalEntry.kickoff > max(now, registered),
            PreliveJournalEntry.void.is_(None),
        )
    ).all()
    return sorted(
        (
            {
                "match_id": r.match_id,
                "kickoff": as_utc(r.kickoff).isoformat(),
                "market": r.market,
                "line": r.line,
                "side": r.side,
                "selection_label": r.selection_label,
                "odd": float(r.odd),
                "model": float(r.model),
                "market_prob": float(r.market_prob),
                "book": r.book,
                "journal_id": r.id,
            }
            for r in rows
            if r.match_id not in exclude
        ),
        key=lambda o: (o["kickoff"], o["journal_id"]),
    )


def best_value_combo(options: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Dupla de jogos diferentes com odd total até 3,00; a de maior chance combinada (calibrada)."""
    best: tuple[float, int, list[dict[str, Any]]] | None = None
    for a, b in itertools.combinations(options, 2):
        if a["match_id"] == b["match_id"] or a["odd"] * b["odd"] > VALUE_MAX_ODD:
            continue
        prob = a["model"] * b["model"]
        tie = -min(a["journal_id"], b["journal_id"])  # empate: as entradas mais antigas do Diário
        if best is None or (prob, tie) > best[:2]:
            best = (prob, tie, sorted([a, b], key=lambda o: o["kickoff"]))
    return best[2] if best is not None else None


def _combo(db: Session, family: str, now: datetime) -> list[dict[str, Any]] | None:
    if family == "value":
        return best_value_combo(value_legs(db, now, _used(db, family, now)))
    options = legs(db, family, now, _used(db, family, now))
    if family == "team_scores":
        return best_team_combo(options)
    if family in OVER_LINES:
        return best_team_combo(options, TOTAL_ODDS_OF[family])
    return best_combo(options)


def legs(db: Session, family: str, now: datetime, exclude: set[int]) -> list[dict[str, Any]]:
    """A perna mais provável de cada jogo das próximas 24 h que passa nas regras (fora os jogos em `exclude`)."""
    table = calibration.corrections(db)
    registered = _registered_at(db, family) if family in REGISTRATION_KEY else None
    if family in REGISTRATION_KEY and registered is None:
        return []  # só depois do registro (soma no N)
    games = db.scalars(
        select(Match).where(Match.status == "scheduled", Match.kickoff_utc > now, Match.kickoff_utc <= now + HORIZON)
    ).all()
    out = []
    for match in games:
        if match.id in exclude:
            continue
        if family in REGISTRATION_KEY:
            if registered is None or as_utc(match.kickoff_utc) <= registered:
                continue
            team = (
                _team_leg_options(db, match)
                if family == "team_scores"
                else _over15_leg_options(db, match, OVER_LINES[family], LEG_ODDS_OF[family], MIN_RATE_OF[family])
            )
            if team:
                out.append(max(team, key=lambda o: o["market_prob"]))
            continue
        options = _leg_options(db, match, family, table)
        if options:
            out.append(max(options, key=lambda o: o["model"] * o["odd"]))  # a de maior valor esperado
    out.sort(key=lambda o: o["kickoff"])
    return out


def best_combo(options: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """2 ou 3 jogos dentro de 3 h com valor (+10% pelo modelo) e odd total 1,60–8,00; a de maior chance combinada."""
    best: tuple[float, float, list[dict[str, Any]]] | None = None
    for i, first in enumerate(options):
        start = datetime.fromisoformat(first["kickoff"])
        window = [o for o in options[i:] if datetime.fromisoformat(o["kickoff"]) <= start + WINDOW]
        window = sorted(window, key=lambda o: -o["model"])[:8]
        for size in (2, 3):
            for combo in itertools.combinations(window, size):
                if first not in combo:
                    continue
                odd = math.prod(o["odd"] for o in combo)
                prob = math.prod(o["model"] for o in combo)
                if not (TOTAL_ODDS[0] <= odd <= TOTAL_ODDS[1]) or prob * odd - 1 < MIN_VALUE:
                    continue
                if best is None or (prob, prob * odd) > best[:2]:
                    best = (prob, prob * odd, sorted(combo, key=lambda o: o["kickoff"]))
    return best[2] if best is not None else None


def _summary(combo: list[dict[str, Any]]) -> dict[str, float]:
    return {
        "odd": round(math.prod(o["odd"] for o in combo), 3),
        "model_prob": round(math.prod(o["model"] for o in combo), 4),
        "market_prob": round(math.prod(o["market_prob"] for o in combo), 4),
    }


def _used(db: Session, family: str, now: datetime) -> set[int]:
    rows = db.scalars(
        select(MultipleEntry).where(MultipleEntry.family == family, MultipleEntry.first_kickoff > now - HORIZON)
    )
    return {leg["match_id"] for row in rows for leg in row.legs}


def freeze(db: Session, now: datetime) -> int:
    from intellisports.services import strategy_review  # tardia: a revisão lê as múltiplas

    added = 0
    for family in ACTIVE:
        studied = family == "value"  # pré-registrada: a revisão não corta nem ajusta enquanto o estudo corre
        if not studied and strategy_review.is_cut(db, f"multiple:{family}"):
            continue  # cortada pela revisão: acerto abaixo da casa com 100+ múltiplas; volta só pelo usuário
        combo = _combo(db, family, now)
        if combo is None:
            continue
        summary = _summary(combo)
        adj = {} if studied else strategy_review.adjustments(db, f"multiple:{family}")
        if not strategy_review.allows(adj, odd=summary["odd"], edge=summary["model_prob"] - summary["market_prob"]):
            continue
        first = datetime.fromisoformat(combo[0]["kickoff"])
        if first > now + FREEZE_BEFORE:
            continue  # ainda é prévia: a combinação pode mudar até 70 min antes do primeiro apito
        db.add(
            MultipleEntry(
                family=family, decided_at=now, first_kickoff=first, legs=combo, **_summary(combo)
            )  # fmt: skip
        )
        added += 1
    if added:
        db.commit()
    return added


def _last_snapshot(db: Session, match_id: int) -> LiveSnapshot | None:
    return db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()


def _leg_result(db: Session, leg: dict[str, Any], now: datetime) -> str | None:
    """'won', 'lost', 'void' ou None (ainda sem resultado). "Mais de" já passado ganha ao vivo."""
    match = db.get(Match, leg["match_id"])
    kickoff = datetime.fromisoformat(leg["kickoff"])
    if match is None or match.status in ("cancelled", "postponed"):
        return "void"
    snap = _last_snapshot(db, match.id)
    final = snap is not None and snap.status in ("FT", "AET", "PEN")
    if match.status != "finished" and not final:
        if now > kickoff + GIVE_UP_AFTER:
            return "void"
        if snap is not None and leg["side"] == "over":
            base = "goals" if leg["market"] in ("goals_ou", "home_goals", "away_goals") else "corners"
            live = grid_lines.live_counts(db, match, base)
            if live is not None:
                count = {"home_goals": live[0], "away_goals": live[1]}.get(leg["market"], live[0] + live[1])
                if count > float(leg["line"]):
                    leg["factor"] = float(leg["odd"])
                    return "won"
        return None
    if snap is not None and snap.status in ("AET", "PEN"):
        return "void"
    ready = (
        now >= as_utc(snap.captured_at) + SETTLE_AFTER_FINAL
        if snap is not None and snap.status == "FT"
        else now >= kickoff + SETTLE_AFTER
    )
    if not ready:
        return None
    profit = calibration.profit(db, match, leg["market"], float(leg["line"] or 0.0), leg["side"], leg["odd"])
    if profit is None:
        return "void" if now > kickoff + GIVE_UP_AFTER else None
    leg["factor"] = round(1 + profit, 4)  # meia vitória, devolução ou meia derrota no handicap
    return "won" if profit > 0 else "lost"


def settle(db: Session, now: datetime) -> int:
    changed = 0
    for row in db.scalars(select(MultipleEntry).where(MultipleEntry.settled_at.is_(None))):
        legs_now = [dict(leg) for leg in row.legs]
        for leg in legs_now:
            if leg.get("result") in ("lost", "void"):
                continue
            result = _leg_result(db, leg, now)
            if result is not None and result != leg.get("result"):
                leg["result"] = result
        row.legs = legs_now
        results = [leg.get("result") for leg in legs_now]
        if row.family == "value":
            changed += _settle_by_factor(row, legs_now, now)
            continue
        if "lost" in results:
            row.profit, row.settled_at = -1.0, now
            changed += 1
        elif all(r in ("won", "void") for r in results):
            live = [leg for leg in legs_now if leg.get("result") == "won"]
            if not live:
                row.void, row.settled_at = "todas as pernas anuladas", now
            else:
                row.profit = round(math.prod(leg["odd"] for leg in live) - 1, 4)
                row.settled_at = now
            changed += 1
    db.commit()
    return changed


def _settle_by_factor(row: MultipleEntry, legs_now: list[dict[str, Any]], now: datetime) -> int:
    """Como a casa liquida: cada perna multiplica pelo fator (0 perdeu, 0,5 meia derrota, 1 devolvida, odd ganhou)."""
    if any(leg.get("result") == "lost" and float(leg.get("factor", 0.0)) <= 0 for leg in legs_now):
        row.profit, row.settled_at = -1.0, now
        return 1
    if any(leg.get("result") is None for leg in legs_now):
        return 0
    factors = [1.0 if leg.get("result") == "void" else float(leg.get("factor", leg["odd"])) for leg in legs_now]
    if all(leg.get("result") == "void" for leg in legs_now):
        row.void, row.settled_at = "todas as pernas anuladas", now
    else:
        row.profit, row.settled_at = round(math.prod(factors) - 1, 4), now
    return 1


def register_value(db: Session, user_id: Any, now: datetime) -> bool:
    """Registra a múltipla de valor (soma 1 no N). False se já registrada."""
    from intellisports.services.observation import protocol_hash  # tardia: a observação importa muitos serviços

    if _registered_at(db, "value") is not None:
        return False
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=VALUE_KEY,
            registered_at=now,
            protocol=VALUE_PROTOCOL,
            protocol_hash=protocol_hash(VALUE_PROTOCOL),
            result={},
        )  # fmt: skip
    )
    db.commit()
    return True


def run(db: Session, now: datetime) -> str:
    frozen = freeze(db, now)
    settled = settle(db, now)
    return f"{frozen} múltiplas registradas, {settled} liquidadas"


def _names(db: Session, combo: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for leg in combo:
        match = db.get(Match, leg["match_id"])
        home = db.get(Team, match.home_team_id) if match else None
        away = db.get(Team, match.away_team_id) if match else None
        out.append({**leg, "home": home.name if home else "", "away": away.name if away else ""})
    return out


def _value(item: dict[str, Any]) -> dict[str, Any]:
    """Odd justa pelo modelo (1 ÷ chance combinada) e valor esperado (chance × odd − 1)."""
    prob = item["model_prob"]
    return {**item, "fair_odd": round(1 / prob, 2) if prob > 0 else None, "value": round(prob * item["odd"] - 1, 4)}


def view(db: Session, now: datetime) -> dict[str, Any]:
    """Prévias (ainda não congeladas), múltiplas registradas e a avaliação por família."""
    previews = []
    for family, name in FAMILIES.items():
        if family not in ACTIVE:
            continue
        combo = _combo(db, family, now)
        if combo:
            previews.append(_value({"family": family, "name": name, "legs": _names(db, combo), **_summary(combo)}))
    rows = list(db.scalars(select(MultipleEntry).order_by(MultipleEntry.first_kickoff.desc()).limit(200)))
    entries = [
        _value(
            {
                "id": row.id,
                "family": row.family,
                "name": FAMILIES.get(row.family, row.family),
                "decided_at": as_utc(row.decided_at).isoformat(),
                "first_kickoff": as_utc(row.first_kickoff).isoformat(),
                "legs": _names(db, row.legs),
                "odd": row.odd,
                "model_prob": row.model_prob,
                "market_prob": row.market_prob,
                "profit": row.profit,
                "void": row.void,
                "status": "void" if row.void else ("settled" if row.settled_at else "pending"),
            }
        )
        for row in rows
    ]
    evaluation = []
    for family, name in FAMILIES.items():
        done = [r for r in rows if r.family == family and r.profit is not None]
        mine = [r for r in rows if r.family == family]
        wins = sum(1 for r in done if (r.profit or 0) > 0)
        evaluation.append(
            {
                "family": family,
                "name": name,
                "entries": len(mine),
                "settled": len(done),
                "wins": wins,
                "hit_rate": round(wins / len(done), 3) if done else None,
                "model_prob": round(sum(r.model_prob for r in done) / len(done), 3) if done else None,
                "market_prob": round(sum(r.market_prob for r in done) / len(done), 3) if done else None,
                "avg_odd": round(sum(r.odd for r in done) / len(done), 2) if done else None,
                "profit": round(sum(r.profit or 0 for r in done), 2) if done else None,
                "roi": round(sum(r.profit or 0 for r in done) / len(done), 4) if done else None,
            }
        )
    return {"previews": previews, "entries": entries, "evaluation": evaluation}


def register_team_scores(db: Session, user_id: Any, now: datetime) -> bool:
    """Registra a múltipla time marca e a exploração do histórico (cada uma soma 1 no N). False se já registradas."""
    from intellisports.services.observation import protocol_hash  # tardia: a observação importa muitos serviços

    if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == TEAM_SCORES_KEY)) is not None:
        return False
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=TEAM_EXPLORATION_KEY,
            registered_at=now,
            protocol=TEAM_EXPLORATION,
            protocol_hash=protocol_hash(TEAM_EXPLORATION),
            result={"final": TEAM_EXPLORATION_RESULT},
            finished_at=now,
        )  # fmt: skip
    )
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=TEAM_SCORES_KEY,
            registered_at=now,
            protocol=TEAM_PROTOCOL,
            protocol_hash=protocol_hash(TEAM_PROTOCOL),
            result={},
        )  # fmt: skip
    )
    db.commit()
    return True


def register_over15(db: Session, user_id: Any, now: datetime, family: str = "over15") -> bool:
    """Registra a múltipla de gols no jogo (over15) ou de mais de 2,5 (over25); soma 1 no N. False se já registrada."""
    from intellisports.services.observation import protocol_hash  # tardia: a observação importa muitos serviços

    if _registered_at(db, family) is not None:
        return False
    protocol = OVER15_PROTOCOL if family == "over15" else OVER25_V2_PROTOCOL
    db.add(
        ProtocolRegistration(
            user_id=user_id,
            key=REGISTRATION_KEY[family],
            registered_at=now,
            protocol=protocol,
            protocol_hash=protocol_hash(protocol),
            result={},
        )  # fmt: skip
    )
    db.commit()
    return True
