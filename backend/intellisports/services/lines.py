"""Linhas por mercado (cartões, escanteios...): projeção do modelo de contagem, histórico dos times e preço da casa.

Cada mercado é uma configuração (`MARKETS`) do mesmo molde (`forecasting/counts.py`): o que se conta, a estatística
de estilo (feita e sofrida), se o árbitro entra e onde ficam as linhas da casa nas odds pré-jogo.

- `project`: a tarefa `line_projections` treina o modelo de cada mercado com todo o histórico encerrado e grava os
  eventos esperados dos jogos dos próximos 7 dias (`LineProjection`). Treinar a cada clique seria lento.
- `upcoming` e `view`: leitura para a tela Linhas. A taxa de acerto do passado vem sempre junto do preço: acertar
  muito não é lucro, e o valor só existe quando o modelo passa do mercado sem margem por uma folga.

Estudo: nada aqui é sinal de aposta (nenhum modelo provou valor contra a odd; isso exige pré-registro).
"""

import math
from array import array
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, aliased

from intellisports.forecasting import counts, team_counts
from intellisports.models import LineProjection, Match, OddsQuote, PrematchOdds, Team, as_utc
from intellisports.services import odds_math
from intellisports.services.leagues import ALL_LEAGUES, LIVE_ONLY_LEAGUES, STUDY_LEAGUES

HORIZON = timedelta(days=7)
VALUE_EDGE = 0.05  # a mesma folga mínima dos sinais (regra 6): abaixo disso, "sem valor"
ODDS_RANGE = (1.40, 5.00)  # faixa do Agente de Risco
SERIES_GAMES = 20
H2H_GAMES = 10
BOOK_ORDER = ("pinnacle", "bet365", "betano", "1xbet")


def card_points(yellow: int, red: int) -> int:
    """Conta da casa: amarelo 1, vermelho 2 (o segundo amarelo aparece como amarelo + vermelho = 3)."""
    return yellow + 2 * red


def _cards(m: Any) -> tuple[int, int] | None:
    if None in (m.home_yellow, m.away_yellow, m.home_red, m.away_red):
        return None
    return card_points(m.home_yellow or 0, m.home_red or 0), card_points(m.away_yellow or 0, m.away_red or 0)


def _corners(m: Any) -> tuple[int, int] | None:
    if m.home_corners is None or m.away_corners is None:
        return None
    return m.home_corners, m.away_corners


def _goals(m: Any) -> tuple[int, int] | None:
    if m.home_goals is None or m.away_goals is None:
        return None
    return m.home_goals, m.away_goals


def _shots_on(m: Any) -> tuple[int, int] | None:
    if m.home_shots_on_target is None or m.away_shots_on_target is None:
        return None
    return m.home_shots_on_target, m.away_shots_on_target


@dataclass(frozen=True)
class Market:
    key: str
    name: str  # "Cartões no jogo"
    unit: str  # "cartões"
    count: Callable[[Any], tuple[int, int] | None]
    aux: str  # nome do fator de estilo (fouls, shots)
    aux_columns: tuple[str, str]
    referee: bool
    book_key: str  # chave das linhas por casa nas odds pré-jogo
    lines: tuple[float, ...]
    texts: dict[str, tuple[str, str]]  # fator → (texto se acima da média, texto se abaixo)
    aux_label: tuple[str, str]  # ("Faltas feitas", "Faltas sofridas")
    side: str | None = None  # mercado de um time só (escanteios do mandante ou do visitante)

    @property
    def features(self) -> tuple[str, ...]:
        return counts.features(self.aux, self.referee)


MARKETS: dict[str, Market] = {
    "cards": Market(
        key="cards",
        name="Cartões no jogo",
        unit="cartões",
        count=_cards,
        aux="fouls",
        aux_columns=("home_fouls", "away_fouls"),
        referee=True,
        book_key="cards_lines",
        lines=(2.5, 3.5, 4.5, 5.5, 6.5, 7.5),
        texts={
            "for": ("{t} recebe mais cartões", "{t} recebe menos cartões"),
            "against": ("Adversários do {t} recebem mais", "Adversários do {t} recebem menos"),
            "aux": ("{t} comete mais faltas", "{t} comete menos faltas"),
            "aux_drawn": ("{t} sofre mais faltas", "{t} sofre menos faltas"),
        },
        aux_label=("Faltas feitas", "Faltas sofridas"),
    ),
    "corners": Market(
        key="corners",
        name="Escanteios no jogo",
        unit="escanteios",
        count=_corners,
        aux="shots",
        aux_columns=("home_shots", "away_shots"),
        referee=False,
        book_key="corners_books",
        lines=(7.5, 8.5, 9.5, 10.5, 11.5, 12.5),
        texts={
            "for": ("{t} ganha mais escanteios", "{t} ganha menos escanteios"),
            "against": ("{t} cede mais escanteios", "{t} cede menos escanteios"),
            "aux": ("{t} chuta mais", "{t} chuta menos"),
            "aux_drawn": ("{t} deixa chutar mais", "{t} deixa chutar menos"),
        },
        aux_label=("Chutes feitos", "Chutes sofridos"),
    ),
    "shots_on": Market(
        key="shots_on",
        name="Chutes no gol no jogo",
        unit="chutes no gol",
        count=_shots_on,
        aux="shots",
        aux_columns=("home_shots", "away_shots"),
        referee=False,
        book_key="shots_on_books",
        lines=(5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5),
        texts={
            "for": ("{t} acerta mais o gol", "{t} acerta menos o gol"),
            "against": ("{t} sofre mais chutes no gol", "{t} sofre menos chutes no gol"),
            "aux": ("{t} chuta mais", "{t} chuta menos"),
            "aux_drawn": ("{t} deixa chutar mais", "{t} deixa chutar menos"),
        },
        aux_label=("Chutes feitos", "Chutes sofridos"),
    ),
}


TEAM_TEXTS = {
    "for": ("{t} ganha mais escanteios", "{t} ganha menos escanteios"),
    "opp_against": ("{o} cede mais escanteios", "{o} cede menos escanteios"),
    "aux": ("{t} chuta mais", "{t} chuta menos"),
    "opp_aux_drawn": ("{o} deixa chutar mais", "{o} deixa chutar menos"),
    "venue_for": ("{t} ganha mais escanteios neste mando", "{t} ganha menos escanteios neste mando"),
    "venue_opp_against": ("{o} cede mais escanteios neste mando", "{o} cede menos escanteios neste mando"),
    "sup": ("O mercado vê {t} como favorito", "O mercado vê {t} como azarão"),
    "open": ("O mercado espera jogo aberto", "O mercado espera jogo fechado"),
}
TEAM_CARD_TEXTS = {
    "for": ("{t} recebe mais cartões", "{t} recebe menos cartões"),
    "opp_against": ("Adversários do {o} recebem mais cartões", "Adversários do {o} recebem menos cartões"),
    "aux": ("{t} comete mais faltas", "{t} comete menos faltas"),
    "opp_aux_drawn": ("{o} sofre mais faltas", "{o} sofre menos faltas"),
    "venue_for": ("{t} recebe mais cartões neste mando", "{t} recebe menos cartões neste mando"),
    "venue_opp_against": (
        "Adversários do {o} recebem mais cartões neste mando",
        "Adversários do {o} recebem menos cartões neste mando",
    ),
    "sup": ("O mercado vê {t} como favorito", "O mercado vê {t} como azarão"),
    "open": ("O mercado espera jogo aberto", "O mercado espera jogo fechado"),
}
TEAM_GOAL_TEXTS = {
    "for": ("{t} marca mais gols", "{t} marca menos gols"),
    "opp_against": ("{o} sofre mais gols", "{o} sofre menos gols"),
    "aux": ("{t} acerta mais o gol", "{t} acerta menos o gol"),
    "opp_aux_drawn": ("{o} deixa acertar mais o gol", "{o} deixa acertar menos o gol"),
    "venue_for": ("{t} marca mais neste mando", "{t} marca menos neste mando"),
    "venue_opp_against": ("{o} sofre mais neste mando", "{o} sofre menos neste mando"),
    "sup": ("O mercado vê {t} como favorito", "O mercado vê {t} como azarão"),
    "open": ("O mercado espera jogo aberto", "O mercado espera jogo fechado"),
}

# Base de cada modelo por time: o que se conta e a estatística de estilo. Os gols não têm mercado de total aqui (o
# total sai da matriz dos dois times, em `grid_lines`), então a base fica fora de MARKETS.
GOALS_BASE = Market(
    key="goals",
    name="Gols no jogo",
    unit="gols",
    count=_goals,
    aux="shots_on",
    aux_columns=("home_shots_on_target", "away_shots_on_target"),
    referee=False,
    book_key="",
    lines=(),
    texts={},
    aux_label=("Chutes no gol feitos", "Chutes no gol sofridos"),
)
TEAM_BASES: dict[str, Market] = {"corners": MARKETS["corners"], "cards": MARKETS["cards"], "goals": GOALS_BASE}
_TEAM_SPECS: tuple[
    tuple[str, dict[str, tuple[str, str]], tuple[str, str], tuple[tuple[str, str, tuple[float, ...]], ...]], ...
] = (
    (
        "corners",
        TEAM_TEXTS,
        ("Chutes feitos", "Chutes sofridos"),
        (
            ("home", "Escanteios do mandante", (2.5, 3.5, 4.5, 5.5, 6.5, 7.5)),
            ("away", "Escanteios do visitante", (1.5, 2.5, 3.5, 4.5, 5.5, 6.5)),
        ),
    ),
    (
        "cards",
        TEAM_CARD_TEXTS,
        ("Faltas feitas", "Faltas sofridas"),
        (
            ("home", "Cartões do mandante", (0.5, 1.5, 2.5, 3.5)),
            ("away", "Cartões do visitante", (0.5, 1.5, 2.5, 3.5)),
        ),
    ),
    (
        "goals",
        TEAM_GOAL_TEXTS,
        ("Chutes no gol feitos", "Chutes no gol sofridos"),
        (
            ("home", "Gols do mandante", (0.5, 1.5, 2.5)),
            ("away", "Gols do visitante", (0.5, 1.5, 2.5)),
        ),
    ),
)
for _base, _texts, _aux_label, _sides in _TEAM_SPECS:
    for _side, _name, _lines in _sides:
        _b = TEAM_BASES[_base]
        MARKETS[f"{_side}_{_base}"] = Market(
            key=f"{_side}_{_base}",
            name=_name,
            unit=_name[0].lower() + _name[1:],
            count=_b.count,
            aux=_b.aux,
            aux_columns=_b.aux_columns,
            referee=False,
            book_key=f"{_side}_{_base}_books",
            lines=_lines,
            texts=_texts,
            aux_label=_aux_label,
            side=_side,
        )


def team_market(market: Market) -> str | None:
    """A base ("corners", "cards", "goals") de um mercado de um time só."""
    return market.key.split("_", 1)[1] if market.side else None


HISTORY_COLUMNS = (
    "id", "league", "kickoff_utc", "home_team_id", "away_team_id", "referee", "home_yellow", "away_yellow",
    "home_red", "away_red", "home_corners", "away_corners", "home_shots", "away_shots", "home_shots_on_target",
    "away_shots_on_target", "home_fouls", "away_fouls", "home_goals", "away_goals", "neutral",
)  # fmt: skip


def finished_matches(db: Session) -> list[Any]:
    """Jogos encerrados como tuplas leves só com as colunas dos modelos, lidos uma vez por projeção.

    Os objetos completos de ~110 mil jogos, lidos por mercado, passavam do limite de memória do coletor.
    """
    columns = [getattr(Match, c) for c in HISTORY_COLUMNS]
    return list(db.execute(select(*columns).where(Match.status == "finished")))


def load_games(db: Session, market: Market, matches: list[Any] | None = None) -> list[counts.CountGame]:
    """Jogos encerrados com a contagem do mercado para os dois times."""
    out = []
    for m in matches if matches is not None else finished_matches(db):
        n = market.count(m)
        if n is None:
            continue
        home_aux, away_aux = (getattr(m, c) for c in market.aux_columns)
        out.append(
            counts.CountGame(
                m.id,
                m.league,
                as_utc(m.kickoff_utc).date(),
                m.home_team_id,
                m.away_team_id,
                n[0],
                n[1],
                home_aux,
                away_aux,
                m.referee,
                bool(getattr(m, "neutral", False)),
            )  # fmt: skip
        )
    return out


# Os pesos dos modelos saem só das ligas de antes da ampliação de 15/12/2026: os estudos registrados usam estes
# modelos. As ligas novas ganham projeção com a média e os times delas, mas não mudam os pesos.
TRAIN_LEAGUES = frozenset(ALL_LEAGUES) | frozenset(STUDY_LEAGUES)


def dispersion(y: np.ndarray, mu: np.ndarray) -> float:
    """α da binomial negativa pelo método dos momentos (variância = μ + α μ²); 0 = Poisson."""
    return max(0.0, float(np.mean((y - mu) ** 2 - mu) / np.mean(mu**2)))


def project(db: Session, now: datetime) -> str:
    """Treina cada mercado com todo o histórico e grava a projeção dos jogos dos próximos 7 dias."""
    from sklearn.linear_model import PoissonRegressor  # pesado: só na tarefa

    upcoming = list(
        db.scalars(
            select(Match).where(
                Match.status == "scheduled", Match.kickoff_utc >= now, Match.kickoff_utc <= now + HORIZON
            )
        )
    )
    if not upcoming:
        return "nenhum jogo nos próximos 7 dias"
    parts = []
    history = finished_matches(db)
    for market in MARKETS.values():
        if market.side is not None:
            continue  # por time: abaixo, as duas metades juntas
        pending = [
            counts.CountGame(
                m.id,
                m.league,
                as_utc(m.kickoff_utc).date(),
                m.home_team_id,
                m.away_team_id,
                -1,
                -1,
                None,
                None,
                m.referee,
            )  # fmt: skip
            for m in upcoming
        ]
        rows = counts.build_rows([*load_games(db, market, history), *pending], market.aux, market.referee)
        train = [r for r in rows if not r.game.pending and r.game.league in TRAIN_LEAGUES]
        if len(train) < 10:
            parts.append(f"{market.unit}: 0 (histórico insuficiente)")
            continue
        feats = market.features
        x = np.array(counts.matrix(train, feats))
        y = np.array([r.game.total for r in train], dtype=float)
        model = PoissonRegressor(alpha=1e-4, max_iter=500).fit(x, y)
        alpha = dispersion(y, model.predict(x))
        weights = dict(zip(feats, (float(c) for c in model.coef_), strict=True))
        referees = {m.id: m.referee for m in upcoming}
        done = 0
        for row in rows:
            if not row.game.pending:
                continue
            lam = float(model.predict(np.array(counts.matrix([row], feats)))[0])
            proj = db.get(LineProjection, (row.game.match_id, market.key)) or LineProjection(
                match_id=row.game.match_id, market=market.key
            )
            proj.computed_at, proj.lam, proj.alpha, proj.league_mean = now, lam, alpha, row.league_mean
            proj.referee = referees.get(row.game.match_id) if market.referee else None
            proj.referee_games, proj.h2h_games = row.referee_games, row.h2h_games
            proj.factors = {f: {"x": round(row.x[f], 4), "w": round(weights[f], 4)} for f in feats}
            db.merge(proj)
            done += 1
        db.commit()
        parts.append(f"{market.unit}: {done}")
        del rows, train, x, y
    parts.extend(_project_teams(db, now, upcoming, PoissonRegressor, history))
    del history
    return f"{len(upcoming)} jogos; projetados " + ", ".join(parts)


def history_market_features(db: Session) -> dict[int, team_counts.MarketFeatures]:
    """Força relativa e jogo aberto do histórico: pré-fechamento da média das casas (senão, o fechamento).

    Agregado no banco (uma linha por jogo): trazer as ~800 mil cotações para o Python estourava a memória do coletor.
    """
    columns = []
    for phase in ("pre_closing", "closing"):
        for market, selection in (("1x2", "home"), ("1x2", "draw"), ("1x2", "away"), ("ou", "over"), ("ou", "under")):
            cond = (OddsQuote.phase == phase) & (OddsQuote.market == market) & (OddsQuote.selection == selection)
            columns.append(func.max(case((cond, OddsQuote.price))))
    query = (
        select(OddsQuote.match_id, *columns)
        .where(
            OddsQuote.bookmaker == "market_avg",
            or_(OddsQuote.market == "1x2", (OddsQuote.market == "ou") & (OddsQuote.line == 2.5)),
        )
        .group_by(OddsQuote.match_id)
    )
    out: dict[int, team_counts.MarketFeatures] = {}
    for match_id, *prices in db.execute(query):
        pre, close = prices[:5], prices[5:]
        chosen = pre if any(v is not None for v in pre) else close
        x12 = dict(zip(("home", "draw", "away"), chosen[:3], strict=True))
        ou = dict(zip(("over", "under"), chosen[3:], strict=True))
        out[match_id] = team_counts.market_features(
            {k: v for k, v in x12.items() if v is not None}, {k: v for k, v in ou.items() if v is not None}
        )
    return out


def upcoming_market_features(db: Session, match_ids: list[int]) -> dict[int, team_counts.MarketFeatures]:
    """Dos jogos futuros: a foto de odds mais recente (1 h antes ou antecipada), média das casas."""
    out: dict[int, team_counts.MarketFeatures] = {}
    for match_id in match_ids:
        found = [db.get(PrematchOdds, (match_id, source)) for source in PRICE_SOURCES]
        rows = [r for r in found if r is not None and (r.prices or {}).get("market_avg")]
        if not rows:
            continue
        avg = max(rows, key=lambda r: as_utc(r.captured_at)).prices["market_avg"]
        out[match_id] = team_counts.market_features(avg.get("1x2"), avg.get("ou2.5"))
    return out


def _project_teams(
    db: Session, now: datetime, upcoming: list[Match], regressor: Any, history: list[Any] | None = None
) -> list[str]:
    """Escanteios, cartões e gols de cada time: um modelo por lado e por base, com a força relativa do mercado."""
    pending = [
        counts.CountGame(
            m.id,
            m.league,
            as_utc(m.kickoff_utc).date(),
            m.home_team_id,
            m.away_team_id,
            -1,
            -1,
            None,
            None,
            m.referee,
            m.neutral,
        )  # fmt: skip
        for m in upcoming
    ]
    referees = {m.id: m.referee for m in upcoming}
    feats = history_market_features(db)
    feats.update(upcoming_market_features(db, [m.id for m in upcoming]))
    parts = []
    for base_key, base in TEAM_BASES.items():
        uses_referee = base_key == "cards"  # o árbitro é o fator mais forte nos cartões
        names = team_counts.features(uses_referee)
        # Treino em arrays compactos (9 números por lado de jogo); só os jogos futuros ficam como objeto.
        train_x: dict[str, array[float]] = {side: array("d") for side in team_counts.SIDES}
        train_y: dict[str, array[float]] = {side: array("d") for side in team_counts.SIDES}
        future: list[team_counts.SideRow] = []
        for row in team_counts.iter_rows([*load_games(db, base, history), *pending], feats, uses_referee):
            if row.game.pending:
                future.append(row)
                continue
            if row.game.league not in TRAIN_LEAGUES:
                continue
            train_x[row.side].extend(row.x[f] for f in names)
            train_y[row.side].append(row.target)
        for side in team_counts.SIDES:
            market = MARKETS[f"{side}_{base_key}"]
            if len(train_y[side]) < 10:
                parts.append(f"{market.unit}: 0 (histórico insuficiente)")
                continue
            x = np.frombuffer(train_x[side], dtype=float).reshape(-1, len(names))
            y = np.frombuffer(train_y[side], dtype=float)
            model = regressor(alpha=1e-4, max_iter=800).fit(x, y)
            alpha = dispersion(y, model.predict(x))
            weights = dict(zip(names, (float(c) for c in model.coef_), strict=True))
            del x, y
            done = 0
            for row in future:
                if row.side != side:
                    continue
                lam = float(model.predict(np.array(team_counts.matrix([row], names)))[0])
                proj = db.get(LineProjection, (row.game.match_id, market.key)) or LineProjection(
                    match_id=row.game.match_id, market=market.key
                )
                proj.computed_at, proj.lam, proj.alpha, proj.league_mean = now, lam, alpha, row.league_mean
                proj.referee = referees.get(row.game.match_id) if uses_referee else None
                proj.referee_games, proj.h2h_games = row.referee_games, 0
                proj.factors = {f: {"x": round(row.x[f], 4), "w": round(weights[f], 4)} for f in names}
                db.merge(proj)
                done += 1
            db.commit()
            parts.append(f"{market.unit}: {done}")
        del train_x, train_y, future
    return parts


def _br(x: float, d: int = 1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


PRICE_SOURCES = ("api_football", "api_football_early")  # a foto de 1 h antes vence; senão, a antecipada


def _price_row(db: Session, match_id: int, market: Market) -> PrematchOdds | None:
    """A foto de odds mais recente que traz linhas deste mercado."""
    rows = [db.get(PrematchOdds, (match_id, source)) for source in PRICE_SOURCES]
    with_lines = [r for r in rows if r is not None and _lines_in(r, market)]
    return max(with_lines, key=lambda r: as_utc(r.captured_at)) if with_lines else None


def _lines_in(row: PrematchOdds, market: Market) -> bool:
    prices = row.prices or {}
    return bool(prices.get(market.book_key)) or (
        market.key == "corners" and bool((prices.get("pinnacle") or {}).get("corners_lines"))
    )


def price_time(db: Session, match_id: int, market: Market) -> str | None:
    row = _price_row(db, match_id, market)
    return as_utc(row.captured_at).isoformat() if row else None


def _book_lines(db: Session, match_id: int, market: Market) -> dict[str, dict[str, dict[str, float]]]:
    pre = _price_row(db, match_id, market)
    if pre is None:
        return {}
    prices = pre.prices or {}
    books: dict[str, dict[str, dict[str, float]]] = dict(prices.get(market.book_key) or {})
    if market.key == "corners" and "pinnacle" not in books:
        old = (prices.get("pinnacle") or {}).get("corners_lines")  # jogos gravados antes das linhas por casa
        if old:
            books["pinnacle"] = old
    return books


def _reference_book(books: dict[str, dict[str, dict[str, float]]]) -> str | None:
    for name in BOOK_ORDER:
        if name in books:
            return name
    return next(iter(books), None)


def ladder(
    lam: float, alpha: float, book: dict[str, dict[str, float]] | None, lines: Sequence[float]
) -> list[dict[str, Any]]:
    """Por linha: chance do modelo, chance da casa sem margem, odd justa, diferença e se há valor."""
    keys = sorted({*lines, *(float(k) for k in (book or {}) if float(k) % 1 == 0.5)})
    out = []
    for line in keys:
        model = counts.negbin_over(lam, alpha, line)
        quote = (book or {}).get(f"{line:g}")
        fair = margin = None
        if quote:
            probs = odds_math.fair_probabilities([quote["over"], quote["under"]])
            fair, margin = probs[0], 1 / quote["over"] + 1 / quote["under"] - 1
        edge = model - fair if fair is not None else None
        value = bool(
            edge is not None and quote and edge >= VALUE_EDGE and ODDS_RANGE[0] <= quote["over"] <= ODDS_RANGE[1]
        )
        # O outro lado: o modelo abaixo da casa é valor no "menos", com as mesmas regras.
        value_under = bool(
            edge is not None and quote and -edge >= VALUE_EDGE and ODDS_RANGE[0] <= quote["under"] <= ODDS_RANGE[1]
        )
        out.append(
            {
                "line": line,
                "model": round(model, 4),
                "fair_odd": round(1 / model, 2) if model > 0.01 else None,
                "over": quote["over"] if quote else None,
                "under": quote["under"] if quote else None,
                "fair": round(fair, 4) if fair is not None else None,
                "margin": round(margin, 4) if margin is not None else None,
                "edge": round(edge, 4) if edge is not None else None,
                "value": value,
                "fair_odd_under": round(1 / (1 - model), 2) if model < 0.99 else None,
                "value_under": value_under,
            }
        )
    return out


def calibrated_ladder(market_key: str, rows: list[dict[str, Any]], table: dict[str, Any]) -> list[dict[str, Any]]:
    """A escada com a calibração v2 aplicada (o modelo encolhido para a casa onde há preço: cartões b≈0,45). Sem
    isso, a lista e a página do jogo mostravam diferenças exageradas (+28 pts em cartões, 02/12/2026). Linhas sem
    preço ficam com o modelo cru (a correção precisa da chance da casa)."""
    from intellisports.services import calibration  # tardia: calibration importa este módulo

    c, b = calibration.correction_for(market_key, table)
    if c == 0.0 and b == 1.0:
        return rows
    out = []
    for r in rows:
        if r["fair"] is None:
            out.append(r)
            continue
        model = calibration.shrink(r["model"], r["fair"], c, b)
        edge = model - r["fair"]
        out.append({
            **r, "model_raw": r["model"], "model": round(model, 4),
            "fair_odd": round(1 / model, 2) if model > 0.01 else None,
            "fair_odd_under": round(1 / (1 - model), 2) if model < 0.99 else None,
            "edge": round(edge, 4),
            "value": bool(r["over"] and edge >= VALUE_EDGE and ODDS_RANGE[0] <= r["over"] <= ODDS_RANGE[1]),
            "value_under": bool(r["under"] and -edge >= VALUE_EDGE and ODDS_RANGE[0] <= r["under"] <= ODDS_RANGE[1]),
        })  # fmt: skip
    return out


def picks(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Os dois lados de cada linha com preço: lado, odd da casa, chance do modelo e da casa, diferença."""
    out = []
    for r in rows:
        if r["fair"] is None:
            continue
        for side in ("over", "under"):
            model = r["model"] if side == "over" else 1 - r["model"]
            fair = r["fair"] if side == "over" else 1 - r["fair"]
            out.append(
                {
                    "line": r["line"],
                    "side": side,
                    "odd": r[side],
                    "model": round(model, 4),
                    "fair_odd": r["fair_odd"] if side == "over" else r["fair_odd_under"],
                    "market_prob": round(fair, 4),
                    "edge": round(model - fair, 4),
                    "value": r["value"] if side == "over" else r["value_under"],
                }
            )
    return out


GAME_FIELDS = ("match_id", "kickoff", "league_name", "home", "away", "home_api_id", "away_api_id")


def value_board(db: Session, now: datetime, min_edge: float = 0.0) -> list[dict[str, Any]]:
    """Todas as entradas com preço da semana, de todos os mercados (linhas e mercados por placar), da maior diferença
    para a menor."""
    from intellisports.services import calibration, grid_lines  # tardia: os dois importam este módulo

    table = calibration.corrections(db)
    out = []
    games: dict[int, dict[str, Any]] = {}
    for market in MARKETS.values():
        for game in upcoming(db, market, now):
            games.setdefault(game["match_id"], game)
            proj = db.get(LineProjection, (game["match_id"], market.key))
            if proj is None or game["book"] is None:
                continue
            books = _book_lines(db, game["match_id"], market)
            rows = ladder(proj.lam, proj.alpha, books.get(game["book"]), market.lines)
            for pick in calibration.correct(market.key, picks(rows), table):
                if pick["edge"] < min_edge:
                    continue
                side = "Mais" if pick["side"] == "over" else "Menos"
                out.append(
                    {
                        **pick,
                        "selection_label": f"{side} de {_br(pick['line'], 1)}",
                        "market": market.key,
                        "market_name": market.name,
                        "unit": market.unit,
                        "projection": game["projection"],
                        "book": game["book"],
                        "price_at": game["price_at"],
                        **{k: game[k] for k in GAME_FIELDS},
                    }
                )
    for match_id, game in games.items():
        for pick in grid_lines.board(db, match_id, table):
            if pick["edge"] < min_edge:
                continue
            out.append({**pick, "unit": "", "projection": None, **{k: game[k] for k in GAME_FIELDS}})
    out.sort(key=lambda p: -p["edge"])
    return out


def value_line(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A entrada (linha e lado) com valor de maior diferença; sem nenhuma com valor, a de maior diferença. `value` diz
    se passa da folga e da faixa de odds. Formato de `picks`."""
    options = picks(rows)
    if not options:
        return None
    with_value = [p for p in options if p["value"]]  # a linha que passa nas regras vem antes da maior diferença
    return max(with_value or options, key=lambda p: p["edge"])


def factors(proj: LineProjection, market: Market, home: str, away: str) -> list[dict[str, Any]]:
    """Cada fator em português, com o efeito em % sobre a média da liga; o maior efeito primeiro."""
    out = []
    for name, f in (proj.factors or {}).items():
        if name == "league":
            continue
        effect = math.exp(f["x"] * f["w"]) - 1
        if name == "referee":
            label = (
                f"Árbitro {proj.referee} ({proj.referee_games} jogos)"
                if proj.referee and proj.referee_games
                else ("Árbitro sem histórico" if proj.referee else "Árbitro ainda não anunciado")
            )
        elif name == "h2h":
            label = f"Confronto direto ({proj.h2h_games} jogos)" if proj.h2h_games else "Confronto direto (sem jogos)"
        elif market.side is not None:
            me, opp = (home, away) if market.side == "home" else (away, home)
            up, down = market.texts[name]
            label = (up if f["x"] >= 0 else down).format(t=me, o=opp)
        else:
            side, rest = name.split("_", 1)
            kind = "aux_drawn" if rest.endswith("_drawn") else ("aux" if rest == market.aux else rest)
            up, down = market.texts[kind]
            label = (up if f["x"] >= 0 else down).format(t=home if side == "home" else away)
        neutral = abs(f["x"]) < 1e-6
        out.append({"key": name, "label": label, "effect": 0.0 if neutral else round(effect, 4), "neutral": neutral})
    out.sort(key=lambda f: -abs(f["effect"]))
    return out


def _team_games(db: Session, team_id: int, before: datetime, market: Market, limit: int) -> list[Match]:
    query = (
        select(Match)
        .where(
            or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
            Match.status == "finished",
            Match.kickoff_utc < before,
        )
        .order_by(Match.kickoff_utc.desc())
    )
    out = []
    for m in db.scalars(query.limit(limit * 3)):
        if market.count(m) is not None:
            out.append(m)
        if len(out) >= limit:
            break
    return out


def _series(
    db: Session, team_id: int, before: datetime, market: Market, role: str | None = None
) -> list[dict[str, Any]]:
    """Jogos recentes do time. `role`: "for" (o que o time fez), "against" (o que cedeu) ou None (o total)."""
    games = _team_games(db, team_id, before, market, SERIES_GAMES)
    names = {
        t.id: t.name
        for t in db.scalars(
            select(Team).where(Team.id.in_({g.home_team_id for g in games} | {g.away_team_id for g in games}))
        )
    }
    out = []
    for m in games:
        n = market.count(m) or (0, 0)
        is_home = m.home_team_id == team_id
        out.append(
            {
                "date": as_utc(m.kickoff_utc).date().isoformat(),
                "opponent": names.get(m.away_team_id if is_home else m.home_team_id, ""),
                "home": is_home,
                "season": m.season,
                "league": m.league,
                "total": (
                    (n[0] if is_home else n[1])
                    if role == "for"
                    else ((n[1] if is_home else n[0]) if role == "against" else n[0] + n[1])
                ),
                "mine": n[0] if is_home else n[1],
                "score": f"{m.home_goals}-{m.away_goals}",
            }
        )
    return out


def _h2h(db: Session, match: Match, market: Market) -> list[dict[str, Any]]:
    pair = or_(
        (Match.home_team_id == match.home_team_id) & (Match.away_team_id == match.away_team_id),
        (Match.home_team_id == match.away_team_id) & (Match.away_team_id == match.home_team_id),
    )
    query = (
        select(Match)
        .where(pair, Match.status == "finished", Match.kickoff_utc < match.kickoff_utc)
        .order_by(Match.kickoff_utc.desc())
        .limit(H2H_GAMES * 2)
    )
    out = []
    for m in db.scalars(query):
        n = market.count(m)
        if n is None:
            continue
        focus = None if market.side is None else (match.home_team_id if market.side == "home" else match.away_team_id)
        total = n[0] + n[1] if focus is None else (n[0] if m.home_team_id == focus else n[1])
        out.append(
            {
                "date": as_utc(m.kickoff_utc).date().isoformat(),
                "home": m.home_team_id == match.home_team_id,
                "score": f"{m.home_goals}-{m.away_goals}",
                "total": total,
            }
        )
    return out[:H2H_GAMES]


def _avg(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def team_stats(db: Session, team_id: int, before: datetime, season: str, market: Market) -> dict[str, Any]:
    """Médias do time no mercado: últimos 20 jogos (qualquer competição do banco) e a temporada do jogo."""
    games = _team_games(db, team_id, before, market, 60)

    def summary(ms: list[Match]) -> dict[str, Any]:
        mine, theirs, aux_for, aux_against = [], [], [], []
        for m in ms:
            n = market.count(m) or (0, 0)
            is_home = m.home_team_id == team_id
            mine.append(n[0] if is_home else n[1])
            theirs.append(n[1] if is_home else n[0])
            h, a = (getattr(m, c) for c in market.aux_columns)
            if h is not None and a is not None:
                aux_for.append(h if is_home else a)
                aux_against.append(a if is_home else h)
        return {
            "games": len(ms),
            "for": _avg(mine),
            "against": _avg(theirs),
            "total": _avg([x + y for x, y in zip(mine, theirs, strict=True)]),
            "aux": _avg(aux_for),
            "aux_drawn": _avg(aux_against),
        }

    return {"last20": summary(games[:SERIES_GAMES]), "season": summary([m for m in games if m.season == season])}


def referee_stats(
    db: Session, match: Match, name: str | None, league_mean: float, market: Market
) -> dict[str, Any] | None:
    """Histórico do árbitro (nomes unificados como no modelo) nas ligas do mesmo país, antes do jogo."""
    if not name or not market.referee:
        return None
    league = ALL_LEAGUES.get(match.league) or LIVE_ONLY_LEAGUES.get(match.league)
    codes = [c for c, lg in ALL_LEAGUES.items() if league and lg.country == league.country] or [match.league]
    rows = [
        m
        for m in db.scalars(
            select(Match)
            .where(
                Match.league.in_(codes),
                Match.referee.is_not(None),
                Match.status == "finished",
                Match.kickoff_utc < match.kickoff_utc,
            )
            .order_by(Match.kickoff_utc)
        )
        if market.count(m) is not None
    ]
    names = counts.RefereeNames()
    for m in rows:
        names.add("país", names.key("país", m.referee or ""))
    key = names.key("país", name)
    mine = [m for m in rows if names.key("país", m.referee or "") == key]
    totals = [sum(market.count(m) or (0, 0)) for m in mine]
    recent = mine[-10:]
    teams = {
        t.id: t.name
        for t in db.scalars(
            select(Team).where(Team.id.in_({m.home_team_id for m in recent} | {m.away_team_id for m in recent}))
        )
    }
    return {
        "name": name,
        "games": len(mine),
        "avg": _avg([float(t) for t in totals]),
        "league_mean": round(league_mean, 2),
        "season_games": sum(1 for m in mine if m.season == match.season),
        "last": [
            {
                "date": as_utc(m.kickoff_utc).date().isoformat(),
                "home": teams.get(m.home_team_id, ""),
                "away": teams.get(m.away_team_id, ""),
                "total": t,
            }
            for m, t in list(zip(mine, totals, strict=True))[-10:][::-1]
        ],
    }


def _league_name(code: str) -> str:
    league = ALL_LEAGUES.get(code) or LIVE_ONLY_LEAGUES.get(code)
    return league.name if league else code


def upcoming(db: Session, market: Market, now: datetime) -> list[dict[str, Any]]:
    """Jogos com projeção no mercado, do mais próximo ao mais distante, com a linha da casa mais equilibrada."""
    home, away = aliased(Team), aliased(Team)
    query = (
        select(LineProjection, Match, home, away)
        .join(Match, Match.id == LineProjection.match_id)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .where(
            LineProjection.market == market.key,
            Match.kickoff_utc >= now - timedelta(hours=2),
            Match.status != "finished",
        )
        .order_by(Match.kickoff_utc)
    )
    from intellisports.services import calibration  # tardia: calibration importa este módulo

    table = calibration.corrections(db)
    out = []
    for proj, match, home_team, away_team in db.execute(query):
        books = _book_lines(db, match.id, market)
        ref = _reference_book(books)
        rows = calibrated_ladder(
            market.key, ladder(proj.lam, proj.alpha, books.get(ref) if ref else None, market.lines), table
        )
        priced = [r for r in rows if r["fair"] is not None]
        main = min(priced, key=lambda r: abs(r["fair"] - 0.5)) if priced else None
        out.append(
            {
                "match_id": match.id,
                "kickoff": as_utc(match.kickoff_utc).isoformat(),
                "league": match.league,
                "league_name": _league_name(match.league),
                "home": home_team.name,
                "away": away_team.name,
                "home_api_id": home_team.api_football_id,
                "away_api_id": away_team.api_football_id,
                "projection": round(proj.lam, 2),
                "league_mean": round(proj.league_mean, 2),
                "referee": match.referee,
                "book": ref,
                "price_at": price_time(db, match.id, market),
                "main_line": main,
                "value_line": value_line(rows),
                "value_lines": sum(1 for p in picks(rows) if p["value"]),
            }
        )
    return out


def _role(market: Market, team_side: str) -> str | None:
    """No mercado de um time: a série do próprio time é o que ele fez; a do adversário, o que ele cedeu."""
    if market.side is None:
        return None
    return "for" if team_side == market.side else "against"


def view(db: Session, market: Market, match_id: int) -> dict[str, Any] | None:
    match = db.get(Match, match_id)
    proj = db.get(LineProjection, (match_id, market.key))
    if match is None or proj is None:
        return None
    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    if home is None or away is None:
        return None
    from intellisports.services import calibration  # tardia: calibration importa este módulo

    books = _book_lines(db, match.id, market)
    ref = _reference_book(books)
    rows = calibrated_ladder(
        market.key,
        ladder(proj.lam, proj.alpha, books.get(ref) if ref else None, market.lines),
        calibration.corrections(db),
    )
    referee = match.referee
    return {
        "market": market.key,
        "market_name": market.name,
        "unit": market.unit,
        "aux_label": list(market.aux_label),
        "uses_referee": market.referee,
        "side": market.side,
        "series_roles": {"home": _role(market, "home"), "away": _role(market, "away")},
        "match_id": match.id,
        "kickoff": as_utc(match.kickoff_utc).isoformat(),
        "league": match.league,
        "league_name": _league_name(match.league),
        "season": match.season,
        "status": match.status,
        "home": {"id": home.id, "name": home.name, "api_id": home.api_football_id},
        "away": {"id": away.id, "name": away.name, "api_id": away.api_football_id},
        "referee": referee,
        "projection": {
            "lam": round(proj.lam, 3),
            "alpha": round(proj.alpha, 4),
            "league_mean": round(proj.league_mean, 3),
            "computed_at": as_utc(proj.computed_at).isoformat(),
        },
        "factors": factors(proj, market, home.name, away.name),
        "series": {
            "home": _series(db, home.id, match.kickoff_utc, market, _role(market, "home")),
            "away": _series(db, away.id, match.kickoff_utc, market, _role(market, "away")),
            "h2h": _h2h(db, match, market),
        },
        "book": ref,
        "price_at": price_time(db, match.id, market),
        "books": sorted(books),
        "ladder": rows,
        "value_line": value_line(rows),
        "referee_stats": referee_stats(db, match, referee, proj.league_mean, market),
        "team_stats": {
            "home": team_stats(db, home.id, match.kickoff_utc, match.season, market),
            "away": team_stats(db, away.id, match.kickoff_utc, match.season, market),
        },
    }
