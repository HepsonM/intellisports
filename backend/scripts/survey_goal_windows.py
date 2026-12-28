"""Levantamento descritivo (pedido do usuário, 28/12/2026): quando sai o gol e em que situação, como o dos escanteios.

Duas partes:

1. **Quando:** gols por faixa de minuto nos jogos do histórico de eventos (`match_events_history`, ~66 mil jogos de 16
   ligas), com os acréscimos separados, e a chance de sair gol do 30' ao intervalo e do 75' ao fim por placar naquele
   minuto (o placar sai dos próprios eventos).
2. **Possibilidades:** nos jogos gravados ao vivo, janelas do 30' ao intervalo e do 75' ao apito final (as do Hack): se
   saiu gol, de quem (perdendo, empatando, ganhando; favorito; quem tinha mais pressão) e a taxa por situação no início
   da janela (placar, favorito, chutes, chutes no gol e xG dos últimos 10', xG do jogo, pressão, escanteios, gols e
   expulsão), separada antes e depois de 12/12.

Só descreve o que aconteceu: não olha odd, não escolhe regra e não soma no N. Uma regra tirada daqui precisa de
pré-registro (e soma 1 no N).

    docker compose run --rm --no-deps api-dev python scripts/survey_goal_windows.py
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.models import as_utc
from intellisports.services import alerts, replay

SINCE = datetime(2026, 11, 25, 3, tzinfo=UTC)
SPLIT = datetime(2026, 12, 12, 3, tzinfo=UTC)
OUT = Path("data/analysis/goal_windows.json")
WINDOWS = {"1º tempo (30' ao intervalo)": ("1H", 30), "2º tempo (75' ao fim)": ("2H", 75)}


def stat(snap: Any, side: str, key: str) -> float:
    value = ((snap.stats or {}).get(side) or {}).get(key)
    return float(value) if isinstance(value, int | float) else 0.0


def last_k(prefix: list[Any], side: str, key: str, minutes: int) -> float:
    last = prefix[-1]
    before = [s for s in prefix if s.minute <= last.minute - minutes]
    return stat(last, side, key) - (stat(before[-1], side, key) if before else 0.0)


def pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def bucket(value: float, cuts: list[float], labels: list[str]) -> str:
    for cut, label in zip(cuts, labels, strict=False):
        if value < cut:
            return label
    return labels[-1]


def goals(snap: Any, side: str) -> int:
    return int(snap.home_goals if side == "home" else snap.away_goals)


def minute_band(period: str, minute: int, extra: int | None) -> str:
    if period == "1H":
        if extra or minute > 45:
            return "45+ (acréscimo)"
        return "30'–34'" if minute <= 34 else ("35'–39'" if minute <= 39 else "40'–45'")
    if extra or minute > 90:
        return "90+ (acréscimo)"
    return "75'–79'" if minute <= 79 else ("80'–84'" if minute <= 84 else "85'–90'")


def history(db: Session) -> dict[str, Any]:
    """Gols por faixa de minuto e chance de gol na janela por placar, nos jogos do histórico de eventos."""
    rows = db.execute(
        text(
            "select match_id, minute, extra, side from match_events_history "
            "where type = 'Goal' and detail not ilike '%missed%' and minute <= 90 order by match_id, minute, extra"
        )
    ).all()
    games = db.execute(text("select count(distinct match_id) from match_events_history")).scalar() or 0
    bands: dict[str, int] = defaultdict(int)
    by_match: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    for mid, minute, extra, side in rows:
        by_match[mid].append((minute, extra, side))
        if extra and minute == 45:
            band = "45+ (acréscimo)"
        elif extra and minute == 90:
            band = "90+ (acréscimo)"
        else:
            low = min((max(minute, 1) - 1) // 15 * 15 + 1, 76)
            band = f"{low:02d}'–{low + 14}'"
        bands[band] += 1
    total = sum(bands.values())
    print(f"=== Histórico: {games} jogos, {total} gols nos 90 minutos ({total / games:.2f} por jogo) ===")
    print("Gols por faixa: " + ", ".join(f"{b} {v / total:.1%}" for b, v in sorted(bands.items())))
    out: dict[str, Any] = {"games": games, "goals": total, "bands": bands, "windows": {}}
    for label, (period, start) in WINDOWS.items():
        end_first = period == "1H"
        table: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        ids = db.execute(text("select distinct match_id from match_events_history")).scalars().all()
        for mid in ids:
            evs = by_match.get(mid, [])
            before = [(m, x, sd) for m, x, sd in evs if m < start and not (end_first and m == 45 and x)]
            if end_first:
                inside = [e for e in evs if e[0] >= start and e[0] <= 45]
            else:
                inside = [e for e in evs if e[0] >= start]
            h = sum(1 for e in before if e[2] == "home")
            a = len(before) - h
            key = "empate" if h == a else ("1 gol" if abs(h - a) == 1 else "2+ gols")
            key += f", {min(h + a, 3)}{'+' if h + a >= 3 else ''} gols no jogo"
            table[key][0] += 1
            table[key][1] += bool(inside)
        print(f"  {label}: chance de sair gol por placar no início da janela")
        allg = sum(v[0] for v in table.values())
        allh = sum(v[1] for v in table.values())
        print(f"    {'todos':34} n {allg:6} | saiu gol {allh / allg:.0%}")
        for key, (n, hit) in sorted(table.items()):
            print(f"    {key:34} n {n:6} | saiu gol {hit / n:.0%}")
        out["windows"][label] = {k: {"n": n, "any": h / n} for k, (n, h) in table.items()}
    return out


def main() -> None:
    engine = create_engine(get_settings().database_url.get_secret_value())
    report: dict[str, Any] = {}
    with Session(engine) as db:
        report["history"] = history(db)
        matches = replay.finished_matches(db, SINCE, datetime.now(UTC))
        games: dict[str, list[dict[str, Any]]] = {w: [] for w in WINDOWS}
        for i, match in enumerate(matches, 1):
            steps = replay.load_steps(db, match)
            if not steps:
                continue
            favorite = alerts.favorite_of(db, match)
            for label, (period, start) in WINDOWS.items():
                in_half = [s for s in steps if s.snap.status == period]
                first = next((s for s in in_half if s.snap.minute >= start), None)
                if first is None or first.snap.minute > start + 2 or len(in_half) < 5:
                    continue  # sem foto no início da janela: jogo fica de fora
                end = in_half[-1]
                if end.snap.minute < (45 if period == "1H" else 90):
                    continue  # fotos param antes do fim do tempo
                prefix = first.prefix
                snap = first.snap
                # Gols da janela, minuto a minuto, pelos aumentos do placar entre fotos seguidas.
                events = []
                prev = first
                # A foto do intervalo (ou a final) entra no fim: gol no último lance só aparece nela.
                after = steps[steps.index(end) + 1 : steps.index(end) + 2]
                tail = [s for s in after if s.snap.status in ("HT", "FT")]
                for step in in_half[in_half.index(first) + 1 :] + tail:
                    for side in ("home", "away"):
                        gained = goals(step.snap, side) - goals(prev.snap, side)
                        for _ in range(max(gained, 0)):
                            minute = step.snap.minute if step.snap.status == period else (45 if period == "1H" else 90)
                            extra = step.snap.extra if step.snap.status == period else 1
                            events.append((side, minute_band(period, minute, extra)))
                    prev = step
                pts = [p for p in first.points if p.minute == snap.minute]
                press = {"home": pts[-1].home if pts else 0.0, "away": pts[-1].away if pts else 0.0}
                diff = snap.home_goals - snap.away_goals
                state = {"home": "ganhando" if diff > 0 else "perdendo" if diff < 0 else "empatando"}
                state["away"] = {"ganhando": "perdendo", "perdendo": "ganhando"}.get(state["home"], "empatando")
                top = "home" if press["home"] >= press["away"] else "away"
                row = {
                    "match_id": match.id,
                    "late": as_utc(match.kickoff_utc) >= SPLIT,
                    "n": len(events),
                    "events": events,
                    "state": state,
                    "favorite": favorite,
                    "top_pressure": top,
                    "idx": {
                        "Placar (diferença)": bucket(abs(diff), [1, 2], ["empate", "1 gol", "2+ gols"]),
                        "Escanteios do jogo nos últimos 10'": bucket(
                            last_k(prefix, "home", "corners", 10) + last_k(prefix, "away", "corners", 10),
                            [1, 2, 3],
                            ["0", "1", "2", "3+"],
                        ),
                        "Gols do jogo até agora": bucket(
                            snap.home_goals + snap.away_goals, [1, 2, 3], ["0", "1", "2", "3+"]
                        ),
                        "Chutes no gol do jogo nos últimos 10'": bucket(
                            last_k(prefix, "home", "shots_on", 10) + last_k(prefix, "away", "shots_on", 10),
                            [1, 2, 3],
                            ["0", "1", "2", "3+"],
                        ),
                        "xG do jogo até agora": bucket(
                            stat(snap, "home", "xg") + stat(snap, "away", "xg"),
                            [0.8, 1.5, 2.5] if period == "2H" else [0.4, 0.8, 1.3],
                            ["baixo", "médio-baixo", "médio-alto", "alto"],
                        ),
                        "Chutes do jogo nos últimos 10'": bucket(
                            last_k(prefix, "home", "shots", 10) + last_k(prefix, "away", "shots", 10),
                            [2, 4, 6],
                            ["0–1", "2–3", "4–5", "6+"],
                        ),
                        "xG do jogo nos últimos 10'": bucket(
                            last_k(prefix, "home", "xg", 10) + last_k(prefix, "away", "xg", 10),
                            [0.1, 0.3, 0.6],
                            ["< 0,10", "0,10–0,29", "0,30–0,59", "0,60+"],
                        ),
                        "Maior pressão agora": bucket(
                            max(press.values()), [40, 55, 70], ["< 40", "40–54", "55–69", "70+"]
                        ),
                        "Pressão dos dois times": (
                            "os dois 40+"
                            if min(press.values()) >= 40
                            else ("um 55+, outro < 40" if max(press.values()) >= 55 else "nenhum forte")
                        ),
                        "Quem pressiona": (
                            "sem pressão forte (< 55)" if max(press.values()) < 55 else f"o que está {state[top]}"
                        ),
                        "Favorito": (
                            "sem favorito conhecido"
                            if favorite not in ("home", "away")
                            else f"favorito {state[favorite]}"
                        ),
                        "Expulsão": "sim" if stat(snap, "home", "red") + stat(snap, "away", "red") > 0 else "não",
                    },
                }
                games[label].append(row)
            db.expunge_all()
            if i % 100 == 0:
                print(f"{i}/{len(matches)} jogos", flush=True)

    for label, rows in games.items():
        n = len(rows)
        if not n:
            continue
        print(f"\n=== {label}: {n} jogos ===")
        any_ = sum(r["n"] >= 1 for r in rows)
        two = sum(r["n"] >= 2 for r in rows)
        mean = sum(r["n"] for r in rows) / n
        print(f"Saiu gol: {any_ / n:.0%} | 2+: {two / n:.0%} | média {mean:.2f} por jogo")
        bands: dict[str, int] = defaultdict(int)
        who: dict[str, int] = defaultdict(int)
        total = 0
        for r in rows:
            for side, band in r["events"]:
                bands[band] += 1
                who[f"time {r['state'][side]}"] += 1
                if r["favorite"] in ("home", "away"):
                    who["do favorito" if side == r["favorite"] else "do azarão"] += 1
                who["de quem tinha mais pressão" if side == r["top_pressure"] else "do outro time"] += 1
                total += 1
        when = ", ".join(f"{b} {v / total:.0%}" for b, v in sorted(bands.items()))
        print("Em que minuto (dos gols da janela): " + when)
        print("De quem: " + ", ".join(f"{k} {v / total:.0%}" for k, v in sorted(who.items())))
        section: dict[str, Any] = {"games": n, "any": any_ / n, "two": two / n, "bands": bands, "who": who, "idx": {}}
        for key in rows[0]["idx"]:
            groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for r in rows:
                groups[r["idx"][key]].append(r)
            print(f"  {key}:")
            section["idx"][key] = {}
            for value, rs in sorted(groups.items()):
                m = len(rs)
                early = [r for r in rs if not r["late"]]
                late = [r for r in rs if r["late"]]
                rate = sum(r["n"] >= 1 for r in rs) / m
                e = sum(r["n"] >= 1 for r in early) / len(early) if early else None
                lt = sum(r["n"] >= 1 for r in late) / len(late) if late else None
                print(
                    f"    {value:28} n {m:3} | saiu {rate:.0%} | 2+ {sum(r['n'] >= 2 for r in rs) / m:.0%} | "
                    f"média {sum(r['n'] for r in rs) / m:.2f} | até 11/12 {pct(e)} ({len(early)}) · depois {pct(lt)} "
                    f"({len(late)})"
                )
                section["idx"][key][value] = {"n": m, "any": rate, "early": e, "late": lt}
        report[label] = section
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
