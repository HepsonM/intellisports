"""Canto Asiático FT · favorito perdendo (aprovado pelo usuário em 28/12/2026, depois da 10ª rodada do analista).

O levantamento descritivo (`survey_corner_windows.py`) mostrou que, do 83' ao fim, sai escanteio em 82% dos jogos com o
favorito perdendo, contra 63% com ele ganhando, e que 44% dos escanteios da janela saem no acréscimo. No replay contra a
odd (`analyze_corners_round10.py`, ~580 jogos desde 25/11): 102 entradas, 56 acertos contra 46,9 previstos pela casa sem
margem (55% contra 46%), +10,4 u; descoberta +12 pts (p 0,057) e conferência +7 pts (p 0,15). Não cumpriu o critério da
exploração e foi escolhida depois do levantamento: candidata, não achado. Vale só daqui para frente (+1 no N).

Regra: a partir da 90 (linha principal do asiático de escanteios até o fim, odd 1,70+, sem um a menos, uma por jogo),
com entrada no 83'–87', o time em foco é o favorito pelas odds pré-jogo e está perdendo (qualquer diferença), sem
pressão, sem os escanteios de 5 min e sem o aborto por gol. A 90 continua ativa.

    docker compose run --rm --no-deps api-dev python scripts/register_corner_favorite_behind.py [--register]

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

BASE_RULE = 90
NAME = "Canto Asiático FT · favorito perdendo (83'–87')"
UPDATE = {
    "minute_from": 83,
    "minute_to": 87,
    "no_goal_from": None,
    "no_goal_to": None,
    "pressure_side": "favorite",
    "pressure_min": 0.0,
    "min_corners_5": 0,
    "focus_score": "behind",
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
            f"Favorito perdendo no fim, a partir da regra {BASE_RULE} ({base.name}), aprovado pelo usuário em "
            "28/12/2026: do 83' ao 87', com o favorito pelas odds pré-jogo perdendo, a linha principal do asiático de "
            "escanteios até o fim sai mais do que a casa previa (o favorito atrás no placar força escanteios, muitos "
            "no acréscimo). "
            "Replay de ~580 jogos desde 25/11: 102 entradas, 55% contra 46% da casa; +12 pts na descoberta (p 0,057) e "
            "+7 na conferência (p 0,15). Escolhida depois do levantamento descritivo: candidata, não achado. Vale só "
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
