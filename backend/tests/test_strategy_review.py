"""Revisão das estratégias: decomposição margem × acerto, corte automático com 100+ entradas, propostas por regras
fixas, ajustes que só apertam e aprovação que vira regra nova (a antiga desligada)."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import (
    AlertRule,
    Match,
    Notification,
    PreliveJournalEntry,
    StrategyReview,
    Team,
    User,
)
from intellisports.services import alerts, strategy_review
from intellisports.services.strategy_review import Obs, Unit

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def _rows(n: int, wins: int, house: float, odd: float, dims: dict[str, str] | None = None) -> list[Obs]:
    return [
        Obs(NOW - timedelta(hours=n - i), (odd - 1) if i < wins else -1.0, odd, house, dict(dims or {}))
        for i in range(n)
    ]


def test_loss_splits_into_margin_and_hit_rate():
    s = strategy_review.stats(_rows(100, 50, 0.5, 1.9))
    assert s["margin_units"] == pytest.approx(-5.0)  # 100 × (0,5 × 1,9 − 1)
    assert s["units"] == pytest.approx(-5.0)
    assert s["skill_units"] == pytest.approx(0.0)  # acertou o que a casa previa: o prejuízo é só a margem
    assert s["z"] == 0


def test_cut_only_with_100_entries_hit_rate_below_the_house_and_red():
    assert strategy_review.cut_due(strategy_review.stats(_rows(110, 50, 0.6, 1.6)))  # 45% contra 60%
    assert not strategy_review.cut_due(strategy_review.stats(_rows(90, 35, 0.6, 1.6)))  # amostra curta
    assert not strategy_review.cut_due(strategy_review.stats(_rows(110, 66, 0.6, 1.6)))  # igual à casa


def test_margin_only_loss_gets_the_honest_proposal_and_no_filter():
    unit = Unit("journal:cartoes", "journal", "Diário", True, _rows(120, 60, 0.5, 1.9, {"odd": "odd 1.80–2.20"}))
    s = strategy_review.stats(unit.rows)
    items = strategy_review.proposals(unit, s, strategy_review.segments(unit.rows))
    assert [p["kind"] for p in items] == ["margin"]
    assert items[0]["change"] is None


def test_segment_far_below_the_house_becomes_a_concrete_proposal():
    low = _rows(40, 8, 0.65, 1.45, {"odd": strategy_review.odd_band(1.45)})
    rest = _rows(80, 40, 0.5, 2.0, {"odd": strategy_review.odd_band(2.0)})
    unit = Unit("journal:escanteios", "journal", "Diário", True, low + rest)
    items = strategy_review.proposals(unit, strategy_review.stats(unit.rows), strategy_review.segments(unit.rows))
    segment = next(p for p in items if p["kind"] == "remove_segment")
    assert segment["dimension"] == "odd"
    assert segment["change"] == {"min_odd": 1.5}
    assert all(p["status"] == "pending" for p in items)


def test_minute_bands_cover_every_minute():
    assert strategy_review.minute_band(15) == "0'–15'"
    assert strategy_review.minute_band(16) == "16'–30'"
    assert strategy_review.minute_band(90) == "76'–90'"
    assert strategy_review.minute_band(93) == "acréscimos"


def test_adjustments_filter_candidates():
    adj = {"min_odd": 1.6, "excluded_markets": ["cards_ah"], "max_edge": 0.12}
    assert strategy_review.allows(adj, odd=1.8, market="home_cards", edge=0.06)
    assert not strategy_review.allows(adj, odd=1.5, market="home_cards", edge=0.06)
    assert not strategy_review.allows(adj, odd=1.8, market="cards_ah", edge=0.06)
    assert not strategy_review.allows(adj, odd=1.8, market="home_cards", edge=0.15)
    assert strategy_review.allows({}, odd=1.2)


def _user(db) -> User:
    user = User(email="r@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
    db.add(user)
    db.flush()
    return user


def _journal(db, n: int, wins: int) -> None:
    home, away = Team(country="England", name="A"), Team(country="England", name="B")
    db.add_all([home, away])
    db.flush()
    for i in range(n):
        kickoff = NOW - timedelta(days=1, hours=i)
        match = Match(
            league="EPL", season=f"s{i}", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
            status="finished", source="football_data_org",
        )  # fmt: skip
        db.add(match)
        db.flush()
        db.add(
            PreliveJournalEntry(
                match_id=match.id,
                market="home_cards",
                line=1.5,
                side="over",
                selection_label="mais de 1,5",
                odd=1.7,
                book="pinnacle",
                model=0.7,
                market_prob=0.58,
                edge=0.12,
                kickoff=kickoff,
                decided_at=kickoff - timedelta(hours=2),
                profit=0.7 if i < wins else -1.0,
                settled_at=kickoff,
            )  # fmt: skip
        )
    db.commit()


def test_run_cuts_the_family_reviews_it_and_stops_new_entries(session_factory, settings):
    with session_factory() as db:
        user = _user(db)
        _journal(db, 110, 45)  # 41% contra 58% previstos pela casa
        detail = strategy_review.run(db, settings, NOW)
        assert "1 cortada" in detail
        assert strategy_review.is_cut(db, "journal:cartoes")
        reviews = list(db.query(StrategyReview).filter(StrategyReview.key == "journal:cartoes"))
        assert [r.trigger for r in reviews] == ["cut"]
        assert reviews[0].llm_error == "not_configured"  # sem chave do Claude: números e propostas ficam
        assert reviews[0].facts["geral"]["entries"] == 110
        assert db.query(Notification).filter(Notification.kind == "review").count() == 1
        # Mesma semana: nada de novo; a família cortada sai da revisão semanal.
        strategy_review.run(db, settings, NOW + timedelta(hours=20))
        assert db.query(StrategyReview).filter(StrategyReview.key == "journal:cartoes").count() == 1
        view = strategy_review.view(db, user.id)
        card = next(s for s in view["strategies"] if s["key"] == "journal:cartoes")
        assert card["cut_at"] and not card["active"]
        strategy_review.restore(db, user, "journal:cartoes", NOW + timedelta(days=1))
        assert not strategy_review.is_cut(db, "journal:cartoes")


def test_approving_a_rule_proposal_registers_a_new_rule(session_factory):
    with session_factory() as db:
        user = _user(db)
        old = AlertRule(user_id=user.id, created_at=NOW, name="Regra X", hypothesis="h",
                        config=alerts.RuleConfig(minute_from=60, minute_to=85).model_dump(), active=True)  # fmt: skip
        db.add(old)
        db.flush()
        review = StrategyReview(
            user_id=user.id, key=f"rule:{old.id}", label="Regra X", created_at=NOW, trigger="weekly", facts={},
            proposals=[
                {"kind": "remove_segment", "title": "Testar sem odd baixa", "change": {"min_odd": 1.8},
                 "status": "pending"},
                {"kind": "margin", "title": "Margem", "change": None, "status": "pending"},
            ],
        )  # fmt: skip
        db.add(review)
        db.commit()
        item = strategy_review.decide(db, user, review.id, 0, True, NOW)
        assert "regra nova" in item["applied"]
        new = db.query(AlertRule).filter(AlertRule.id != old.id).one()
        assert new.config["min_odd"] == 1.8 and new.config["minute_from"] == 60 and new.active
        assert not db.get(AlertRule, old.id).active
        assert "revisão" in new.name
        with pytest.raises(strategy_review.ReviewError):
            strategy_review.decide(db, user, review.id, 0, True, NOW)
        rejected = strategy_review.decide(db, user, review.id, 1, False, NOW)
        assert rejected["status"] == "rejected"
        assert db.get(StrategyReview, review.id).proposals[1]["status"] == "rejected"


def test_family_adjustments_only_tighten(session_factory):
    with session_factory() as db:
        user = _user(db)
        for change in ({"min_odd": 1.6}, {"min_odd": 1.5}, {"max_edge": 0.2}, {"max_edge": 0.12}):
            review = StrategyReview(
                user_id=user.id, key="journal:escanteios", label="Diário", created_at=NOW, trigger="manual",
                facts={}, proposals=[{"kind": "remove_segment", "title": "t", "change": change, "status": "pending"}],
            )  # fmt: skip
            db.add(review)
            db.commit()
            strategy_review.decide(db, user, review.id, 0, True, NOW)
        assert strategy_review.adjustments(db, "journal:escanteios") == {"min_odd": 1.6, "max_edge": 0.12}
