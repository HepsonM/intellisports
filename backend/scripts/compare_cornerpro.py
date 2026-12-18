"""Compara o índice de pressão do CornerPro com os nossos dados ao vivo (seção 62 de docs/fase-9-observacao.md).

O usuário consulta o CornerPro no navegador e cola a tabela "Índice de pressão minuto a minuto" de um jogo que o
coletor gravou. Cada jogo vira um arquivo em `backend/data/cornerpro/<match_id>.txt` (fora do Git):

    # match_id: 79359
    # jogo: Ajax 1 x 2 Getafe (17/12/2026)
    # ataques_perigosos: 39 84        (total do jogo, mandante e visitante; opcional)
    90 15.0 33.0                      (minuto, pressão do mandante, pressão do visitante)
    ...

Nada é baixado do CornerPro: só lemos o que o usuário anotou. O script não olha resultado de aposta; serve para
escolher a fórmula e o corte do APPM da versão 2 do funil (`scripts/register_funnel_v2.py`).

    docker compose exec api-dev python scripts/compare_cornerpro.py
"""

import sys
from pathlib import Path

import numpy as np
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.models import LiveSnapshot
from intellisports.services import live_insights

DATA = Path(__file__).resolve().parent.parent / "data" / "cornerpro"
WINDOW = 5  # minutos: a pressão do CornerPro é um índice do minuto, e a janela curta foi a que mais se aproximou
FORMULAS = {
    "APPM próprio (dentro da área + no gol + escanteios)": {"shots_in_box": 1, "shots_on": 1, "corners": 1},
    "Todos os chutes + escanteios (CG)": {"shots": 1, "corners": 1},
    "Todos os chutes": {"shots": 1},
    "Todos os chutes + no gol (APPM v2)": {"shots": 1, "shots_on": 1},
}


def _read(path: Path) -> tuple[int, str, tuple[float, float] | None, dict[int, tuple[float, float]]]:
    match_id, name, attacks, rows = 0, path.stem, None, {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("# match_id:"):
            match_id = int(line.split(":", 1)[1])
        elif line.startswith("# jogo:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("# ataques_perigosos:"):
            home, away = line.split(":", 1)[1].split()
            attacks = (float(home), float(away))
        elif line and not line.startswith("#"):
            minute, home, away = line.split()
            rows[int(minute)] = (float(home), float(away))
    return match_id, name, attacks, rows


def _value(snap: LiveSnapshot | None, side: str, weights: dict[str, int]) -> float:
    if snap is None:
        return 0.0
    team = snap.stats.get(side, {})
    return sum(w * float(team.get(k, 0) or 0) for k, w in weights.items())


def main() -> None:
    files = sorted(DATA.glob("*.txt"))
    if not files:
        sys.exit(f"Nenhum jogo em {DATA}.")
    engine = create_engine(get_settings().database_url.get_secret_value())
    pairs: dict[str, tuple[list[float], list[float]]] = {name: ([], []) for name in FORMULAS}
    teams = []
    with Session(engine) as db:
        for path in files:
            match_id, name, attacks, cp = _read(path)
            snaps = list(
                db.scalars(
                    select(LiveSnapshot)
                    .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
                    .order_by(LiveSnapshot.captured_at)
                )
            )
            if not snaps:
                print(f"{name}: sem fotos gravadas (match_id {match_id}), fica de fora.")
                continue

            def at(minute: int, snaps: list[LiveSnapshot] = snaps) -> LiveSnapshot | None:
                cut = [s for s in snaps if s.minute <= minute]
                return cut[-1] if cut else None

            for minute in range(WINDOW + 1, 91):
                if minute not in cp:
                    continue
                now, before = at(minute), at(minute - WINDOW)
                for i, side in enumerate(("home", "away")):
                    for formula, weights in FORMULAS.items():
                        pairs[formula][0].append(cp[minute][i])
                        pairs[formula][1].append(_value(now, side, weights) - _value(before, side, weights))
            last = snaps[-1]
            minutes = max(1, min(90, last.minute))
            for i, side in enumerate(("home", "away")):
                teams.append(
                    (
                        f"{name} ({'mandante' if side == 'home' else 'visitante'})",
                        attacks[i] / 90 if attacks else None,
                        live_insights.danger(last, side) / minutes,
                        _value(last, side, FORMULAS["Todos os chutes + no gol (APPM v2)"]) / minutes,
                    )
                )
    print(f"\nCorrelação com a pressão do CornerPro, minuto a minuto (janela de {WINDOW} min):")
    for formula, (cp_values, ours) in pairs.items():
        print(f"  {formula}: {np.corrcoef(cp_values, ours)[0, 1]:.2f}")
    print("\nAPPM no jogo: CornerPro (ataques perigosos / 90) × APPM próprio × APPM v2")
    for name, cp_appm, own, v2 in teams:
        cp_text = f"{cp_appm:.2f}" if cp_appm is not None else "—"
        print(f"  {name}: {cp_text} × {own:.2f} × {v2:.2f}")
    print("\nCorte sugerido: o valor de cada fórmula que separa os times com APPM 1+ no CornerPro dos demais.")
    for label, idx in (("APPM próprio", 2), ("APPM v2", 3)):
        known = [t for t in teams if t[1] is not None]
        above = [t[idx] for t in known if t[1] >= 1]
        below = [t[idx] for t in known if t[1] < 1]
        if above and below:
            ok = min(above) > max(below)
            print(
                f"  {label}: menor dos 1+ = {min(above):.2f}, maior dos demais = {max(below):.2f} "
                f"({'separa' if ok else 'não separa'})"
            )


if __name__ == "__main__":
    main()
