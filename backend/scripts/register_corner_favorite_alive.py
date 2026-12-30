"""Canto Asiático FT · favorito perdendo · com vida (aprovado pelo usuário em 30/12/2026, depois da 13ª rodada).

Em Brisbane Roar × Perth Glory (30/12), a regra 99 entrou aos 83' com o jogo parado (nenhum chute nem escanteio de 71'
a 86', pressão 0 × 0) e perdeu. No replay (`analyze_corners_round13.py`, ~570 jogos desde 25/11), exigir 1+ chute ou
escanteio do favorito nos últimos 10 min tirou só as entradas de jogo morto: 105 entradas, 56% contra 46% da casa,
+14,1 u (a 99: 111, 55% contra 46%, +11,9 u); descoberta p 0,07 e conferência p 0,06. Não cumpriu o critério da
exploração: candidata, não achado. Vale só daqui para frente (+1 no N).

Regra: a 99 como está, mais `min_activity_10: 1` (chutes + escanteios do time em foco nos últimos 10 min). A regra
espera dentro da janela 83'–87' até a condição valer. A 99 continua ativa.

    docker compose run --rm --no-deps api-dev python scripts/register_corner_favorite_alive.py [--register]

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

BASE_RULE = 99
NAME = "Canto Asiático FT · favorito perdendo · com vida (83'–87')"
UPDATE = {"min_activity_10": 1}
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
            f"Sinal de vida, a partir da regra {BASE_RULE} ({base.name}), aprovado pelo usuário em 30/12/2026: o "
            "favorito perdendo no fim só entra se teve 1+ chute ou escanteio nos últimos 10 min (jogo morto fica de "
            "fora). Replay de ~570 jogos desde 25/11: 105 entradas, 56% contra 46% da casa, +14,1 u; descoberta p 0,07 "
            "e conferência p 0,06. Candidata, não achado. Vale só daqui para frente, ao lado da regra de origem. "
            + CRITERION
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
