"""Hack v2 (pedido do usuário em 19/12/2026): menos alertas e mais filtro no funil combado.

Quatro regras no lugar das 32 ativas (Hack, Hack+P, Hack+PC, Solto e Canto Relâmpago, que são desligadas e ficam no
histórico). Cada uma parte de uma Hack original (45 Over HT, 46 Limite HT, 50 Over FT, 51 Limite FT), com:

- placar visto do time em foco: empate ou ele perdendo por 1 (nunca ganhando, nunca perdendo por 2+);
- pressão do time em foco 50+ por 3 minutos seguidos (índice de pressão próprio);
- atividade recente: 1+ chute no gol OU APPM próprio 0,50+ nos últimos 10 min;
- posse de 55%+ no jogo, além da CG e do APPM de cada tempo (como na regra original);
- não dispara se o time em foco estiver com um a menos.

Cada regra registrada soma 1 no N de tentativas (regra 7). Sem `--register`, só mostra o que seria gravado:

    docker compose exec api-dev python scripts/register_hack_v2.py
    docker compose exec api-dev python scripts/register_hack_v2.py --register

Depois de registrar, reiniciar o coletor.

`--ht-max-3` (pedido do usuário no mesmo dia): placar com até 3 gols também no 1º tempo (0 × 0, 1 × 0, 1 × 1, 2 × 1;
sempre 1 gol de diferença no máximo, com o time em foco empatando ou perdendo). Registra só Over HT e Limite HT de novo
e desliga as duas versões anteriores (75 e 76).

`--no-goal-cap` (pedido do usuário no mesmo dia): o total de gols não importa (3 × 3, 4 × 3, 4 × 4 valem); só a
diferença de no máximo 1 gol, com o time em foco empatando ou perdendo. Registra as 4 de novo sem o limite de gols e
desliga as Hack v2 ativas.
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts

BASE = {45: "Hack v2 Over HT", 46: "Hack v2 Limite HT", 50: "Hack v2 Over FT", 51: "Hack v2 Limite FT"}
TURN_OFF = [*range(37, 43), *range(45, 75)]
UPDATE = {
    "scenarios": [],
    "focus_score": "level_or_behind_1",
    "pressure_side": "either",
    "pressure_min": 50.0,
    "pressure_minutes": 3,
    "min_possession_total": 55.0,
    "red_card": "focus_not_down",
    "recent_shots_on_or": 1,
    "recent_appm_or": 0.5,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as regras (sem isso, só mostra)")
    parser.add_argument("--ht-max-3", action="store_true", help="1º tempo com até 3 gols (substitui 75 e 76)")
    parser.add_argument("--no-goal-cap", action="store_true", help="sem limite de gols no placar")
    parser.add_argument("--corners-5", action="store_true", help="escanteio do time em foco nos últimos 5 min")
    args = parser.parse_args()
    base_rules, turn_off, update = BASE, TURN_OFF, UPDATE
    if args.ht_max_3:
        base_rules = {75: "Hack v2 Over HT · até 3 gols", 76: "Hack v2 Limite HT · até 3 gols"}
        turn_off = [75, 76]
        update = {**UPDATE, "max_total_goals": 3}
    if args.no_goal_cap:
        base_rules = {77: "Hack v2 Over FT", 78: "Hack v2 Limite FT"}
        update = {**UPDATE, "max_total_goals": None}
    engine = create_engine(get_settings().database_url.get_secret_value())
    with Session(engine) as db:
        now = datetime.now(UTC)
        new = []
        if args.no_goal_cap:
            active = db.scalars(
                select(AlertRule).where(AlertRule.name.like("Hack v2 %"), AlertRule.active.is_(True))
            ).all()
            order = ("Over HT", "Limite HT", "Over FT", "Limite FT")
            base_rules = {
                r.id: "Hack v2 " + next(o for o in order if o in r.name) + " · placar livre"
                for r in sorted(active, key=lambda r: [o in r.name for o in order].index(True))
            }
            turn_off = list(base_rules)
        if args.corners_5:
            # Só as regras de escanteio (Limite HT e Limite FT): 1+ escanteio do time em foco nos últimos 5 minutos.
            limits = db.scalars(
                select(AlertRule).where(AlertRule.name.like("Hack v2 Limite %"), AlertRule.active.is_(True))
            ).all()
            base_rules = {r.id: r.name.split(" · ")[0] + " · escanteio recente" for r in limits}
            turn_off = list(base_rules)
            update = {**UPDATE, "max_total_goals": None, "min_corners_5": 1}
        for rule_id, name in base_rules.items():
            base = db.get(AlertRule, rule_id)
            if base is None:
                raise SystemExit(f"Regra {rule_id} não existe.")
            config = alerts.RuleConfig.model_validate({**base.config, **update})
            note = " Placar com até 3 gols também no 1º tempo (0 × 0, 1 × 0, 1 × 1, 2 × 1)." if args.ht_max_3 else ""
            if args.no_goal_cap or args.corners_5:
                note = " Placar livre: qualquer total de gols, com no máximo 1 gol de diferença."
            if args.corners_5:
                note += " Mais 1+ escanteio do time em foco nos últimos 5 minutos."
            hypothesis = (
                f"Hack v2, a partir da regra {rule_id} ({base.name}), pedido do usuário em 19/12/2026 para ter menos "
                "alertas e mais filtro: time em foco empatando ou perdendo por 1, pressão 50+ por 3 min, 1+ chute no "
                "gol ou APPM próprio 0,50+ nos últimos 10 min, posse de 55%+ e sem um a menos; mesma janela, CG, APPM "
                "no jogo, aborto e mercado da regra original. As regras anteriores foram desligadas."
                + note
                + " Critério registrado:"
                + base.hypothesis.split("Critério registrado:")[-1]
            )
            print(f"{name}:")
            for line in alerts.explain(config):
                print("  -", line)
            new.append(AlertRule(user_id=base.user_id, created_at=now, name=name, hypothesis=hypothesis,
                                 config=config.model_dump(), active=True))  # fmt: skip
        off = list(db.scalars(select(AlertRule).where(AlertRule.id.in_(turn_off), AlertRule.active.is_(True))))
        print(f"\nDesligar {len(off)} regras: {', '.join(str(r.id) for r in off)}")
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        user_id = new[0].user_id
        before = trials.trial_count(db, user_id)
        for rule in off:
            rule.active = False
        db.add_all(new)
        db.commit()
        print(f"\n{len(new)} regras gravadas. N de tentativas: {before} → {trials.trial_count(db, user_id)}.")


if __name__ == "__main__":
    main()
