"""Avaliação fora da amostra do modelo de props de jogador (`forecasting/player_props.py`), jogo a jogo na ordem do
tempo, só com o que se sabia antes de cada jogo. Construção de modelo: não é teste de valor contra a casa.

Em cada jogo das ligas avaliadas (a partir de `--from`), para cada jogador que o time usou nos últimos 8 jogos, a
projeção é feita SEM a escalação (o pior caso: quem ficou de fora conta como 0). Compara com a base ingênua: a
média da posição na liga × os minutos médios do jogador nos últimos 8 jogos do time, Poisson.

Saída: por estatística e linha, o log loss do modelo e da base, a melhora e a calibração por faixa.

Uso (local, com o banco pela porta do host): python scripts/evaluate_player_props.py --from 2024-07-01
"""

import argparse
import math
from collections import defaultdict, deque
from datetime import UTC, datetime

from sqlalchemy import create_engine, text

from intellisports.config import get_settings
from intellisports.forecasting import player_props as pp

EVAL_LEAGUES = ("EPL", "SERIE_A", "LA_LIGA", "BUNDESLIGA", "BRASILEIRAO")
STATS = list(pp.STATS)
POSITIONS = ("G", "D", "M", "F")


def _ll(p: float, y: int) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -math.log(p if y else 1 - p)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="start", default="2024-07-01")
    args = parser.parse_args()
    start = datetime.fromisoformat(args.start).replace(tzinfo=UTC)
    engine = create_engine(get_settings().database_url.get_secret_value())
    cols = ", ".join(STATS)
    with engine.connect() as c:
        query = (  # colunas fixas do código (STATS), sem entrada do usuário
            "select match_id, kickoff, league, side, team_api_id, player_id, position, starter, minutes, "  # noqa: S608
            + cols
            + " from player_match_stats order by kickoff, match_id"
        )
        rows = c.execute(text(query)).all()
    print("linhas:", len(rows), flush=True)

    # Estado online (só o passado)
    player_apps: dict[int, deque] = defaultdict(lambda: deque(maxlen=30))  # (minutes, starter, {stat: v})
    player_pos: dict[int, str] = {}
    team_games: dict[int, deque] = defaultdict(lambda: deque(maxlen=pp.TEAM_GAMES))  # {pid: (starter, minutes)}
    team_conceded: dict[tuple[int, str], deque] = defaultdict(lambda: deque(maxlen=10))
    league_conceded: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])  # soma, jogos
    pos_prior: dict[tuple[str, str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])  # soma, minutos
    venue: dict[tuple[str, str, str], float] = defaultdict(float)  # (liga, estat, lado) → soma

    results: dict[tuple[str, float], list[tuple[float, float, int]]] = defaultdict(list)  # (p_modelo, p_base, y)
    # Só quem entrou em campo, com a chance "se jogar" (modelo ÷ chance de jogar): é a que vale para props, em que a
    # casa devolve a aposta de quem não entra. (p_se_jogar, titular?, y)
    played_only: dict[tuple[str, float], list[tuple[float, bool, int]]] = defaultdict(list)
    # Titular confirmado (escalação conhecida): (a) só o jogador e (b) a vaga (ele + quem entrou no lugar dele).
    starter_own: dict[tuple[str, float], list[tuple[float, int]]] = defaultdict(list)
    starter_slot: dict[tuple[str, float], list[tuple[float, int]]] = defaultdict(list)

    i = 0
    while i < len(rows):
        mid = rows[i][0]
        j = i
        while j < len(rows) and rows[j][0] == mid:
            j += 1
        game = rows[i:j]
        i = j
        kickoff, league = game[0][1], game[0][2]
        measured = {s: any(r[9 + k] is not None for r in game) for k, s in enumerate(STATS)}
        sides = {r[3]: r[4] for r in game}
        if len(sides) < 2 or None in sides.values():
            continue
        evaluate = kickoff >= start and league in EVAL_LEAGUES
        if evaluate:
            for side, team in sides.items():
                opp_team = sides["away" if side == "home" else "home"]
                played = {r[5]: r for r in game if r[3] == side}
                pairs = pp.pair_substitutions(
                    [(r[5], float(r[8] or 0)) for r in played.values() if r[7]],
                    [(r[5], float(r[8] or 0)) for r in played.values() if not r[7]],
                )
                recent = list(team_games[team])
                if len(recent) < 4:
                    continue
                candidates = {pid for g in recent for pid in g}
                for pid in candidates:
                    pos = player_pos.get(pid)
                    if pos not in POSITIONS:
                        continue
                    hist = [g.get(pid, (None, 0.0)) for g in recent]
                    actual = played.get(pid)
                    avg_min = sum(m for _, m in hist) / len(hist)
                    for k, stat in enumerate(STATS):
                        if not measured[stat] or (stat == "saves" and pos != "G"):
                            continue
                        prior = pos_prior[(league, pos, stat)]
                        if prior[1] < 9000:
                            continue
                        prior90 = prior[0] / prior[1] * 90
                        apps = [pp.Appearance(m, s, v.get(stat)) for m, s, v in player_apps[pid]]
                        lc = league_conceded[(league, stat)]
                        opp = pp.opponent_factor(list(team_conceded[(opp_team, stat)]),
                                                 lc[0] / lc[1] if lc[1] else 0.0)  # fmt: skip
                        h, a = venue[(league, stat, "home")], venue[(league, stat, "away")]
                        ven = (2 * (h if side == "home" else a) / (h + a)) if h + a > 0 else 1.0
                        proj = pp.project(stat, apps, hist, prior90, opp, ven)
                        if stat in ("shots", "shots_on", "fouls_committed") and actual is not None and actual[7]:
                            own_val = actual[9 + k] or 0
                            sub = played.get(pairs.get(pid, -1))
                            slot_val = own_val + ((sub[9 + k] or 0) if sub is not None else 0)
                            as_starter = pp.project(stat, apps, hist, prior90, opp, ven, lineup="starter")
                            slot = pp.project_slot(stat, apps, hist, prior90, opp, ven)
                            for line in as_starter.lines:
                                starter_own[(stat, line)].append((as_starter.lines[line], int(own_val > line)))
                                starter_slot[(stat, line)].append((slot.lines[line], int(slot_val > line)))
                        y_val = (actual[9 + k] or 0) if actual is not None else 0
                        base_mean = prior90 / 90 * avg_min
                        for line, p_model in proj.lines.items():
                            cutoff = int(math.floor(line))
                            p_base = 1 - sum(math.exp(-base_mean) * base_mean**n / math.factorial(n)
                                             for n in range(cutoff + 1))  # fmt: skip
                            results[(stat, line)].append((p_model, p_base, int(y_val > line)))
                            plays = proj.p_start + proj.p_sub
                            if actual is not None and plays > 0:
                                played_only[(stat, line)].append(
                                    (min(1.0, p_model / plays), bool(actual[7]), int(y_val > line))
                                )
        # Atualiza o estado com o jogo (depois da previsão)
        for side, team in sides.items():
            team_games[team].append({r[5]: (bool(r[7]), float(r[8] or 0)) for r in game if r[3] == side})
        for r in game:
            pid, pos, mins = r[5], r[6], float(r[8] or 0)
            if pos in POSITIONS:
                player_pos[pid] = pos
            values = {}
            for k, stat in enumerate(STATS):
                if not measured[stat]:
                    continue
                v = float(r[9 + k] or 0)
                values[stat] = v
                if pos in POSITIONS:
                    pr = pos_prior[(league, pos, stat)]
                    pr[0] += v
                    pr[1] += mins
                venue[(league, stat, r[3])] += v
            player_apps[pid].append((mins, bool(r[7]), values))
        for side, team in sides.items():
            opp_side = "away" if side == "home" else "home"
            for k, stat in enumerate(STATS):
                if measured[stat]:
                    total = float(sum((r[9 + k] or 0) for r in game if r[3] == opp_side))
                    team_conceded[(team, stat)].append(total)
                    lc = league_conceded[(league, stat)]
                    lc[0] += total
                    lc[1] += 1

    print(f"\n{'estatística':18} {'linha':>5} {'n':>7} {'real':>6} {'modelo':>7} {'base':>6} "
          f"{'LL modelo':>9} {'LL base':>8} {'ganho':>7}")  # fmt: skip
    for (stat, line), res in sorted(results.items()):
        n = len(res)
        if n < 500:
            continue
        llm = sum(_ll(m, y) for m, _, y in res) / n
        llb = sum(_ll(b, y) for _, b, y in res) / n
        real = sum(y for *_, y in res) / n
        pm = sum(m for m, _, _ in res) / n
        pb = sum(b for _, b, _ in res) / n
        print(f"{pp.STATS[stat][0]:18} {line:>5} {n:>7} {real:6.3f} {pm:7.3f} {pb:6.3f} {llm:9.4f} {llb:8.4f} "
              f"{(1 - llm / llb) * 100:6.1f}%")  # fmt: skip
    for title, store in (("Titular confirmado, só o jogador", starter_own),
                         ("Titular confirmado, pela vaga (ele + substituto)", starter_slot)):  # fmt: skip
        print(f"\n{title} (prevista -> real, por faixa):")
        for key in sorted(store):
            res = store[key]
            groups: dict[int, list[tuple[float, int]]] = defaultdict(list)
            for m, y in res:
                groups[min(int(m * 10), 9)].append((m, y))
            bins_line = " ".join(
                f"{sum(m for m, _ in v) / len(v):.2f}->{sum(y for _, y in v) / len(v):.2f}({len(v)})"
                for _, v in sorted(groups.items())
                if len(v) >= 200
            )
            mean_p = sum(m for m, _ in res) / len(res)
            mean_y = sum(y for _, y in res) / len(res)
            print(f"  {pp.STATS[key[0]][0]} {key[1]}: média {mean_p:.3f} -> {mean_y:.3f} | {bins_line}")
    print("\nSó quem jogou, chance 'se jogar' (prevista -> real, por faixa):")
    for key in (("shots", 0.5), ("shots", 1.5), ("shots", 2.5), ("shots_on", 0.5), ("fouls_committed", 0.5),
                ("saves", 2.5)):  # fmt: skip
        for starter in (True, False):
            res = [(m, y) for m, st, y in played_only.get(key, []) if st == starter]
            if not res:
                continue
            groups: dict[int, list[tuple[float, int]]] = defaultdict(list)
            for m, y in res:
                groups[min(int(m * 10), 9)].append((m, y))
            bins_text = " ".join(
                f"{sum(m for m, _ in v) / len(v):.2f}->{sum(y for _, y in v) / len(v):.2f}({len(v)})"
                for _, v in sorted(groups.items())
                if len(v) >= 200
            )
            print(f"  {pp.STATS[key[0]][0]} {key[1]} {'titular' if starter else 'banco'}: {bins_text}")
    print("\nCalibração (modelo), por faixa da chance prevista:")
    for key in (("shots", 0.5), ("shots", 1.5), ("shots_on", 0.5), ("fouls_committed", 0.5), ("tackles", 0.5),
                ("saves", 2.5), ("yellow", 0.5), ("goals", 0.5), ("assists", 0.5)):  # fmt: skip
        res = results.get(key) or []
        if not res:
            continue
        bins: dict[int, list[int]] = defaultdict(list)
        preds: dict[int, list[float]] = defaultdict(list)
        for m, _, y in res:
            b = min(int(m * 10), 9)
            bins[b].append(y)
            preds[b].append(m)
        line = " ".join(
            f"{sum(preds[b]) / len(preds[b]):.2f}→{sum(bins[b]) / len(bins[b]):.2f}({len(bins[b])})"
            for b in sorted(bins)
            if len(bins[b]) >= 200
        )
        print(f"  {pp.STATS[key[0]][0]} {key[1]}: {line}")


if __name__ == "__main__":
    main()
