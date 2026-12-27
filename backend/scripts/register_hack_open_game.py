"""Hack "jogo aberto" (aprovado pelo usuário em 27/12/2026, depois da 8ª rodada do especialista).

Nas entradas que ganharam, o jogo estava mais aberto: adversário mais ativo, time em foco com menos posse e menos vezes
favorito. Duas regras novas, ao lado das atuais (que continuam ativas), valendo só daqui para frente (cada uma +1 no N):

- Over HT · jogo aberto: a regra 87 + o time em foco não é o favorito pelas odds pré-jogo (sem favorito conhecido, não
  entra). No replay: 36 entradas, 64% contra 47% da casa, +14,8 pts (p 0,13) na descoberta e +18,8 (p 0,04) na
  conferência.
- Over FT · jogo aberto: a regra 88 + posse do time em foco no jogo de até 55%. No replay: 27 entradas, 59% contra 47%,
  +23,1 pts (p 0,06) e +4,4.

Escolhidas depois de ver as médias, entre 40 versões: são hipóteses, não achados.

    docker compose run --rm --no-deps api-dev python scripts/register_hack_open_game.py [--register]

Depois de registrar, reiniciar o coletor.
"""

import argparse
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.models import AlertRule
from intellisports.services import alerts

NEW: dict[int, tuple[str, dict[str, Any], str]] = {
    87: (
        "Hack v3 Over HT · jogo aberto (não favorito)",
        {"focus_not_favorite": True},
        "o time em foco não é o favorito pelas odds pré-jogo (replay: 36 entradas, 64% contra 47% da casa; +14,8 pts "
        "na descoberta, p 0,13, e +18,8 na conferência, p 0,04)",
    ),
    88: (
        "Hack v3 Over FT · jogo aberto (posse até 55%)",
        {"max_possession_total": 55.0},
        "posse do time em foco no jogo de até 55% (replay: 27 entradas, 59% contra 47% da casa; +23,1 pts na "
        "descoberta, p 0,06, e +4,4 na conferência)",
    ),
}
CRITERION = (
    "Critério registrado: 100 entradas com odd, lucro médio por entrada > 0 com p < 0,05 (teste t unilateral) e acerto "
    "acima da casa sem margem; prazo 31/05/2027."
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true", help="grava as regras (sem isso, só mostra)")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        now = datetime.now(UTC)
        new = []
        for rule_id, (name, update, why) in NEW.items():
            base = db.get(AlertRule, rule_id)
            if base is None:
                raise SystemExit(f"Regra {rule_id} não existe.")
            config = alerts.RuleConfig.model_validate({**base.config, **update})
            hypothesis = (
                f"Jogo aberto, a partir da regra {rule_id} ({base.name}), aprovado pelo usuário em 27/12/2026 depois "
                f"da 8ª rodada do especialista (replay de 557 jogos desde 25/11): a regra de origem + {why}. Nas "
                "entradas ganhas, o adversário estava mais ativo e o time em foco tinha menos posse e era menos vezes "
                "favorito (jogo lá e cá). Escolhida depois de ver as médias, entre 40 versões: candidata, não achado. "
                "Vale só daqui para frente, ao lado da regra de origem. " + CRITERION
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
        print(f"\n{len(new)} regras gravadas ({', '.join(str(r.id) for r in new)}). N de tentativas: {before} → "
              f"{trials.trial_count(db, user_id)}.")  # fmt: skip


if __name__ == "__main__":
    main()
