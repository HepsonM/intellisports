"""Hack v3 (aprovado pelo usuário em 19/12/2026, depois das duas rodadas do analista).

Duas regras novas, que valem só daqui para frente (cada uma +1 no N):

- Over HT v3: 22'–35', time em foco empatando ou perdendo por 1, pico de pressão 70+ (um minuto), sem um a menos,
  odd 1,70+; sem posse, sem APPM, sem CG e sem chute recente (o analista não viu ganho nessas condições).
- Over FT v3: igual, na janela 78'–82' (a odd do "mais um gol" chega a ~2,00), com aborto se sair gol na janela.

Desliga o Over FT v2 (odd 1,70 aos 60'–65' quase não existe) e as duas regras de escanteio limite (a escada de 3 vias
da casa só tem preço na linha "total do momento" quando a contagem dela está atrás da nossa: defeito de medição). O
Over HT v2 segue ativo, lado a lado com o v3.

    docker compose exec api-dev python scripts/register_hack_v3.py [--register]

Depois de registrar, reiniciar o coletor.
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts

BASE = {81: ("Hack v3 Over HT · pico 70", 22, 35), 83: ("Hack v3 Over FT · pico 70", 78, 82)}
TURN_OFF = [83, 85, 86]
UPDATE = {
    "min_possession_total": 0.0,
    "min_appm_total": 0.0,
    "min_cg_total": 0,
    "recent_shots_on_or": 0,
    "recent_appm_or": 0.0,
    "min_corners_5": 0,
    "min_appm_10": 0.0,
    "pressure_side": "either",
    "pressure_min": 70.0,
    "pressure_minutes": 1,
    "focus_score": "level_or_behind_1",
    "red_card": "focus_not_down",
    "min_odd": 1.7,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as regras (sem isso, só mostra)")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        now = datetime.now(UTC)
        new = []
        for rule_id, (name, start, end) in BASE.items():
            base = db.get(AlertRule, rule_id)
            if base is None:
                raise SystemExit(f"Regra {rule_id} não existe.")
            update = {**UPDATE, "minute_from": start, "minute_to": end, "no_goal_from": start, "no_goal_to": end}
            config = alerts.RuleConfig.model_validate({**base.config, **update})
            hypothesis = (
                f"Hack v3, a partir da regra {rule_id} ({base.name}), aprovado pelo usuário em 19/12/2026 depois do "
                f"analista (replay de 427 jogos, 25/11–19/12): janela {start}'–{end}', time em foco empatando ou "
                "perdendo por 1, pico de pressão 70+, sem um a menos, odd 1,70+; sem posse nem APPM (não acrescentaram "
                "nada no replay). No replay o pico 70 ficou ~10 pts acima da casa nas duas metades, sem significância "
                "(p 0,09–0,13, entre 255 variações): é candidato, não achado. Vale só daqui para frente. Critério "
                "registrado:" + base.hypothesis.split("Critério registrado:")[-1]
            )
            print(f"{name}:")
            for line in alerts.explain(config):
                print("  -", line)
            new.append(AlertRule(user_id=base.user_id, created_at=now, name=name, hypothesis=hypothesis,
                                 config=config.model_dump(), active=True))  # fmt: skip
        off = list(db.scalars(select(AlertRule).where(AlertRule.id.in_(TURN_OFF), AlertRule.active.is_(True))))
        print(f"\nDesligar {len(off)} regras: {', '.join(f'{r.id} ({r.name})' for r in off)}")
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
