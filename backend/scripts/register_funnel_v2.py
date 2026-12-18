"""Versão 2 do funil combado: as regras 45 a 54 com outro corte ou outra fórmula de APPM (seção 62).

Fórmulas: `own` (APPM próprio: chutes de dentro da área + no gol + escanteios, por minuto; o que separou os times com
APPM 1+ no CornerPro nos 3 primeiros jogos, corte ~0,37) ou `shots` (APPM v2: todos os chutes + no gol, por minuto; o
que mais acompanhou a pressão minuto a minuto, mas não separou os times no jogo todo).

Pronta, mas **não registrada**: espera ~5 jogos a mais comparados com o CornerPro (`scripts/compare_cornerpro.py`)
para escolher a fórmula e o corte sem olhar resultado. Cada regra registrada soma 1 no N de tentativas (regra 7).

Sem `--register`, só mostra o que seria gravado:

    docker compose exec api-dev python scripts/register_funnel_v2.py --formula own --cut 0.37
    docker compose exec api-dev python scripts/register_funnel_v2.py --formula own --cut 0.37 --register --replace

`--replace` desliga as regras 45 a 54 (seguem no histórico e no N). Depois de registrar, reiniciar o coletor.
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts

V1_RULES = range(45, 55)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--formula", choices=("own", "shots"), required=True, help="own: APPM próprio; shots: APPM v2")
    parser.add_argument("--cut", type=float, required=True, help="APPM mínimo do time em foco no jogo, por minuto")
    parser.add_argument("--register", action="store_true", help="grava as regras (sem isso, só mostra)")
    parser.add_argument("--replace", action="store_true", help="desliga as regras 45 a 54 da versão 1")
    args = parser.parse_args()
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        now = datetime.now(UTC)
        new = []
        for rule_id in V1_RULES:
            base = db.get(AlertRule, rule_id)
            if base is None:
                raise SystemExit(f"Regra {rule_id} não existe.")
            config = alerts.RuleConfig.model_validate(base.config).model_copy(
                update={"min_appm_total": args.cut, "min_shot_rate_total": 0.0}
                if args.formula == "own"
                else {"min_appm_total": 0.0, "min_shot_rate_total": args.cut}
            )
            name = base.name.replace("Funil ", "Funil v2 ", 1)
            formula = (
                "APPM próprio (chutes de dentro da área + no gol + escanteios por minuto)"
                if args.formula == "own"
                else "APPM v2 (todos os chutes + chutes no gol por minuto)"
            )
            hypothesis = (
                f"Versão 2 da regra {rule_id}: mesmas condições, com {formula} {args.cut:.2f}+ no lugar do APPM "
                "próprio 0,33+. Fórmula e corte escolhidos pela comparação com o CornerPro (docs/fase-9-observacao.md, "
                "seção 62), sem olhar resultado. "
                + "Critério registrado:"
                + base.hypothesis.split("Critério registrado:")[-1]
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
        if args.replace:
            for rule_id in V1_RULES:
                rule = db.get(AlertRule, rule_id)
                if rule is not None:
                    rule.active = False
        db.commit()
        print(f"\n{len(new)} regras gravadas. N de tentativas: {before} → {trials.trial_count(db, user_id)}.")


if __name__ == "__main__":
    main()
