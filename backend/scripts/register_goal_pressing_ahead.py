"""Hack Over FT · pressiona ganhando (aprovado pelo usuário em 28/12/2026, depois da 11ª rodada do analista).

O levantamento descritivo (`survey_goal_windows.py`) mostrou que, do 75' ao fim, sai gol em 71% dos jogos em que o time
com pressão 55+ já está ganhando, contra 52% no geral. No replay contra a odd (`analyze_goals_round11.py`, 566 jogos
desde 25/11): 176 entradas, 92 acertos contra 84,0 previstos pela casa sem margem (52% contra 48%), +3,4 u; descoberta
+5 pts (p 0,21) e conferência +4 pts (p 0,17). Não cumpriu o critério da exploração e foi escolhida depois do
levantamento: candidata, não achado. Vale só daqui para frente (+1 no N).

Regra: a partir da 88 ("mais um gol" na linha limite até o fim, sem um a menos, uma por jogo), com entrada no 75'–85',
o time com pressão 55+ no minuto e ganhando (qualquer diferença), odd 1,40+, sem o aborto por gol. A 88 continua ativa.

    docker compose run --rm --no-deps api-dev python scripts/register_goal_pressing_ahead.py [--register]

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

BASE_RULE = 88
NAME = "Hack Over FT · pressiona ganhando (75'–85')"
UPDATE = {
    "minute_from": 75,
    "minute_to": 85,
    "no_goal_from": None,
    "no_goal_to": None,
    "pressure_side": "either",
    "pressure_min": 55.0,
    "pressure_minutes": 1,
    "focus_score": "ahead",
    "min_odd": 1.4,
}
CRITERION = (
    "Critério registrado: 100 entradas com odd, lucro médio por entrada > 0 com p < 0,05 (teste t unilateral) e acerto "
    "acima da casa sem margem; prazo 31/05/2027."
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava a regra (sem isso, só mostra)")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        base = db.get(AlertRule, BASE_RULE)
        if base is None:
            raise SystemExit(f"Regra {BASE_RULE} não existe.")
        config = alerts.RuleConfig.model_validate({**base.config, **UPDATE})
        hypothesis = (
            f"Quem pressiona já ganhando no fim, a partir da regra {BASE_RULE} ({base.name}), aprovado pelo usuário em "
            "28/12/2026: do 75' ao 85', com o time de pressão 55+ já ganhando, sai mais um gol mais do que a casa "
            "previa (o time continua atacando e o adversário se abre). "
            "Replay de 566 jogos desde 25/11: 176 entradas, 52% contra 48% da casa; +5 pts na descoberta (p 0,21) e +4 "
            "na conferência (p 0,17). Escolhida depois do levantamento descritivo: candidata, não achado. Vale só "
            "daqui para frente, ao lado da regra de origem. " + CRITERION
        )
        print(f"{NAME}:")
        for line in alerts.explain(config):
            print("  -", line)
        if not args.register:
            print("\nNada gravado (falta --register).")
            return
        now = datetime.now(UTC)
        before = trials.trial_count(db, base.user_id)
        rule = AlertRule(user_id=base.user_id, created_at=now, name=NAME, hypothesis=hypothesis,
                         config=config.model_dump(), active=True)  # fmt: skip
        db.add(rule)
        db.commit()
        print(f"\nRegra gravada ({rule.id}). N de tentativas: {before} → {trials.trial_count(db, base.user_id)}.")


if __name__ == "__main__":
    main()
