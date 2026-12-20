"""Cantos asiáticos na linha certa (pedido do usuário em 20/12/2026, Heidenheim × Braunschweig).

As regras Hack Canto Asiático entravam na linha principal da casa, qualquer que fosse: com 7 escanteios, 8,5 pede 2 a
mais. A ordem do usuário é limite (total + 0,5), depois asiático inteiro (total + 1); linha mais alta, espera dentro da
janela. O total vem da escada de 3 vias da casa (a nossa foto pode atrasar). Regra registrada não se edita: cada uma
vira uma regra nova (+1 no N), com o mesmo critério, e a antiga é desligada (fica no Arquivo).

    docker compose exec api-dev python scripts/register_corner_line_fix.py [--register]

Depois de registrar, reiniciar o coletor.
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts, replay

BASE = (89, 91)  # a 90 (FT) quase não teria linha certa em 80–84' (1 entrada em 24 dias): decisão do usuário
SINCE = datetime(2026, 11, 25, tzinfo=UTC)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as regras novas e desliga as antigas")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        now = datetime.now(UTC)
        bases = [db.get(AlertRule, rule_id) for rule_id in BASE]
        if any(b is None or not b.active or b.config.get("target") not in alerts.ASIAN_MAIN_TARGETS for b in bases):
            raise SystemExit("As regras-base não são as esperadas (ativas e de cantos asiáticos).")
        rules = [b for b in bases if b is not None]
        old = [alerts.RuleConfig.model_validate(b.config) for b in rules]
        new = [alerts.RuleConfig.model_validate({**c.model_dump(), "max_line_ahead": 1.0}) for c in old]
        results = replay.replay_many(db, old + new, SINCE, now)
        for i, base in enumerate(rules):
            for label, res in (("como está", results[i]), ("linha certa", results[i + len(rules)])):
                s = res.summary()
                hit = f"{s['hit_rate']:.0%}" if s["hit_rate"] is not None else "—"
                market = f"{s['market_prob']:.0%}" if s["market_prob"] is not None else "—"
                print(
                    f"{base.name} [{label}]: {s['games']} jogos, {s['with_odds']} entradas, {s['settled']} decididas, "
                    f"acerto {hit} contra {market} da casa, {s['profit']:+.2f} u"
                )
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        user_id = rules[0].user_id
        before = trials.trial_count(db, user_id)
        for base, config in zip(rules, new, strict=True):
            hypothesis = (
                f"{base.name} na linha certa, pedido do usuário em 20/12/2026: as mesmas condições da regra {base.id}, "
                "mas só entra no limite (total da casa + 0,5) ou no asiático inteiro (total + 1); com a linha "
                "principal mais alta, espera dentro da janela. Total pela escada de 3 vias da casa. "
                "Vale só daqui para frente. "
                "Critério registrado:" + base.hypothesis.split("Critério registrado:")[-1]
            )
            db.add(AlertRule(user_id=base.user_id, created_at=now, name=f"{base.name} · linha certa",
                             hypothesis=hypothesis, config=config.model_dump(), active=True))  # fmt: skip
            base.active = False
        db.commit()
        names = ", ".join(r.name for r in db.scalars(select(AlertRule).where(AlertRule.active.is_(True))))
        print(
            f"\n{len(new)} regras gravadas, {len(rules)} desligadas. N: {before} → {trials.trial_count(db, user_id)}."
        )
        print("Ativas:", names)


if __name__ == "__main__":
    main()
