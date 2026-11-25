"""Registra (se ainda não existir) e roda um teste do Avaliador a partir de um arquivo JSON.

Uso (dentro do container da API):
    docker compose exec api-dev python scripts/run_trial.py trials/controle_favorito.json

O arquivo tem: name, hypothesis, expected_result (opcional) e config (ver intellisports/evaluation/config.py).
O teste fica registrado para o primeiro usuário (o sistema é pessoal).
"""

import json
import sys
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.evaluation import trials
from intellisports.evaluation.config import TrialConfig
from intellisports.models import User


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 1
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    config = TrialConfig.model_validate(spec["config"])
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        user = db.scalar(select(User).order_by(User.created_at).limit(1))
        if user is None:
            print("Crie a conta no painel antes.", file=sys.stderr)
            return 1
        trial, created = trials.register(
            db, user.id, spec["name"], spec["hypothesis"], config, spec.get("expected_result")
        )
        print(
            f"{'Registrado' if created else 'Já registrado'}: {trial.name} ({trial.kind}); "
            f"N = {trials.trial_count(db, user.id)}"
        )
        run = trials.start_run(db, trial)
        run = trials.execute(db, trial, run)
        if run.status != "done" or run.report is None:
            print(f"Falhou: {run.error_code}", file=sys.stderr)
            return 1
        print(json.dumps(run.report["verdict"], ensure_ascii=False, indent=2))
        betting = run.report["betting"]
        if betting.get("bets"):
            keys = ("bets", "roi", "roi_ci", "hit_rate", "average_odd", "max_drawdown", "psr", "dsr")
            print(json.dumps({k: betting.get(k) for k in keys}, ensure_ascii=False, indent=2))
            print(json.dumps(betting["clv"], ensure_ascii=False, indent=2))
        print(
            json.dumps(
                {m: {k: v for k, v in s.items() if k != "calibration"} for m, s in run.report["forecast"].items()},
                ensure_ascii=False,
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
