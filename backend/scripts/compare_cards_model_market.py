"""Modelo de cartões contra a linha da casa, nos jogos gravados (estudo descritivo, sem apostas e fora do N).

Para cada jogo encerrado com linha de cartões: a linha pré-jogo da Pinnacle (a mais equilibrada) ou, sem ela, a
primeira linha ao vivo dos minutos 0–5 com nenhum cartão mostrado. Compara a chance do "mais" pela casa (sem margem)
com a do modelo (treinado só com jogos de dias anteriores) e com o que aconteceu (conta da casa: amarelo 1, vermelho
2, só cartões de jogadores).

A pergunta é de diagnóstico: o modelo fica sempre acima ou abaixo da casa? Diferença sistemática sugere contagem
diferente, não valor. O teste de valor de verdade precisa de pré-registro.

Uso: python scripts/compare_cards_model_market.py
"""

import sys
from pathlib import Path

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate_cards_model import load  # noqa: E402

from intellisports.config import get_settings  # noqa: E402
from intellisports.forecasting import cards  # noqa: E402
from intellisports.models import LiveOdds, LiveSnapshot, Match, PrematchOdds, Team  # noqa: E402
from intellisports.services import alerts, card_lines, odds_math  # noqa: E402

LIVE_MAX_MINUTE = 5


def book_line(db, match: Match) -> tuple[str, float, float, float] | None:
    """(origem, linha, odd do mais, odd do menos)."""
    pre = db.get(PrematchOdds, (match.id, "api_football"))
    pin = ((pre.prices or {}).get("cards_lines") or {}).get("pinnacle") if pre else None
    if pin:
        line, p = min(pin.items(), key=lambda kv: abs(kv[1]["over"] - kv[1]["under"]))
        return "Pinnacle pré-jogo", float(line), p["over"], p["under"]
    snaps = {
        s.captured_at: s
        for s in db.scalars(
            select(LiveSnapshot).where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == "api_football")
        )
    }
    for odds in db.scalars(select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at)):
        c = (odds.markets or {}).get("cards")
        if not c:
            continue
        before = [s for t, s in snaps.items() if t <= odds.captured_at]
        snap = max(before, key=lambda s: s.captured_at) if before else None
        if snap is None or snap.minute > LIVE_MAX_MINUTE or alerts.card_total(snap) > 0:
            return None
        return "ao vivo (0–5')", float(c["line"]), c["over"], c["under"]
    return None


def main() -> None:
    history = load()
    known = {g.match_id for g in history}
    factory = sessionmaker(create_engine(get_settings().database_url.get_secret_value()))
    with factory() as db:
        recorded = {m for (m,) in db.execute(select(LiveOdds.match_id).distinct())}
        recorded |= {m for (m,) in db.execute(select(PrematchOdds.match_id).distinct())}
        targets = []
        for match in db.scalars(select(Match).where(Match.id.in_(recorded), Match.status == "finished")):
            found = book_line(db, match)
            events = alerts._card_events(db, match.id)
            if found is None or not events and not match.home_yellow:
                continue
            total = alerts.card_points(events)
            targets.append((match, found, total))
        pending = [
            cards.CardGame(
                m.id, m.league, m.kickoff_utc.date(), m.home_team_id, m.away_team_id, -1, -1, None, None, m.referee
            )  # fmt: skip
            for m, _, _ in targets
            if m.id not in known
        ]
        rows = {r.game.match_id: r for r in cards.build_rows([*history, *pending])}
        first_day = min((m.kickoff_utc.date() for m, _, _ in targets), default=None)
        train = [r for r in rows.values() if r.game.home_cards >= 0 and first_day and r.game.day < first_day]
        x = np.array(cards.matrix(train, cards.FEATURES))
        y = np.array([r.game.total for r in train], dtype=float)
        model = PoissonRegressor(alpha=1e-4, max_iter=500).fit(x, y)
        alpha = card_lines.dispersion(y, model.predict(x))
        out = []
        print(f"{'jogo':38} {'liga':12} {'origem':17} linha  casa  modelo  λ  real")
        for match, (origin, line, over, under), total in sorted(targets, key=lambda t: t[0].kickoff_utc):
            row = rows.get(match.id)
            if row is None:
                continue  # copa ou liga sem histórico de cartões
            lam = float(model.predict(np.array(cards.matrix([row], cards.FEATURES)))[0])
            p_book = odds_math.fair_probabilities([over, under])[0]
            p_model = cards.negbin_over(lam, alpha, line)
            hit = total > line
            out.append((p_book, p_model, hit, lam, line))
            name = f"{db.get(Team, match.home_team_id).name} × {db.get(Team, match.away_team_id).name}"
            print(f"{name[:38]:38} {match.league:12} {origin:17} {line:4.1f}  {p_book:4.0%}  {p_model:5.0%}  "
                  f"{lam:3.1f}  {total} {'mais' if hit else 'menos'}")  # fmt: skip
        if not out:
            print("nenhum jogo de liga com linha e cartões ainda")
            return
        pb, pm, h = (np.array([o[i] for o in out], dtype=float) for i in range(3))
        print(f"\njogos: {len(out)} | chance média do mais: casa {pb.mean():.0%}, modelo {pm.mean():.0%}, "
              f"aconteceu {h.mean():.0%}")  # fmt: skip
        print(f"Brier: casa {np.mean((pb - h) ** 2):.4f} | modelo {np.mean((pm - h) ** 2):.4f} (menor é melhor)")
        print(f"modelo acima da casa em {np.mean(pm > pb):.0%} dos jogos; diferença média {np.mean(pm - pb):+.1%}")


if __name__ == "__main__":
    main()
