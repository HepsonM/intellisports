"""Bancas por estratégia: saldo com aposta fixa de R$ 10, só entradas liquidadas da temporada, ranking pelo saldo,
margem de erro e rótulo de confiança, marca de reprovado no histórico, e "zerar" abre temporada nova sem apagar."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import MultipleEntry
from intellisports.services import strategies

NOW = datetime(2026, 11, 28, 18, 0, tzinfo=UTC)


def _entry(i, origin, market, profit, when, **extra):
    return {
        "origin": origin, "status": "settled", "profit": profit, "descriptive": False, "market": market,
        "decided_at": when.isoformat(), "kickoff": when.isoformat(), "odd": 2.0, "market_prob": 0.5, "clv": None,
        "study_key": extra.get("study_key"), "study_name": extra.get("study_name"),
    }  # fmt: skip


def test_ranking_sums_settled_entries_with_flat_stake(session_factory, monkeypatch):
    rows = [
        _entry(1, "journal", "cards", 1.0, NOW),
        _entry(2, "journal", "home_cards", -1.0, NOW),
        _entry(3, "journal", "home_cards", 0.8, NOW),
        {**_entry(4, "journal", "goals_ou", -1.0, NOW), "descriptive": True},  # o diário é sempre descritivo
        _entry(5, "study", "shots_on", 1.0, NOW, study_key="line_value_shots_on_v1", study_name="Chutes"),
        _entry(6, "journal", "cards", 5.0, NOW - timedelta(days=30)),  # antes da temporada: fora
        {**_entry(7, "journal", "cards", 1.0, NOW), "status": "pending", "profit": None},
    ]
    monkeypatch.setattr(strategies.entries, "listing", lambda db, user_id: {"entries": rows})
    with session_factory() as db:
        db.add(MultipleEntry(family="corners", decided_at=NOW, first_kickoff=NOW, legs=[], odd=2.5, model_prob=0.45,
                             market_prob=0.4, profit=1.5, settled_at=NOW))  # fmt: skip
        db.commit()
        view = strategies.ranking(db, uuid.uuid4(), NOW)
        by_key = {s["key"]: s for s in view["strategies"]}
        cards = by_key["journal:cartoes"]
        assert cards["entries"] == 3 and cards["bankroll"] == pytest.approx(1000 + 10 * 0.8)
        assert cards["confidence"] == "small" and cards["roi_ci"] is not None
        assert by_key["journal:gols"]["note"] and by_key["journal:gols"]["bankroll"] == 990
        assert not any(k.startswith("study:") for k in by_key)  # estudos: total só na regra de parada (opção A)
        assert by_key["multiple:corners"]["bankroll"] == 1015 and by_key["multiple:corners"]["note"] is None
        assert by_key["journal:resultado"]["entries"] == 0  # aparece mesmo sem entradas
        keys = [x["key"] for x in view["strategies"]]
        assert keys.index("journal:escanteios") < keys.index("journal:cartoes")  # ordem fixa por família, não saldo
        assert view["strategies"][-1]["paused"]  # paradas (modelo de gols reprovado) no fim
        assert "position" not in view["strategies"][0]
        strategies.new_season(db, NOW + timedelta(hours=1), "teste")
        after = strategies.ranking(db, uuid.uuid4(), NOW + timedelta(hours=1))
        assert all(s["entries"] == 0 for s in after["strategies"])
        assert after["season"]["note"] == "teste"
        # A temporada anterior e o histórico completo continuam consultáveis: zerar não apaga nada.
        first = strategies.ranking(db, uuid.uuid4(), NOW, season_id=view["season"]["id"])
        assert {s["key"]: s for s in first["strategies"]}["journal:cartoes"]["entries"] == 3
        everything = strategies.ranking(db, uuid.uuid4(), NOW, all_time=True)
        assert {s["key"]: s for s in everything["strategies"]}["journal:cartoes"]["entries"] == 4
