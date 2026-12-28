"""Levantamento descritivo (pedido do usuário, 28/12/2026): onde saem os escanteios no fim de cada tempo.

Janelas: 1º tempo do 36' ao intervalo (com acréscimo) e 2º tempo do 83' ao apito final. Em cada jogo gravado:

- se saiu escanteio na janela, quantos, em que minuto e de quem (perdendo, empatando, ganhando; favorito; quem tinha
  mais pressão no início da janela);
- a situação no início da janela (placar, escanteios, chutes e xG dos últimos 10 min, pressão, total de escanteios,
  expulsão, favorito) e a taxa de "saiu escanteio" em cada faixa;
- cada faixa separada antes e depois de 12/12, para ver se o número se mantém.

Só descreve o que aconteceu: não olha odd, não escolhe regra e não soma no N. Uma regra tirada daqui precisa de
pré-registro (e soma 1 no N).

    docker compose run --rm --no-deps api-dev python scripts/survey_corner_windows.py
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.models import as_utc
from intellisports.services import alerts, replay

SINCE = datetime(2026, 11, 25, 3, tzinfo=UTC)
SPLIT = datetime(2026, 12, 12, 3, tzinfo=UTC)
OUT = Path("data/analysis/corner_windows.json")
WINDOWS = {"1º tempo (36' ao intervalo)": ("1H", 36), "2º tempo (83' ao fim)": ("2H", 83)}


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


def minute_band(period: str, minute: int, extra: int | None) -> str:
    if period == "1H":
        if extra or minute > 45:
            return "45+ (acréscimo)"
        return "36'–39'" if minute <= 39 else ("40'–42'" if minute <= 42 else "43'–45'")
    if extra or minute > 90:
        return "90+ (acréscimo)"
    return "83'–85'" if minute <= 85 else ("86'–88'" if minute <= 88 else "89'–90'")


def main() -> None:
    engine = create_engine(get_settings().database_url.get_secret_value())
    report: dict[str, Any] = {}
    with Session(engine) as db:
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
                corners_now = {s: stat(snap, s, "corners") for s in ("home", "away")}
                # Escanteios da janela, minuto a minuto, pelos aumentos entre fotos seguidas.
                events = []
                prev = first
                for step in in_half[in_half.index(first) + 1 :]:
                    for side in ("home", "away"):
                        gained = int(stat(step.snap, side, "corners") - stat(prev.snap, side, "corners"))
                        for _ in range(max(gained, 0)):
                            events.append((side, minute_band(period, step.snap.minute, step.snap.extra)))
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
                        "Escanteios do jogo até agora": bucket(
                            sum(corners_now.values()),
                            [4, 7, 10] if period == "2H" else [2, 4, 6],
                            ["poucos", "médio-baixo", "médio-alto", "muitos"],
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
        print(f"Saiu escanteio: {any_ / n:.0%} | 2+: {two / n:.0%} | média {mean:.2f} por jogo")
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
        print("Em que minuto (dos escanteios da janela): " + when)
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
