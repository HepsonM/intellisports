"""Hack + posse + chutes no gol (pedido do usuário em 18/12/2026): as regras 45 a 54 com posse de 55%+ e 3+ chutes
no gol do time em foco no 1º tempo (45 a 49) e 5+ no fim do jogo (50 a 54).

A posse e os chutes no gol valem para o mesmo time do APPM e da CG (`alerts.check`, laço por lado). As regras 45 a 54
e as Hack+P (55 a 64) continuam ativas, para comparar as versões no fim.
Cada regra registrada soma 1 no N de tentativas (regra 7).

Sem `--register`, só mostra o que seria gravado:

    docker compose exec api-dev python scripts/register_hack_shots_on.py
    docker compose exec api-dev python scripts/register_hack_shots_on.py --register

Depois de registrar, reiniciar o coletor.
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts

BASE_RULES = range(45, 55)
HT_RULES = range(45, 50)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as regras (sem isso, só mostra)")
    args = parser.parse_args()
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        now = datetime.now(UTC)
        new = []
        for rule_id in BASE_RULES:
            base = db.get(AlertRule, rule_id)
            if base is None:
                raise SystemExit(f"Regra {rule_id} não existe.")
            config = alerts.RuleConfig.model_validate(base.config).model_copy(
                update={"min_possession_total": 55.0, "min_shots_on_total": 3 if rule_id in HT_RULES else 5}
            )
            shots_on = 3 if rule_id in HT_RULES else 5
            name = base.name.replace("Hack ", "Hack+PC ", 1)
            hypothesis = (
                f"Regra {rule_id} ({base.name}) com posse de 55%+ e {shots_on}+ chutes no gol do time em foco no jogo "
                "(o mesmo time do APPM e da CG). Pedido do usuário em 18/12/2026; a regra original segue ativa "
                "para comparar. " + "Critério registrado:" + base.hypothesis.split("Critério registrado:")[-1]
            )
            print(f"{name}: {config.model_dump(exclude_defaults=True)}")
            new.append(AlertRule(user_id=base.user_id, created_at=now, name=name, hypothesis=hypothesis,
                                 config=config.model_dump(), active=True))  # fmt: skip
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        user_id = new[0].user_id
        before = trials.trial_count(db, user_id)
        db.add_all(new)
        db.commit()
        print(f"\n{len(new)} regras gravadas. N de tentativas: {before} → {trials.trial_count(db, user_id)}.")


if __name__ == "__main__":
    main()
