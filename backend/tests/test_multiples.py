"""Múltiplas pré-live de valor: pernas com valor pelo modelo, 2 ou 3 jogos em 3 h, odd total acima da justa (+10%),
congelada 70 min antes do primeiro apito, perde com uma perna perdida e ganha com todas, prévia antes disso."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import LineProjection, LiveSnapshot, Match, MultipleEntry, PrematchOdds, Team
from intellisports.services import multiples

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def _game(db, n, kickoff, over15=(1.40, 2.9)):
    home, away = Team(country="England", name=f"H{n}"), Team(country="England", name=f"A{n}")
    db.add_all([home, away])
    db.flush()
    match = Match(
        league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
        status="scheduled", source="football_data_org",
    )  # fmt: skip
    db.add(match)
    db.flush()
    for market, lam in (("home_goals", 2.0), ("away_goals", 1.4)):  # total esperado 3,4: mais de 1,5 ~85%
        db.add(
            LineProjection(
                match_id=match.id,
                market=market,
                computed_at=NOW,
                lam=lam,
                alpha=0.0,
                league_mean=1.4,
                referee=None,
                referee_games=0,
                h2h_games=0,
                factors={},
            )  # fmt: skip
        )
    over, under = over15
    prices = {"goals_ou_books": {"pinnacle": {"1.5": {"over": over, "under": under}}}}  # casa ~67%: valor no mais
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=NOW, books=5, prices=prices))
    db.commit()
    return match


def test_value_legs_close_in_time_frozen_70_minutes_before_and_settled(session_factory, monkeypatch):
    monkeypatch.setattr(multiples, "ACTIVE", tuple(multiples.FAMILIES))  # a mecânica, com gols
    with session_factory() as db:
        games = [_game(db, i, NOW + timedelta(minutes=60 + 30 * i)) for i in range(3)]
        _game(db, 9, NOW + timedelta(hours=6))  # fora da janela de 3 h
        _game(db, 8, NOW + timedelta(minutes=80), over15=(1.15, 6.0))  # casa ~84%: sem valor e odd baixa
        view = multiples.view(db, NOW - timedelta(hours=1))
        goals = next(p for p in view["previews"] if p["family"] == "goals")
        # 2 pernas têm a maior chance combinada entre as que passam (odd 1,96, valor > +10%).
        assert len(goals["legs"]) == 2 and goals["odd"] == pytest.approx(1.96, abs=1e-3)
        assert goals["value"] >= 0.10 and goals["fair_odd"] < goals["odd"]
        assert multiples.freeze(db, NOW - timedelta(hours=1)) == 0  # ainda prévia
        assert multiples.freeze(db, NOW) == 1
        row = db.query(MultipleEntry).one()
        assert row.family == "goals" and {leg["match_id"] for leg in row.legs} <= {g.id for g in games}
        first = db.get(Match, row.legs[0]["match_id"])
        end = first.kickoff_utc + timedelta(minutes=112)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=first.id,
                captured_at=end,
                status="FT",
                minute=90,
                extra=None,
                home_goals=0,
                away_goals=1,
                stats={},
            )  # fmt: skip
        )
        db.commit()
        multiples.settle(db, end + timedelta(minutes=16))
        db.refresh(row)
        assert row.profit == -1.0 and row.settled_at is not None  # perdeu uma perna: perdeu a múltipla


def test_all_legs_won_pays_the_total_odd(session_factory, monkeypatch):
    monkeypatch.setattr(multiples, "ACTIVE", tuple(multiples.FAMILIES))  # a mecânica, com gols
    with session_factory() as db:
        games = [_game(db, i, NOW + timedelta(minutes=60 + 30 * i)) for i in range(2)]
        multiples.freeze(db, NOW)
        row = db.query(MultipleEntry).one()
        for g in games:
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=g.id,
                    captured_at=g.kickoff_utc + timedelta(minutes=30),
                    status="1H",
                    minute=30,
                    extra=None,
                    home_goals=1,
                    away_goals=1,
                    stats={},
                )  # fmt: skip
            )
        db.commit()
        multiples.settle(db, NOW + timedelta(hours=2))  # "mais de 1,5" já garantido ao vivo nas duas
        db.refresh(row)
        assert row.profit == pytest.approx(1.40**2 - 1, abs=1e-3)


def test_likely_but_badly_priced_combination_is_not_value():
    legs = [
        {"kickoff": "2026-11-29T15:15:00+00:00", "odd": 1.19, "model": 0.79, "market_prob": 0.78},
        {"kickoff": "2026-11-29T17:00:00+00:00", "odd": 1.21, "model": 0.82, "market_prob": 0.80},
    ]
    assert multiples.best_combo(legs) is None  # odd 1,44 contra justa 1,54: valor −6%


def test_only_corner_and_frequency_multiples_while_the_goal_model_is_rejected():
    assert multiples.ACTIVE == ("corners", "team_scores", "over15", "over25", "value")


def _team_game(db, n, kickoff, home_scored, away_scored, home_odds=(1.30, 3.40), away_odds=(1.45, 2.70)):
    """Jogo futuro com 10 jogos passados de cada time no mesmo mando (mandante marcou em `home_scored` deles)."""
    home, away = Team(country="England", name=f"TH{n}"), Team(country="England", name=f"TA{n}")
    other = Team(country="England", name=f"TO{n}")
    db.add_all([home, away, other])
    db.flush()
    for i in range(10):
        when = kickoff - timedelta(days=7 * (i + 1))
        db.add_all([
            Match(league="EPL", season=f"s{i}", kickoff_utc=when, home_team_id=home.id, away_team_id=other.id,
                  status="finished", source="football_data_org", home_goals=1 if i < home_scored else 0, away_goals=0),
            Match(league="EPL", season=f"s{i}", kickoff_utc=when + timedelta(hours=1), home_team_id=other.id,
                  away_team_id=away.id, status="finished", source="football_data_org", home_goals=0,
                  away_goals=1 if i < away_scored else 0),
        ])  # fmt: skip
    match = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
                  status="scheduled", source="football_data_org")  # fmt: skip
    db.add(match)
    db.flush()
    prices = {
        "home_goals_books": {"bet365": {"0.5": {"over": home_odds[0], "under": home_odds[1]}}},
        "away_goals_books": {"bet365": {"0.5": {"over": away_odds[0], "under": away_odds[1]}}},
    }
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=NOW, books=5, prices=prices))
    db.commit()
    return match


def test_team_scores_multiple_needs_registration_close_kickoffs_and_fixed_stake(session_factory):
    from intellisports.models import ProtocolRegistration, User

    with session_factory() as db:
        a = _team_game(db, 1, NOW + timedelta(minutes=60), home_scored=10, away_scored=3, home_odds=(1.45, 2.70))
        b = _team_game(db, 2, NOW + timedelta(minutes=60), home_scored=9, away_scored=9, home_odds=(1.42, 2.80))
        _team_game(db, 3, NOW + timedelta(minutes=75), home_scored=8, away_scored=8)  # ninguém com 9+
        _team_game(db, 4, NOW + timedelta(hours=3), home_scored=10, away_scored=10)  # fora da janela de 1 h
        assert multiples.freeze(db, NOW) == 0  # sem registro, nada
        user = User(email="u@x.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.flush()
        assert multiples.register_team_scores(db, user.id, NOW - timedelta(days=1))
        assert not multiples.register_team_scores(db, user.id, NOW)  # uma vez só
        keys = {r.key for r in db.query(ProtocolRegistration)}
        assert keys == {multiples.TEAM_SCORES_KEY, multiples.TEAM_EXPLORATION_KEY}
        assert all(r.protocol["counts_in_n"] for r in db.query(ProtocolRegistration))
        assert multiples.freeze(db, NOW) == 1
        row = db.query(MultipleEntry).one()
        assert row.family == "team_scores" and {leg["match_id"] for leg in row.legs} == {a.id, b.id}
        # Jogo b: os dois lados passam; fica o de maior chance da casa (mandante, odd 1,42 contra 1,45 do visitante).
        assert {(leg["match_id"], leg["market"]) for leg in row.legs} == {(a.id, "home_goals"), (b.id, "home_goals")}
        assert row.odd == pytest.approx(1.45 * 1.42, abs=1e-3) and row.odd >= 2.0
        for g in (a, b):
            db.add(LiveSnapshot(source="api_football", match_id=g.id, captured_at=g.kickoff_utc + timedelta(minutes=20),
                                status="1H", minute=20, extra=None, home_goals=1, away_goals=0, stats={}))  # fmt: skip
        db.commit()
        multiples.settle(db, NOW + timedelta(hours=1, minutes=30))
        db.refresh(row)
        assert row.profit == pytest.approx(1.45 * 1.42 - 1, abs=1e-3)  # o mandante já marcou nos dois: ganhou


def _over_game(db, n, kickoff, home_two_plus, away_two_plus, over15=(1.30, 3.40), over05=(1.06, 9.0)):
    """Jogo futuro com 10 jogos passados de cada time no mesmo mando; `*_two_plus` deles com 2+ gols (outros 1 × 0)."""
    home, away = Team(country="England", name=f"OH{n}"), Team(country="England", name=f"OA{n}")
    other = Team(country="England", name=f"OO{n}")
    db.add_all([home, away, other])
    db.flush()
    for i in range(10):
        when = kickoff - timedelta(days=7 * (i + 1))
        db.add_all([
            Match(league="EPL", season=f"s{i}", kickoff_utc=when, home_team_id=home.id, away_team_id=other.id,
                  status="finished", source="football_data_org", home_goals=1,
                  away_goals=1 if i < home_two_plus else 0),
            Match(league="EPL", season=f"s{i}", kickoff_utc=when + timedelta(hours=1), home_team_id=other.id,
                  away_team_id=away.id, status="finished", source="football_data_org", home_goals=1,
                  away_goals=1 if i < away_two_plus else 0),
        ])  # fmt: skip
    match = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
                  status="scheduled", source="football_data_org")  # fmt: skip
    db.add(match)
    db.flush()
    books = {"1.5": {"over": over15[0], "under": over15[1]}, "0.5": {"over": over05[0], "under": over05[1]}}
    prices = {"goals_ou_books": {"pinnacle": books}}
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=NOW, books=5, prices=prices))
    db.commit()
    return match


def test_goals_multiple_same_ruler_80_percent_and_odds_band(session_factory):
    from intellisports.models import User

    with session_factory() as db:
        a = _over_game(db, 1, NOW + timedelta(minutes=60), 9, 7, over15=(1.30, 3.40))  # média 80%: entra
        b = _over_game(db, 2, NOW + timedelta(minutes=65), 8, 9, over15=(1.33, 3.20))  # 85%: entra
        c = _over_game(db, 3, NOW + timedelta(minutes=70), 10, 10, over15=(1.38, 3.00))  # 100%: entra
        _over_game(db, 4, NOW + timedelta(minutes=60), 8, 7)  # 75%: fora
        _over_game(db, 5, NOW + timedelta(minutes=60), 10, 10, over15=(1.10, 6.0))  # odd abaixo de 1,15: fora
        assert multiples.freeze(db, NOW) == 0  # sem registro, nada
        user = User(email="o@x.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.flush()
        assert multiples.register_over15(db, user.id, NOW - timedelta(days=1))
        assert not multiples.register_over15(db, user.id, NOW)
        legs = multiples.legs(db, "over15", NOW, set())
        assert {leg["match_id"] for leg in legs} == {a.id, b.id, c.id}
        assert all(leg["line"] == 1.5 for leg in legs)  # o +0,5 a 1,06 fica abaixo da faixa
        combo = multiples.best_team_combo(legs, multiples.OVER15_TOTAL_ODDS)
        assert combo is not None and len(combo) == 3  # duas pernas não chegam a 2,00
        total = 1.30 * 1.33 * 1.38
        assert 2.0 <= total <= 3.0


def test_over25_v2_has_its_own_registration_and_no_odds_limit(session_factory, monkeypatch):
    from intellisports.models import User

    with session_factory() as db:
        user = User(email="o25@x.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.flush()
        assert multiples.register_over15(db, user.id, NOW - timedelta(days=1), "over25")
        assert multiples.REGISTRATION_KEY["over25"] == multiples.OVER25_V2_KEY
        assert multiples.legs(db, "over15", NOW, set()) == []  # a over15 continua sem registro neste banco
        game = _over_game(db, 7, NOW + timedelta(minutes=60), 10, 10)
        row = db.get(PrematchOdds, (game.id, "api_football_early"))
        row.prices = {"goals_ou_books": {"pinnacle": {"2.5": {"over": 1.95, "under": 1.90}}}}
        db.commit()
        monkeypatch.setattr(multiples, "_over_rate", lambda *_: 0.65)
        legs = multiples._over15_leg_options(db, game, (2.5,), multiples.LEG_ODDS_OF["over25"], 0.65)
        assert [leg["odd"] for leg in legs] == [1.95]  # sem limite de odd na v2
        assert multiples._over15_leg_options(db, game, (2.5,)) == []  # com a faixa 1,15–1,40 e 80%, ficaria de fora
        assert multiples.MIN_RATE_OF["over25"] == 0.65
        assert multiples.best_team_combo([*legs, {**legs[0], "match_id": 99}], multiples.TOTAL_ODDS_OF["over25"])


def _journal(db, n, kickoff, odd, model, market="cards_ah"):
    from intellisports.models import PreliveJournalEntry

    home, away = Team(country="England", name=f"VH{n}"), Team(country="England", name=f"VA{n}")
    db.add_all([home, away])
    db.flush()
    m = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
              status="scheduled", source="football_data_org")  # fmt: skip
    db.add(m)
    db.flush()
    db.add(PreliveJournalEntry(match_id=m.id, market=market, line=-0.5, side="home", selection_label="x", odd=odd,
                               book="pinnacle", model=model, market_prob=model - 0.06, edge=0.06, kickoff=kickoff,
                               decided_at=kickoff - timedelta(minutes=70)))  # fmt: skip
    db.flush()
    return m


def test_value_multiple_uses_frozen_journal_legs_after_registration(session_factory):
    from intellisports.models import User

    with session_factory() as db:
        a = _journal(db, 1, NOW + timedelta(minutes=50), odd=1.50, model=0.70)
        b = _journal(db, 2, NOW + timedelta(minutes=65), odd=1.80, model=0.62)
        _journal(db, 3, NOW + timedelta(minutes=40), odd=2.20, model=0.55)  # com qualquer outra, passa de 3,00
        _journal(db, 4, NOW - timedelta(minutes=5), odd=1.45, model=0.72)  # já começou
        db.commit()
        assert multiples._combo(db, "value", NOW) is None  # sem registro, nada
        user = User(email="v@x.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.flush()
        assert multiples.register_value(db, user.id, NOW - timedelta(days=1))
        assert not multiples.register_value(db, user.id, NOW)
        assert multiples.freeze(db, NOW) == 1
        row = db.query(MultipleEntry).filter_by(family="value").one()
        assert {leg["match_id"] for leg in row.legs} == {a.id, b.id}
        assert row.odd == pytest.approx(1.50 * 1.80, abs=1e-3)
        assert multiples.freeze(db, NOW + timedelta(minutes=1)) == 0  # cada jogo em uma múltipla só


def test_value_multiple_settles_like_the_house_with_half_results():
    row = MultipleEntry(family="value", decided_at=NOW, first_kickoff=NOW, legs=[], odd=2.7, model_prob=0.4,
                        market_prob=0.35)  # fmt: skip
    half_won = [{"odd": 1.5, "result": "won", "factor": 1.25}, {"odd": 1.8, "result": "won", "factor": 1.8}]
    assert multiples._settle_by_factor(row, half_won, NOW) == 1
    assert row.profit == pytest.approx(1.25 * 1.8 - 1)
    row = MultipleEntry(family="value", decided_at=NOW, first_kickoff=NOW, legs=[], odd=2.7, model_prob=0.4,
                        market_prob=0.35)  # fmt: skip
    half_lost = [{"odd": 1.5, "result": "lost", "factor": 0.5}, {"odd": 1.8, "result": None}]
    assert multiples._settle_by_factor(row, half_lost, NOW) == 0  # meia derrota: espera a outra perna
    half_lost[1].update(result="won", factor=1.8)
    assert multiples._settle_by_factor(row, half_lost, NOW) == 1
    assert row.profit == pytest.approx(0.5 * 1.8 - 1)
    row = MultipleEntry(family="value", decided_at=NOW, first_kickoff=NOW, legs=[], odd=2.7, model_prob=0.4,
                        market_prob=0.35)  # fmt: skip
    assert multiples._settle_by_factor(row, [{"odd": 1.5, "result": "lost", "factor": 0.0}, {"odd": 1.8}], NOW) == 1
    assert row.profit == -1.0
