"""Analista (pedido do usuário, 20/12/2026): o "mais" de alta chance pelos últimos 10 ou 20 jogos, com odd baixa
(1,15–1,40), e múltiplas de 2 a 4 pernas com odd total de 2,00 a 3,00.

Frequência do "mais" como no método do usuário (`services/user_method.py`): jogos do mandante em casa e do visitante
fora, só antes do apito; a frequência é a média dos dois lados (mercado do jogo: o total passou da linha; gols do time:
o time marcou nos jogos dele e o adversário sofreu nos dele). Corte de 80, 85 e 90% em L10 e L20.

Duas amostras:
- **Histórico (football-data, 2019/20–2022/23; temporadas reservadas intocadas e já gastas):** mais de 2,5 gols com a
  odd real da Pinnacle (pré-fechamento; sem ele, fechamento). Mais de 1,5 gols e gols do time +0,5 são **aproximação**:
  duas Poisson ajustadas ao 1X2 e ao 2,5 da Pinnacle sem margem; a odd é a chance aproximada com a margem do 2,5.
  Descoberta 2019/20–2020/21, conferência 2021/22–2022/23.
- **Odds gravadas por nós (desde 25/11/2026):** foto antecipada (`api_football_early`; sem ela, a de 1 h antes), todas
  as linhas ,5 reais: gols +1,5/+2,5, gols do time +0,5, escanteios, cartões (conta da casa) e chutes no gol. Casa de
  referência: Pinnacle; sem a linha nela, Bet365, Betano, 1xBet e a primeira com os dois lados. Descoberta até 08/12,
  conferência de 09/12 em diante.

Uma perna por jogo e mercado (a linha de maior frequência que passa; empate: a de odd maior). Múltiplas como em
`services/multiples.py` (time marca): uma perna por jogo, apito dentro de 1 h, 2 a 4 pernas, odd total 2,00–3,00, a de
maior chance combinada da casa sem margem, sem repetir jogo. Exploração: soma 1 no N (`explore_high_chance_overs_v1`).

    docker compose exec api-dev python scripts/analyze_high_chance_overs.py [--register]
"""

from __future__ import annotations

import argparse
import bisect
import itertools
import json
import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats
from scipy.spatial import cKDTree
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.models import Match, ProtocolRegistration, User, as_utc
from intellisports.services import grid_lines, lines
from intellisports.services import line_value_protocol as lvp

OUT = Path("data/analysis/high_chance_overs.json")
CUTS = (0.80, 0.85, 0.90)
WINDOWS = (10, 20)
LEG_ODDS = (1.15, 1.40)
TOTAL_ODDS = (2.00, 3.00)
SIZES = (2, 3, 4)
COMBO_WINDOW = timedelta(hours=1)
HIST_SEASONS = {"2019/20", "2020/21", "2021/22", "2022/23", "2019", "2020", "2021", "2022"}
HIST_DISCOVERY = {"2019/20", "2020/21", "2019", "2020"}
RECENT_SINCE = datetime(2026, 11, 25, 3, tzinfo=UTC)
RECENT_SPLIT = datetime(2026, 12, 9, 3, tzinfo=UTC)
NONE_FOUND = "Nenhuma combinação acertou acima da casa sem margem nas duas partes: a chance alta já está na odd."
# Leitura do analista na rodada de 20/12/2026 (linha de base sem corte medida à parte).
FOUND_NOTE = (
    "Só no histórico e em mercados aproximados (1,5 e time marca por duas Poisson); a aproximação já sobra ~1 pt sem "
    "corte nenhum, a conferência não tem p < 0,05, as unidades são negativas e nada aparece nas odds reais gravadas."
)
BOOKS = ("pinnacle", "bet365", "betano", "1xbet")
# mercado → (chave das odds gravadas, base da contagem, lado: None = total do jogo)
RECENT_MARKETS = {
    "goals_15": ("goals_ou_books", "goals", None),
    "goals_25": ("goals_ou_books", "goals", None),
    "home_goals": ("home_goals_books", "goals", "home"),
    "away_goals": ("away_goals_books", "goals", "away"),
    "corners": ("corners_books", "corners", None),
    "cards": ("cards_lines", "cards", None),
    "shots_on": ("shots_on_books", "shots_on", None),
}
FIXED_LINE = {"goals_15": 1.5, "goals_25": 2.5, "home_goals": 0.5, "away_goals": 0.5}
NAMES = {
    "goals_15": "Gols +1,5",
    "goals_25": "Gols +2,5",
    "home_goals": "Mandante marca",
    "away_goals": "Visitante marca",
    "corners": "Escanteios",
    "cards": "Cartões",
    "shots_on": "Chutes no gol",
}


# ---------------------------------------------------------------------------------------------- histórico dos times


class History:
    """Contagens por time e mando, em ordem de apito, para a frequência do "mais" antes de cada jogo."""

    def __init__(self, rows: list[Any]) -> None:
        self.by: dict[tuple[int, bool], list[tuple[datetime, tuple[Any, ...]]]] = defaultdict(list)
        for r in rows:
            k = as_utc(r.kickoff_utc)
            c = counts_of(r)
            self.by[(r.home_team_id, True)].append((k, c))
            self.by[(r.away_team_id, False)].append((k, tuple((v[1], v[0]) if v else None for v in c)))
        for v in self.by.values():
            v.sort(key=lambda x: x[0])
        self.times = {key: [k for k, _ in v] for key, v in self.by.items()}

    def last(self, team: int, home: bool, before: datetime, base: str, n: int) -> list[tuple[int, int]]:
        """(feitos, sofridos) nos últimos n jogos com a contagem, no mando, antes do apito."""
        games = self.by.get((team, home), [])
        i = bisect.bisect_left(self.times.get((team, home), []), before)
        out: list[tuple[int, int]] = []
        for j in range(i - 1, max(-1, i - 1 - 3 * n), -1):
            value = games[j][1][BASES.index(base)]
            if value is not None:
                out.append(value)
                if len(out) >= n:
                    break
        return out


BASES = ("goals", "corners", "cards", "shots_on")


def counts_of(r: Any) -> tuple[tuple[int, int] | None, ...]:
    cards = None
    if None not in (r.home_yellow, r.away_yellow, r.home_red, r.away_red):
        cards = (lines.card_points(r.home_yellow, r.home_red), lines.card_points(r.away_yellow, r.away_red))
    pair = lambda a, b: (a, b) if a is not None and b is not None else None  # noqa: E731
    return (
        pair(r.home_goals, r.away_goals),
        pair(r.home_corners, r.away_corners),
        cards,
        pair(r.home_shots_on_target, r.away_shots_on_target),
    )


def frequency(hist: History, m: Any, base: str, side: str | None, line: float, n: int) -> float | None:
    """Média das frequências do "mais" nos jogos do mandante em casa e do visitante fora (mínimo 80% da janela)."""
    kickoff = as_utc(m.kickoff_utc)
    home = hist.last(m.home_team_id, True, kickoff, base, n)
    away = hist.last(m.away_team_id, False, kickoff, base, n)
    need = math.ceil(0.8 * n)
    if len(home) < need or len(away) < need:
        return None
    if side is None:
        fh = sum(1 for f, a in home if f + a > line) / len(home)
        fa = sum(1 for f, a in away if f + a > line) / len(away)
    elif side == "home":  # mandante marcou em casa; visitante sofreu fora
        fh = sum(1 for f, _ in home if f > line) / len(home)
        fa = sum(1 for _, a in away if a > line) / len(away)
    else:
        fh = sum(1 for _, a in home if a > line) / len(home)
        fa = sum(1 for f, _ in away if f > line) / len(away)
    return (fh + fa) / 2


# ------------------------------------------------------------------------------------------------------- medidas


def metrics(legs: list[dict[str, Any]]) -> dict[str, Any]:
    if not legs:
        return {"n": 0}
    won = np.array([1.0 if x["won"] else 0.0 for x in legs])
    prob = np.array([x["prob"] for x in legs])
    profit = np.array([x["profit"] for x in legs])
    var = float((prob * (1 - prob)).sum())
    z = (won.sum() - prob.sum()) / math.sqrt(var) if var > 0 else 0.0
    return {
        "n": len(legs),
        "hit": round(float(won.mean()), 4),
        "house": round(float(prob.mean()), 4),
        "excess": round(float(won.mean() - prob.mean()), 4),
        "p": round(float(stats.norm.sf(z)), 4),
        "units": round(float(profit.sum()), 2),
        "roi": round(float(profit.mean()), 4),
        "odd": round(float(np.mean([x["odd"] for x in legs])), 3),
    }


def split_metrics(legs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "all": metrics(legs),
        "discovery": metrics([x for x in legs if x["discovery"]]),
        "check": metrics([x for x in legs if not x["discovery"]]),
    }


def one_per_match(legs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[int, dict[str, Any]] = {}
    for x in legs:
        cur = best.get(x["match_id"])
        if cur is None or (x["freq"], x["prob"]) > (cur["freq"], cur["prob"]):
            best[x["match_id"]] = x
    return sorted(best.values(), key=lambda x: x["kickoff"])


def multiples(legs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Como `best_team_combo`, repetido até acabar: a primeira janela com múltipla, sem repetir jogo."""
    options = one_per_match(legs)
    kickoffs = [o["kickoff"] for o in options]
    used: set[int] = set()
    out = []
    # Tirar jogos só reduz as combinações: quem não tinha múltipla antes continua sem; uma passada basta.
    for i, first in enumerate(options):
        if first["match_id"] in used:
            continue
        end = bisect.bisect_right(kickoffs, first["kickoff"] + COMBO_WINDOW)
        window = [o for o in options[i:end] if o["match_id"] not in used]
        window = sorted(window, key=lambda o: -o["prob"])[:8]
        best: tuple[float, tuple[dict[str, Any], ...]] | None = None
        for size in SIZES:
            for combo in itertools.combinations(window, size):
                if first not in combo:
                    continue
                odd = math.prod(o["odd"] for o in combo)
                prob = math.prod(o["prob"] for o in combo)
                if TOTAL_ODDS[0] <= odd <= TOTAL_ODDS[1] and (best is None or prob > best[0]):
                    best = (prob, combo)
        if best is None:
            continue
        chosen = sorted(best[1], key=lambda o: o["kickoff"])
        odd = math.prod(o["odd"] for o in chosen)
        won = all(o["won"] for o in chosen)
        out.append(
            {
                "match_id": chosen[0]["match_id"],
                "kickoff": chosen[0]["kickoff"],
                "legs": len(chosen),
                "odd": odd,
                "prob": math.prod(o["prob"] for o in chosen),
                "won": won,
                "profit": odd - 1 if won else -1.0,
                "discovery": chosen[0]["discovery"],
            }
        )
        used |= {o["match_id"] for o in chosen}
    return out


# --------------------------------------------------------------------------------------------------- histórico


def poisson_grid() -> tuple[cKDTree, np.ndarray]:
    """Grade de (λ mandante, λ visitante) → (P mandante, P visitante, P mais de 2,5), para ajustar ao mercado."""
    lam = np.arange(0.05, 4.0, 0.01)
    k = np.arange(13)
    pmf = stats.poisson.pmf(k[None, :], lam[:, None])  # (L, 13)
    diff = k[:, None] - k[None, :]
    total = k[:, None] + k[None, :]
    lh, la = np.meshgrid(np.arange(len(lam)), np.arange(len(lam)), indexing="ij")
    lh, la = lh.ravel(), la.ravel()
    points = np.empty((len(lh), 3))
    for start in range(0, len(lh), 20000):
        sl = slice(start, start + 20000)
        joint = pmf[lh[sl]][:, :, None] * pmf[la[sl]][:, None, :]
        points[sl, 0] = (joint * (diff > 0)).sum(axis=(1, 2))
        points[sl, 1] = (joint * (diff < 0)).sum(axis=(1, 2))
        points[sl, 2] = (joint * (total > 2.5)).sum(axis=(1, 2))
    lams = np.stack([lam[lh], lam[la]], axis=1)
    return cKDTree(points), lams


def historical(db: Session, hist: History, rows: list[Any]) -> list[dict[str, Any]]:
    by_id = {r.id: r for r in rows if r.season in HIST_SEASONS}
    quotes: dict[tuple[int, str], dict[str, float]] = defaultdict(dict)
    query = text(
        "select o.match_id, o.market, o.selection, o.phase, o.price from odds_quotes o join matches m on m.id = "
        "o.match_id where o.bookmaker = 'pinnacle' and m.season = any(:seasons) and m.status = 'finished' and "
        "(o.market = '1x2' or (o.market = 'ou' and o.line = 2.5))"
    )
    for match_id, market, selection, phase, price in db.execute(query, {"seasons": list(HIST_SEASONS)}):
        quotes[(match_id, phase)][f"{market}:{selection}"] = float(price)
    tree, lams = poisson_grid()
    legs: list[dict[str, Any]] = []
    need = {"1x2:home", "1x2:draw", "1x2:away", "ou:over", "ou:under"}
    for match_id, m in by_id.items():
        q = quotes.get((match_id, "pre_closing"))
        if q is None or not need <= set(q):
            q = quotes.get((match_id, "closing"))
        if q is None or not need <= set(q):
            continue
        x = [1 / q["1x2:home"], 1 / q["1x2:draw"], 1 / q["1x2:away"]]
        o = [1 / q["ou:over"], 1 / q["ou:under"]]
        if not (1.0 <= sum(x) <= 1.2 and 1.0 <= sum(o) <= 1.2):
            continue
        margin = sum(o)
        p_home, p_away, p_over = x[0] / sum(x), x[2] / sum(x), o[0] / margin
        _, idx = tree.query([p_home, p_away, p_over])
        lh, la = lams[idx]
        approx = {
            "goals_15": 1 - math.exp(-(lh + la)) * (1 + lh + la),
            "home_goals": 1 - math.exp(-lh),
            "away_goals": 1 - math.exp(-la),
        }
        hg, ag = m.home_goals, m.away_goals
        result = {"goals_15": hg + ag > 1.5, "goals_25": hg + ag > 2.5, "home_goals": hg > 0.5, "away_goals": ag > 0.5}
        for market, (_, base, side) in RECENT_MARKETS.items():
            if market not in result:
                continue
            if market == "goals_25":
                prob, odd = p_over, q["ou:over"]
            else:
                prob = approx[market]
                odd = 1 / (prob * margin)
            if not LEG_ODDS[0] <= odd <= LEG_ODDS[1]:
                continue
            for n in WINDOWS:
                freq = frequency(hist, m, base, side, FIXED_LINE[market], n)
                if freq is None:
                    continue
                legs.append(
                    {
                        "match_id": match_id,
                        "kickoff": as_utc(m.kickoff_utc),
                        "market": market,
                        "window": n,
                        "line": FIXED_LINE[market],
                        "freq": freq,
                        "prob": prob,
                        "odd": odd,
                        "won": result[market],
                        "profit": odd - 1 if result[market] else -1.0,
                        "discovery": m.season in HIST_DISCOVERY,
                        "approx": market != "goals_25",
                    }
                )
    return legs


# ------------------------------------------------------------------------------------------------ odds gravadas


def _quote(books: dict[str, Any], line: float) -> tuple[str, float, float] | None:
    key = f"{line:g}"
    order = list(BOOKS) + [b for b in books if b not in BOOKS]
    for book in order:
        q = (books.get(book) or {}).get(key) or {}
        if q.get("over") and q.get("under") and float(q["over"]) > 1 and float(q["under"]) > 1:
            return book, float(q["over"]), float(q["under"])
    return None


def recent(db: Session, hist: History) -> tuple[list[dict[str, Any]], dict[str, int]]:
    query = text(
        "select p.match_id, p.source, p.captured_at, p.prices from prematch_odds p join matches m on m.id = "
        "p.match_id where m.status = 'finished' and m.kickoff_utc >= :since and p.source in ('api_football_early', "
        "'api_football') and p.captured_at < m.kickoff_utc"
    )
    photos: dict[int, dict[str, Any]] = {}
    for match_id, source, _, prices in db.execute(query, {"since": RECENT_SINCE}):
        if source == "api_football_early" or match_id not in photos:
            photos[match_id] = prices or {}
    legs: list[dict[str, Any]] = []
    book_count: dict[str, int] = defaultdict(int)
    for i, (match_id, prices) in enumerate(photos.items(), 1):
        match = db.get(Match, match_id)
        if match is None:
            continue
        actual: dict[str, Any] = {}
        for market, (book_key, base, side) in RECENT_MARKETS.items():
            books = prices.get(book_key) or {}
            if not books:
                continue
            candidates = [FIXED_LINE[market]] if market in FIXED_LINE else sorted({float(k) for b in books.values()
                                                                                    for k in (b or {})})  # fmt: skip
            for n in WINDOWS:
                best: dict[str, Any] | None = None
                for line in candidates:
                    if line % 1 != 0.5:
                        continue
                    found = _quote(books, line)
                    if found is None:
                        continue
                    book, over, under = found
                    if not LEG_ODDS[0] <= over <= LEG_ODDS[1]:
                        continue
                    freq = frequency(hist, match, base, side, line, n)
                    if freq is None or freq < CUTS[0]:
                        continue
                    if best is None or (freq, over) > (best["freq"], best["odd"]):
                        prob = (1 / over) / (1 / over + 1 / under)
                        best = {"line": line, "book": book, "odd": over, "prob": prob, "freq": freq}
                if best is None:
                    continue
                if base not in actual:
                    actual[base] = _actual(db, match, base)
                count = actual[base]
                if count is None:
                    continue
                value = count[0] + count[1] if side is None else count[0 if side == "home" else 1]
                won = value > best["line"]
                book_count[f"{market}:{best['book']}"] += 1
                legs.append(
                    {
                        "match_id": match_id,
                        "kickoff": as_utc(match.kickoff_utc),
                        "market": market,
                        "window": n,
                        **best,
                        "won": won,
                        "profit": best["odd"] - 1 if won else -1.0,
                        "discovery": as_utc(match.kickoff_utc) < RECENT_SPLIT,
                        "approx": False,
                    }
                )
        if i % 100 == 0:
            db.expunge_all()
            print(f"{i}/{len(photos)} jogos com odds gravadas", flush=True)
    return legs, dict(book_count)


def _actual(db: Session, match: Match, base: str) -> tuple[int, int] | None:
    if base in ("goals", "cards"):
        return grid_lines.actual_counts(db, match, base)
    if base == "shots_on":
        total = lvp._total(db, match, "shots_on")
        return (total, 0) if total is not None else None
    total = lvp._total(db, match, "corners")
    return (total, 0) if total is not None else None


# ---------------------------------------------------------------------------------------------------- relatório


def table(legs: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"legs": {}, "multiples": {}}
    for n in WINDOWS:
        for cut in CUTS:
            chosen = [x for x in legs if x["window"] == n and x["freq"] >= cut]
            label = f"L{n} ≥{cut:.0%}"
            for market in RECENT_MARKETS:
                part = [x for x in chosen if x["market"] == market]
                if part:
                    out["legs"][f"{NAMES[market]} · {label}"] = split_metrics(part)
            out["legs"][f"Todas · {label}"] = split_metrics(one_per_match(chosen))
            combos = multiples(chosen)
            out["multiples"][label] = {
                **split_metrics(combos),
                "legs_mean": round(float(np.mean([c["legs"] for c in combos])), 2) if combos else None,
            }
    return out


def passes(r: dict[str, Any]) -> bool:
    d, c = r["discovery"], r["check"]
    return (d.get("n") or 0) >= 30 and d["p"] < 0.05 and (c.get("n") or 0) >= 15 and c["excess"] > 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true")
    args = parser.parse_args()
    now = datetime.now(UTC)
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        cols = (
            "id, league, season, kickoff_utc, home_team_id, away_team_id, home_goals, away_goals, home_corners, "
            "away_corners, home_yellow, away_yellow, home_red, away_red, home_shots_on_target, away_shots_on_target"
        )
        rows = list(db.execute(text(f"select {cols} from matches where status = 'finished'")))  # noqa: S608
        hist = History(rows)
        print(f"{len(rows)} jogos encerrados no histórico", flush=True)
        hist_legs = historical(db, hist, rows)
        print(f"histórico: {len(hist_legs)} pernas candidatas", flush=True)
        recent_legs, books = recent(db, hist)
        print(f"odds gravadas: {len(recent_legs)} pernas candidatas", flush=True)
        report = {
            "generated_at": now.isoformat(),
            "history": table(hist_legs),
            "recent": table(recent_legs),
            "recent_books": books,
            "recent_games": len({x["match_id"] for x in recent_legs}),
            "recent_split": RECENT_SPLIT.isoformat(),
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), "utf-8")
        found = [
            f"{part}: {label}"
            for part in ("history", "recent")
            for group in ("legs", "multiples")
            for label, r in report[part][group].items()
            if passes(r)
        ]
        for part in ("history", "recent"):
            print(f"\n=== {part} ===")
            for group in ("legs", "multiples"):
                for label, r in report[part][group].items():
                    a, d, c = r["all"], r["discovery"], r["check"]
                    if not a.get("n"):
                        continue
                    print(
                        f"{group[:4]} {label}: n={a['n']} acerto {a['hit']:.1%} casa {a['house']:.1%} "
                        f"p={a['p']:.3f} u={a['units']:+.2f} odd={a['odd']:.2f} | desc n={d.get('n')} "
                        f"exc={d.get('excess')} p={d.get('p')} | conf n={c.get('n')} exc={c.get('excess')} "
                        f"p={c.get('p')}"
                    )
        print("\nbooks:", books)
        print("achados nas duas partes:", found or "nenhum")
        if args.register:
            from intellisports.services.observation import protocol_hash

            study_slug = "explore_high_chance_overs_v1"
            user = db.scalars(select(User).order_by(User.created_at).limit(1)).one()
            protocol = {
                "key": study_slug,
                "version": 1,
                "counts_in_n": True,
                "name": "Exploração: o 'mais' de alta chance (L10/L20), odd 1,15–1,40, múltiplas 2,00–3,00",
                "hypothesis": (
                    "Pernas de 'mais' que saíram em 80%+ dos últimos 10 ou 20 jogos (mandante em casa, visitante "
                    "fora), "
                    "com odd 1,15–1,40, acertam mais do que a casa sem margem; a múltipla de 2 a 4 delas (2,00–3,00) "
                    "dá lucro."
                ),
                "rule": (
                    "Gols +1,5/+2,5, gols do time +0,5, escanteios, cartões e chutes no gol; cortes 80/85/90%, L10 e "
                    "L20. Histórico 2019/20–2022/23 (2,5 real da Pinnacle; 1,5 e time +0,5 por duas Poisson, "
                    "aproximação) e odds gravadas desde 25/11/2026 (todas as linhas reais)."
                ),
                "criterion": (
                    "Descritivo: achado só se p < 0,05 na descoberta (30+ pernas) e acerto acima da casa na "
                    "conferência (15+)."
                ),
                "deadline": now.date().isoformat(),
            }
            summary = (
                f"{len(found)} combinações acima da casa nas duas partes: " + "; ".join(found[:4]) + ". " + FOUND_NOTE
                if found
                else NONE_FOUND
            )
            if db.scalar(select(ProtocolRegistration).where(ProtocolRegistration.key == study_slug)) is None:
                db.add(
                    ProtocolRegistration(
                        user_id=user.id,
                        key=study_slug,
                        registered_at=now,
                        protocol=protocol,
                        protocol_hash=protocol_hash(protocol),
                        result={"final": {"verdict": "inconclusive" if found else "rejected", "summary": summary}},
                        finished_at=now,
                    )
                )
                db.commit()
            print("registrado:", summary)


if __name__ == "__main__":
    main()
