"""Hack Canto Asiático HT com pressão ajustada (pedido do usuário em 20/12/2026).

"Prefiro perder a entrada, mas com pressão e ajustada, do que ser sorte." Regra nova a partir da 94 ("Hack Canto
Asiático HT · linha certa"), com as mesmas condições e mais:

- pressão 70+ do time em foco por pelo menos 2 minutos seguidos (antes, 1 minuto);
- 1+ escanteio e 1+ chute do time em foco nos últimos 5 minutos.

Mesmo critério (100 entradas). A 94 é desligada (fica no Arquivo); +1 no N.

    docker compose exec api-dev python scripts/register_corner_peak_v2.py [--register]

Antes, reiniciar o coletor com o campo novo (`min_shots_5`); depois de registrar, reiniciar de novo.
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts, replay

BASE_ID = 94
SINCE = datetime(2026, 11, 25, tzinfo=UTC)
NAME = "Hack Canto Asiático HT · pressão 2 min + canto e chute"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a regra nova e desliga a 94")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        now = datetime.now(UTC)
        base = db.get(AlertRule, BASE_ID)
        if base is None or not base.active or base.config.get("max_line_ahead") != 1.0:
            raise SystemExit("A regra-base não é a esperada (94, ativa, linha certa).")
        old = alerts.RuleConfig.model_validate(base.config)
        if old.pressure_min < 70:
            raise SystemExit("A regra-base não tem pressão 70+.")
        update = {"pressure_minutes": max(2, old.pressure_minutes), "min_corners_5": max(1, old.min_corners_5)}
        new = alerts.RuleConfig.model_validate({**old.model_dump(), **update, "min_shots_5": 1})
        for label, res in zip(("como está", "nova"), replay.replay_many(db, [old, new], SINCE, now), strict=True):
            s = res.summary()
            hit = f"{s['hit_rate']:.0%}" if s["hit_rate"] is not None else "—"
            market = f"{s['market_prob']:.0%}" if s["market_prob"] is not None else "—"
            print(f"[{label}] {s['games']} jogos, {s['with_odds']} entradas, acerto {hit} contra {market} da casa, "
                  f"{s['profit']:+.2f} u")  # fmt: skip
        for line in alerts.explain(new):
            print("  -", line)
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        before = trials.trial_count(db, base.user_id)
        hypothesis = (
            f'{NAME}, pedido do usuário em 20/12/2026 ("prefiro perder a entrada, mas com pressão e ajustada, do que '
            'ser sorte"): as condições da regra 94 com pressão 70+ por 2 minutos seguidos e 1+ escanteio e 1+ chute '
            "do time em foco nos últimos 5 min; limite ou asiático inteiro pelo total da casa. Vale só daqui para "
            "frente. Critério registrado:" + base.hypothesis.split("Critério registrado:")[-1]
        )
        db.add(AlertRule(user_id=base.user_id, created_at=now, name=NAME, hypothesis=hypothesis,
                         config=new.model_dump(), active=True))  # fmt: skip
        base.active = False
        db.commit()
        names = ", ".join(r.name for r in db.scalars(select(AlertRule).where(AlertRule.active.is_(True))))
        print(f"\nRegra gravada, 94 desligada. N: {before} → {trials.trial_count(db, base.user_id)}.")
        print("Ativas:", names)


if __name__ == "__main__":
    main()
