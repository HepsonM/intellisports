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


def _row(profit, prob=0.5, clv=None, clv5=None, odd=2.0, when=NOW):
    return (when, profit, odd, prob, clv, "cards", "pinnacle", clv5)


def test_consistency_prefers_clv_near_kickoff():
    rows = [_row(1.0 if i % 2 else -1.0, clv=0.0, clv5=0.03 + 0.001 * (i % 5)) for i in range(40)]
    meter = strategies._consistency(rows)
    assert meter["consistency_basis"] == "clv" and meter["clv_meter"]["reference"] == "5min"
    assert meter["consistency"] == "above"  # preço melhor que o fechamento em todas, mesmo empatando no placar


def test_consistency_falls_back_to_hit_rate_against_the_house():
    rows = [_row(1.0 if i < 45 else -1.0) for i in range(60)] + [_row(0.0)]  # devolvida fica fora
    meter = strategies._consistency(rows)
    assert meter["consistency_basis"] == "acerto" and meter["beat"]["decided"] == 60
    assert meter["beat"]["excess"] == pytest.approx(0.25) and meter["consistency"] == "above"
    even = strategies._consistency([_row(1.0 if i % 2 else -1.0) for i in range(60)])
    assert even["consistency"] == "undetermined"  # acerta o que a casa previa: não separa de sorte
    small = strategies._consistency([_row(1.0) for _ in range(10)])
    assert small["consistency"] == "small" and small["consistency_basis"] is None


def test_consistency_keeps_each_ruler_and_flags_disagreement():
    # Preço parado (CLV ~0) não esconde o acerto acima da casa: cada régua tem o seu veredito.
    still = [_row(1.0 if i < 45 else -1.0, clv5=0.001 if i % 2 else -0.001) for i in range(60)]
    meter = strategies._consistency(still)
    assert meter["clv_meter"]["verdict"] == "undetermined" and meter["beat"]["verdict"] == "above"
    assert meter["consistency"] == "above" and meter["consistency_basis"] == "acerto"
    against = [_row(1.0 if i < 45 else -1.0, clv5=-0.03 - 0.001 * (i % 5)) for i in range(60)]
    assert strategies._consistency(against)["consistency"] == "mixed"


def test_ranking_lists_active_live_rules_and_groups_the_disabled(session_factory, monkeypatch):
    from intellisports.models import AlertRule, User

    with session_factory() as db:
        user = User(email="a@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.flush()
        on = AlertRule(user_id=user.id, created_at=NOW, name="Hack", hypothesis="h" * 12, config={}, active=True)
        off = AlertRule(user_id=user.id, created_at=NOW, name="Velha", hypothesis="h" * 12, config={}, active=False)
        db.add_all([on, off])
        db.commit()
        rows = [
            {**_entry(1, "rule", "goals_ht_limit", 1.0, NOW), "rule_id": on.id, "study_name": "Hack"},
            {**_entry(2, "rule", "goals_ht_limit", -1.0, NOW), "rule_id": off.id, "study_name": "Velha"},
        ]
        monkeypatch.setattr(strategies.entries, "listing", lambda db, user_id: {"entries": rows})
        by_key = {s["key"]: s for s in strategies.ranking(db, user.id, NOW)["strategies"]}
        assert by_key[f"rule:{on.id}"]["label"] == "Ao vivo · Hack" and not by_key[f"rule:{on.id}"]["paused"]
        assert by_key[strategies.RULES_OFF_KEY]["paused"] and by_key[strategies.RULES_OFF_KEY]["entries"] == 1
