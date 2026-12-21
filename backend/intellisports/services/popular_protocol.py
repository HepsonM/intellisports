"""Pré-registro: a favor dos times populares, contra o fechamento da Pinnacle, em jogos nunca olhados (21/12/2026).

Na Estratégia 7 (contra os populares, reprovada), o descritivo declarado antes mostrou o contrário da hipótese: em
7.986 jogos de 2016/17 a 2025/26, o time popular venceu 66,6% contra 63,7% previstos pelo fechamento da Pinnacle sem
margem (z = 5,65). Foi visto depois: este estudo repete a pergunta, uma vez só, em jogos que ninguém olhou para ela:
- 2012/13 a 2015/16 das 8 ligas (CSVs do football-data.co.uk, com o fechamento da Pinnacle `PSCH/PSCD/PSCA`), que não
  estão no banco (a Europa começa em 2016/17); lidos direto do arquivo, sem gravar nada;
- 2026/27 já disputados antes do registro, com o fechamento da Pinnacle pela OddsPapi.

Regra congelada no registro (hash): em jogo com só um time da lista (`forecasting/popular_teams.POPULAR`, copiada no
protocolo), o popular vence (1X2), 1 unidade na odd de fechamento da Pinnacle, sem filtro de odd. Aprovação: vitórias
acima das previstas pela Pinnacle sem margem (z unilateral, p < 0,05) e lucro médio > 0 na odd da Pinnacle, com 500+
entradas. Descritivo: recorte de odd 1,40–5,00, cada parte e controle com os favoritos que não são populares na mesma
faixa de chance (para separar a popularidade do viés favorito–azarão).
"""

import math
import uuid
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from scipy.stats import norm
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.forecasting.popular_teams import POPULAR
from intellisports.models import Match, OddsQuote, ProtocolRegistration, Team, User, as_utc
from intellisports.services import football_data_co_uk as fd
from intellisports.services import notifications, odds_math
from intellisports.services.leagues import ALL_LEAGUES
from intellisports.services.observation import ObservationError, protocol_hash

KEY = "popular_favorites_v1"  # gitleaks:allow (identificador do protocolo, não é segredo)
OLD_SEASONS = ("2012/13", "2013/14", "2014/15", "2015/16")
RECENT_SEASON = "2026/27"
MIN_ENTRIES = 500
ALPHA = 0.05
ODDS = (1.40, 5.00)
SIDES = ("home", "draw", "away")
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "football-data-co-uk"

PROTOCOL: dict[str, Any] = {
    "key": KEY,
    "version": 1,
    "counts_in_n": True,
    "name": "A favor dos times populares, contra o fechamento da Pinnacle",
    "hypothesis": (
        "O time de grande torcida vence mais do que o fechamento da Pinnacle sem margem prevê. No histórico de "
        "2016/17 a 2025/26 (descritivo da Estratégia 7, visto depois): 66,6% contra 63,7% em 7.986 jogos. Este estudo "
        "repete a pergunta, uma vez só, em jogos nunca olhados para ela."
    ),
    "popular": {league: sorted(names) for league, names in sorted(POPULAR.items())},
    "sample": (
        "Jogos das 8 ligas com só um time popular e fechamento da Pinnacle: 2012/13 a 2015/16 (arquivos do "
        "football-data.co.uk, fora do banco) e 2026/27 já disputados antes do registro (OddsPapi: Premier League, "
        "Serie A, La Liga e Bundesliga)."
    ),
    "rule": (
        "O popular vence (1X2), 1 unidade na odd de fechamento da Pinnacle, sem filtro de odd. Chance prevista: "
        "Pinnacle de fechamento com a margem tirada proporcionalmente."
    ),
    "criterion": (
        f"Com {MIN_ENTRIES} ou mais entradas: vitórias acima das previstas, z unilateral com p < 0,05, e lucro médio "
        "> 0 na odd da Pinnacle. As duas coisas. Menos entradas: inconclusivo."
    ),
    "descriptive": (
        "Recorte de odd 1,40–5,00 (a faixa do Agente de Risco), cada parte separada e controle: favoritos que não são "
        "populares, na mesma faixa de chance, nos mesmos jogos. Se o controle sobrar igual, é o viés favorito–azarão, "
        "não a popularidade."
    ),
    "stop_rule": "Uma execução só, logo depois do registro; o resultado fica congelado.",
}


class MissingFileError(Exception):
    pass


def registration(db: Session, user_id: uuid.UUID) -> ProtocolRegistration | None:
    return db.scalar(
        select(ProtocolRegistration).where(ProtocolRegistration.user_id == user_id, ProtocolRegistration.key == KEY)
    )


def csv_path(league_id: str, season: str) -> Path:
    league = ALL_LEAGUES[league_id]
    return RAW_DIR / f"{league.football_data_co_uk}_{season.replace('/', '')[2:]}.csv"


def popular_side(league: str, home: str, away: str) -> str | None:
    names = POPULAR.get(league, frozenset())
    is_home, is_away = home in names, away in names
    if is_home == is_away:
        return None
    return "home" if is_home else "away"


def _fair(book: dict[str, float]) -> dict[str, float] | None:
    if any(not book.get(s) for s in SIDES):
        return None
    probs = odds_math.fair_probabilities([float(book[s]) for s in SIDES])
    return {s: float(p) for s, p in zip(SIDES, probs, strict=True)}


def _won(home_goals: int, away_goals: int, side: str) -> bool:
    return home_goals > away_goals if side == "home" else away_goals > home_goals


def classify(
    games: Iterable[tuple[str, str, str, int, int, dict[str, float], str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(liga, mandante, visitante, gols, gols, Pinnacle de fechamento, parte) → entradas (popular) e controle."""
    entries: list[dict[str, Any]] = []
    control: list[dict[str, Any]] = []
    for league, home, away, hg, ag, book, part in games:
        fair = _fair(book)
        if fair is None:
            continue
        side = popular_side(league, home, away)
        names = POPULAR[league]
        if side is not None:
            target = entries
        elif home not in names and away not in names:
            side, target = max(("home", "away"), key=lambda s: fair[s]), control
        else:
            continue  # dois populares
        target.append({"league": league, "part": part, "side": side, "odd": float(book[side]),
                       "prob": round(fair[side], 4), "won": _won(hg, ag, side)})  # fmt: skip
    return entries, control


def _old_games() -> Iterable[tuple[str, str, str, int, int, dict[str, float], str]]:
    for league_id in sorted(POPULAR):
        for season in OLD_SEASONS:
            path = csv_path(league_id, season)
            if not path.exists():
                raise MissingFileError(path.name)
            parsed = fd.parse_csv(fd.decode(path.read_bytes()), ALL_LEAGUES[league_id], season)
            for m in parsed.matches:
                book = {q.selection: q.price for q in m.quotes
                        if q.bookmaker == "pinnacle" and q.market == "1x2" and q.phase == fd.CLOSING}  # fmt: skip
                yield league_id, m.home, m.away, m.home_goals, m.away_goals, book, "2012-2016"


def _recent_games(db: Session, before: datetime) -> Iterable[tuple[str, str, str, int, int, dict[str, float], str]]:
    names = {t.id: t.name for t in db.scalars(select(Team))}
    matches = db.scalars(
        select(Match).where(
            Match.league.in_(list(POPULAR)),
            Match.season == RECENT_SEASON,
            Match.status == "finished",
            Match.home_goals.is_not(None),
            Match.kickoff_utc < before,
        )
    ).all()
    quotes = db.scalars(
        select(OddsQuote).where(
            OddsQuote.match_id.in_([m.id for m in matches]),
            OddsQuote.source == "oddspapi",
            OddsQuote.bookmaker == "pinnacle",
            OddsQuote.market == "1x2",
            OddsQuote.phase == "closing",
        )
    ).all()
    books: dict[int, dict[str, float]] = {}
    for q in quotes:
        books.setdefault(q.match_id, {})[q.selection] = q.price
    for m in matches:
        if m.id in books:
            yield (m.league, names[m.home_team_id], names[m.away_team_id], int(m.home_goals or 0),
                   int(m.away_goals or 0), books[m.id], RECENT_SEASON)  # fmt: skip


def _excess(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if not n:
        return {"n": 0}
    wins = sum(1 for r in rows if r["won"])
    expected = sum(r["prob"] for r in rows)
    var = sum(r["prob"] * (1 - r["prob"]) for r in rows)
    z = (wins - expected) / math.sqrt(var) if var > 0 else 0.0
    profit = sum((r["odd"] - 1) if r["won"] else -1.0 for r in rows)
    return {
        "n": n,
        "wins": wins,
        "expected": round(expected, 1),
        "hit": round(wins / n, 4),
        "predicted": round(expected / n, 4),
        "z": round(z, 2),
        "p_value": round(float(norm.sf(z)), 4),
        "roi": round(profit / n, 4),
    }


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%".replace(".", ",")


def evaluate(entries: list[dict[str, Any]], control: list[dict[str, Any]]) -> dict[str, Any]:
    main = _excess(entries)
    lo = min((e["prob"] for e in entries), default=0.0)
    hi = max((e["prob"] for e in entries), default=1.0)
    out: dict[str, Any] = {
        "popular": main,
        "odds_1_40_5_00": _excess([e for e in entries if ODDS[0] <= e["odd"] <= ODDS[1]]),
        "by_part": {p: _excess([e for e in entries if e["part"] == p]) for p in sorted({e["part"] for e in entries})},
        "by_league": {lg: _excess([e for e in entries if e["league"] == lg]) for lg in sorted(POPULAR)},
        "control": _excess([c for c in control if lo <= c["prob"] <= hi]),
    }
    if main["n"] < MIN_ENTRIES:
        out["verdict"] = "inconclusive"
    else:
        ok = main["p_value"] < ALPHA and main["wins"] > main["expected"] and main["roi"] > 0
        out["verdict"] = "approved" if ok else "rejected"
    if main["n"]:
        p_text = f"{main['p_value']:.2f}".replace(".", ",")
        out["summary"] = (
            f"{main['n']} jogos: o popular venceu {_pct(main['hit'])} contra {_pct(main['predicted'])} previstos pela "
            f"Pinnacle (p = {p_text}); lucro médio {_pct(main['roi'])} na odd da Pinnacle."
        )
    return out


def register_and_run(db: Session, user: User, now: datetime) -> ProtocolRegistration:
    """Grava o protocolo e roda uma vez. Os arquivos antigos precisam estar baixados antes (senão nada é gravado)."""
    if registration(db, user.id) is not None:
        raise ObservationError("already_registered", "O estudo dos times populares já foi registrado.")
    old = list(_old_games())  # falta de arquivo para aqui, antes de gravar
    reg = ProtocolRegistration(
        user_id=user.id,
        key=KEY,
        registered_at=now,
        protocol=PROTOCOL,
        protocol_hash=protocol_hash(PROTOCOL),
        result={},
    )
    db.add(reg)
    db.flush()
    entries, control = classify([*old, *_recent_games(db, now)])
    final = evaluate(entries, control)
    reg.result = {"final": final}
    reg.finished_at = now
    notifications.notify(
        db, user.id, "system", "Estudo: a favor dos times populares",
        final.get("summary", "Sem jogos."), "/estudos", now,
    )  # fmt: skip
    db.commit()
    return reg


def section(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    reg = registration(db, user_id)
    if reg is None:
        return {"registered": False, "protocol": PROTOCOL}
    final = (reg.result or {}).get("final") or {}
    n = int((final.get("popular") or {}).get("n") or 0)
    return {
        "registered": True,
        "registered_at": as_utc(reg.registered_at).isoformat(),
        "protocol": reg.protocol,
        "protocol_hash": reg.protocol_hash,
        "games": n,
        "collected": n,
        "pending": 0,
        "target": max(n, MIN_ENTRIES),
        "ready": reg.finished_at is not None,
        "final": final,
    }
