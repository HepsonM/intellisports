"""Estratégia da escalação confirmada: o time mais completo (menos titulares habituais fora) contra o fechamento.

Os desfalques de cada jogo vêm de `data/lineup_features.json.gz` (`scripts/build_lineup_features.py`): titular
habitual = começou em 4 dos 5 últimos jogos do time; desfalque = titular habitual fora da escalação inicial. A
escalação sai ~1 h antes do apito, antes do fechamento; por isso o preço da aposta é o de fechamento e a pergunta é se
o time mais completo vence mais do que o fechamento da Pinnacle (sem margem) previa.
"""

import gzip
import json
from functools import cache
from pathlib import Path

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast

FEATURES = Path(__file__).resolve().parents[2] / "data" / "lineup_features.json.gz"


@cache
def _features(path: Path = FEATURES) -> dict[int, tuple[int, int]]:
    raw = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    return {int(k): (int(v[0]), int(v[1])) for k, v in raw.items()}


class LineupModel:
    def __init__(self, min_gap: int = 2) -> None:
        self.min_gap = int(min_gap)

    def predict(self, match: MatchInfo) -> Forecast | None:
        missing = _features().get(match.id)
        if missing is None:
            return None
        home, away = missing
        if away - home >= self.min_gap:
            return Forecast(picks={"1x2": "home"})
        if home - away >= self.min_gap:
            return Forecast(picks={"1x2": "away"})
        return None

    def update(self, result: MatchResult) -> None:  # a escalação de cada jogo já vem pronta (só do passado)
        return None
