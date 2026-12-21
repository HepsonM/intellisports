"""Parte descritiva da Estratégia 7 (declarada antes de rodar, sem critério de aprovação).

Em todos os jogos com só um time popular (8 ligas, 2016/17 a 2025/26, sem filtro de odd):
1. quanto o popular venceu contra o que o fechamento da Pinnacle sem margem previa;
2. onde a casa põe a margem: chance implícita da odd (1/odd) dividida pela chance justa da Pinnacle na mesma foto,
   no lado do popular e no lado do adversário. Se a casa encurta o popular, a razão do popular fica maior.

Uso: docker compose exec api-dev python scripts/describe_popular_teams.py
"""

import math
from collections import defaultdict

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.forecasting.popular_teams import POPULAR

SEASONS = tuple(f"{y}/{str(y + 1)[2:]}" for y in range(2016, 2026))
BOOKS = ("market_avg", "bet365", "williamhill", "betvictor", "betandwin")

SQL = text("""
select m.id, m.league, m.season, th.name, ta.name, m.home_goals, m.away_goals,
       q.bookmaker, q.phase, q.selection, q.price
from matches m
join teams th on th.id = m.home_team_id
join teams ta on ta.id = m.away_team_id
join odds_quotes q on q.match_id = m.id and q.market = '1x2'
where m.league = any(:leagues) and m.season = any(:seasons) and m.home_goals is not null
  and q.source = 'football_data_co_uk' and q.bookmaker = any(:books)
""")


def fair(book: dict[str, float]) -> dict[str, float] | None:
    if set(book) != {"home", "draw", "away"}:
        return None
    inv = {k: 1 / v for k, v in book.items()}
    total = sum(inv.values())
    return {k: p / total for k, p in inv.items()}


def main() -> None:
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        params = {"leagues": list(POPULAR), "seasons": list(SEASONS), "books": [*BOOKS, "pinnacle"]}
        rows = db.execute(SQL, params).all()
    games: dict[int, dict] = {}
    for mid, league, _season, home, away, hg, ag, book, phase, sel, price in rows:
        g = games.setdefault(mid, {"league": league, "home": home, "away": away, "hg": hg, "ag": ag, "odds": {}})
        g["odds"].setdefault((book, phase), {})[sel] = price

    n, wins, expected, var = 0, 0, 0.0, 0.0
    per_league: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0])
    load: dict[str, dict[str, list[float]]] = {b: {"popular": [], "opponent": []} for b in BOOKS}
    for g in games.values():
        names = POPULAR[g["league"]]
        is_home, is_away = g["home"] in names, g["away"] in names
        if is_home == is_away:
            continue
        pop = "home" if is_home else "away"
        opp = "away" if is_home else "home"
        won = (g["hg"] > g["ag"]) if is_home else (g["ag"] > g["hg"])
        close = fair(g["odds"].get(("pinnacle", "closing"), {}))
        if close is not None:
            n += 1
            wins += won
            expected += close[pop]
            var += close[pop] * (1 - close[pop])
            row = per_league[g["league"]]
            row[0] += won
            row[1] += close[pop]
            row[2] += 1
        sharp = fair(g["odds"].get(("pinnacle", "pre_closing"), {}))
        if sharp is None:
            continue
        for b in BOOKS:
            odds = g["odds"].get((b, "pre_closing"), {})
            if pop in odds and opp in odds:
                load[b]["popular"].append(1 / odds[pop] / sharp[pop])
                load[b]["opponent"].append(1 / odds[opp] / sharp[opp])

    z = (wins - expected) / math.sqrt(var)
    print(f"Jogos com fechamento da Pinnacle: {n}")
    print(f"Popular venceu {wins} ({wins / n:.1%}); fechamento previa {expected:.1f} ({expected / n:.1%}); z = {z:.2f}")
    for league, (w, e, k) in sorted(per_league.items()):
        print(f"  {league:14} {k:5} jogos: venceu {w / k:.1%}, previsto {e / k:.1%}")
    print("Margem por lado (chance implícita da casa ÷ chance justa da Pinnacle, odd de sexta):")
    for b in BOOKS:
        p, o = load[b]["popular"], load[b]["opponent"]
        if p:
            pop, opp = sum(p) / len(p) - 1, sum(o) / len(o) - 1
            print(f"  {b:12} {len(p):5} jogos: popular {pop:+.2%}, adversário {opp:+.2%}")


if __name__ == "__main__":
    main()
