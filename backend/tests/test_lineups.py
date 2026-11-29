"""Estratégia da escalação: indica o time com 2+ desfalques a menos; sem dado ou diferença pequena, não indica."""

import gzip
import json
from datetime import UTC, datetime

from intellisports.evaluation.dataset import MatchInfo
from intellisports.forecasting import lineups


def _info(match_id: int) -> MatchInfo:
    kickoff = datetime(2024, 3, 2, 15, tzinfo=UTC)
    return MatchInfo(
        id=match_id, league="EPL", season="2023/24", kickoff_utc=kickoff, decision_utc=kickoff, home_team_id=1,
        away_team_id=2, home="A", away="B", round=20, rounds_total=38, pre_closing={},
    )  # fmt: skip


def test_picks_the_fuller_side(tmp_path, monkeypatch):
    path = tmp_path / "f.json.gz"
    path.write_bytes(gzip.compress(json.dumps({"1": [0, 3], "2": [2, 0], "3": [1, 2]}).encode()))
    data = lineups._features.__wrapped__(path)  # lê o arquivo de teste sem usar o cache do real
    monkeypatch.setattr(lineups, "_features", lambda: data)
    model = lineups.LineupModel(min_gap=2)
    assert model.predict(_info(1)).picks == {"1x2": "home"}
    assert model.predict(_info(2)).picks == {"1x2": "away"}
    assert model.predict(_info(3)) is None  # diferença de 1
    assert model.predict(_info(4)) is None  # sem escalação
