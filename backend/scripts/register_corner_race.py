"""Corrida aos 7 e 9 escanteios no 2º tempo (pedido do usuário em 19/12/2026, depois da 4ª rodada do analista).

Duas regras novas (cada uma +1 no N), na janela 46'–52', com o que a leitura descritiva (397 jogos, 25/11–19/12)
mostrou acima da casa, em amostras pequenas e sem conferência:

- Corrida 7: o favorito das odds pré-jogo, empatando ou perdendo, com pico de pressão 70+ no 1º tempo, odd 1,80–2,60
  (21 casos: 67% contra 45% da casa);
- Corrida 9: o time com 2+ escanteios a mais que o adversário no intervalo, empatando ou perdendo, odd 3,50–6,00
  (32 casos: 31% contra 20%). Aqui a pressão ficou de fora: com pico 70+ o acerto caiu para o da casa.

    docker compose exec api-dev python scripts/register_corner_race.py [--register]

Depois de registrar, reiniciar o coletor.
"""

import argparse
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts

COMMON: dict[str, Any] = {
    "minute_from": 46,
    "minute_to": 52,
    "pressure_min": 0.0,
    "pressure_minutes": 1,
    "focus_score": "level_or_behind",
    "target": "corner_race",
    "cooldown_minutes": 120,
}
RULES: list[tuple[str, dict[str, Any], str]] = [
    (
        "Corrida 7 · favorito pressionando",
        {"pressure_side": "favorite", "min_peak_pressure_ht": 70.0, "race_n": 7, "min_odd": 1.8, "max_odd": 2.6},
        "o favorito das odds pré-jogo, empatando ou perdendo, com pico de pressão 70+ no 1º tempo, chega primeiro a 7 "
        "escanteios (odd 1,80–2,60). Na leitura descritiva: 21 casos, 67% contra 45% da casa",
    ),
    (
        "Corrida 9 · 2+ escanteios à frente",
        {"pressure_side": "either", "min_corner_lead_ht": 2, "race_n": 9, "min_odd": 3.5, "max_odd": 6.0},
        "o time com 2+ escanteios a mais que o adversário no intervalo, empatando ou perdendo, chega primeiro a 9 "
        "escanteios (odd 3,50–6,00). Na leitura descritiva: 32 casos, 31% contra 20% da casa; com pico de pressão "
        "70+ o acerto caía para o da casa, por isso a pressão ficou de fora",
    ),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as regras (sem isso, só mostra)")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        now = datetime.now(UTC)
        base = db.get(AlertRule, 83)  # critério registrado das regras do Hack (100 entradas, prazo)
        if base is None:
            raise SystemExit("Regra 83 não existe.")
        criterion = base.hypothesis.split("Critério registrado:")[-1]
        new = []
        for name, update, text in RULES:
            config = alerts.RuleConfig.model_validate({**COMMON, **update})
            hypothesis = (
                f"Corrida aos escanteios no 2º tempo, pedido do usuário em 19/12/2026 depois da 4ª rodada do analista: "
                f"entre 46' e 52', {text}. Amostra pequena, escolhida entre dezenas de cortes e sem conferência: é "
                "candidata, não achado. Vale só daqui para frente. Critério registrado:" + criterion
            )
            print(f"{name}:")
            for line in alerts.explain(config):
                print("  -", line)
            new.append(AlertRule(user_id=base.user_id, created_at=now, name=name, hypothesis=hypothesis,
                                 config=config.model_dump(), active=True))  # fmt: skip
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        before = trials.trial_count(db, base.user_id)
        db.add_all(new)
        db.commit()
        names = ", ".join(r.name for r in db.scalars(select(AlertRule).where(AlertRule.active.is_(True))))
        print(f"\n{len(new)} regras gravadas. N de tentativas: {before} → {trials.trial_count(db, base.user_id)}.")
        print("Ativas:", names)


if __name__ == "__main__":
    main()
