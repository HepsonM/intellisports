"""Hack Canto Asiático (pedido do usuário em 19/12/2026, depois da 3ª rodada do analista).

Duas regras novas (cada uma +1 no N), com as condições do Hack v3 (time em foco empatando ou perdendo por 1, pico de
pressão 70+, sem um a menos) e mais 1+ escanteio do time em foco nos últimos 5 minutos, sem gol desde o início da janela
do Hack, na linha principal do asiático de escanteios da casa (mercado novo `corners_asian_main*`):

- HT: 36'–39', asiático do 1º tempo (a linha costuma ser total + 1: devolve com um escanteio, ganha com dois);
- FT: 80'–84', asiático do jogo (a linha costuma ser total + 1,5: precisa de dois).

No replay, o asiático do 1º tempo com escanteio recente ficou 8–10 pts acima da casa nas duas metades (p 0,05); o pico
de pressão, sozinho, piorou o escanteio. A combinação pedida pelo usuário não foi testada: é candidata, não achado.

    docker compose exec api-dev python scripts/register_hack_corners.py [--register]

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

# regra-base: (nome, janela, início do "sem gol", mercado)
BASE = {
    81: ("Hack Canto Asiático HT", 36, 39, 22, "corners_asian_main_ht"),
    83: ("Hack Canto Asiático FT", 80, 84, 78, "corners_asian_main"),
}
UPDATE = {
    "min_possession_total": 0.0,
    "min_appm_total": 0.0,
    "min_cg_total": 0,
    "recent_shots_on_or": 0,
    "recent_appm_or": 0.0,
    "min_appm_10": 0.0,
    "min_corners_5": 1,
    "pressure_side": "either",
    "pressure_min": 70.0,
    "pressure_minutes": 1,
    "focus_score": "level_or_behind_1",
    "red_card": "focus_not_down",
    "min_odd": 1.7,
    "cooldown_minutes": 120,
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as regras (sem isso, só mostra)")
    parser.add_argument("--no-peak", action="store_true", help="versão do 1º tempo sem o pico de pressão")
    args = parser.parse_args()
    base_rules, update_all = BASE, UPDATE
    if args.no_peak:
        # Versão testada no replay (pedido do usuário no mesmo dia): sem pressão e sem odd mínima, lado a lado com a do
        # pico. No replay: 101 entradas, 58% contra 49% da casa.
        base_rules = {81: ("Hack Canto Asiático HT · sem pico", 36, 39, 22, "corners_asian_main_ht")}
        update_all = {**UPDATE, "pressure_min": 0.0, "min_odd": None}
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        now = datetime.now(UTC)
        new = []
        for rule_id, (name, start, end, quiet_from, target) in base_rules.items():
            base = db.get(AlertRule, rule_id)
            if base is None:
                raise SystemExit(f"Regra {rule_id} não existe.")
            update = {**update_all, "minute_from": start, "minute_to": end, "target": target}
            update |= {"no_goal_from": quiet_from, "no_goal_to": end}
            config = alerts.RuleConfig.model_validate({**base.config, **update})
            hypothesis = (
                f"Hack Canto Asiático, pedido do usuário em 19/12/2026 depois da 3ª rodada do analista: janela "
                f"{start}'–{end}', sem gol desde {quiet_from}', time em foco empatando ou perdendo por 1, pico "
                "de pressão 70+, sem um a menos, 1+ escanteio do time em foco nos últimos 5 min; asiático de "
                "escanteios na linha "
                "principal da casa, odd 1,70+. No replay, o asiático do 1º tempo com escanteio recente ficou 8–10 pts "
                "acima da casa nas duas metades (p 0,05); o pico de pressão sozinho piorou o escanteio; esta "
                "combinação não foi testada. Vale só daqui para frente. Critério registrado:"
                + base.hypothesis.split("Critério registrado:")[-1]
            )
            print(f"{name}:")
            for line in alerts.explain(config):
                print("  -", line)
            new.append(AlertRule(user_id=base.user_id, created_at=now, name=name, hypothesis=hypothesis,
                                 config=config.model_dump(), active=True))  # fmt: skip
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        user_id = new[0].user_id
        before = trials.trial_count(db, user_id)
        db.add_all(new)
        db.commit()
        names = ", ".join(r.name for r in db.scalars(select(AlertRule).where(AlertRule.active.is_(True))))
        print(f"\n{len(new)} regras gravadas. N de tentativas: {before} → {trials.trial_count(db, user_id)}.")
        print("Ativas:", names)


if __name__ == "__main__":
    main()
