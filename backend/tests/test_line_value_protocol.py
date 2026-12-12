"""Pré-registro do valor dos cartões: N, decisão congelada uma vez antes do apito, só Pinnacle e só com valor,
liquidação pela conta da casa, CLV contra a foto de 1 hora antes, resultado escondido até 300 e congelado."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.evaluation.trials import trial_count
from intellisports.models import LineProjection, LiveEvent, Match, PrematchOdds, Team, User
from intellisports.services import line_value_protocol as lvp
from intellisports.services.observation import ObservationError

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(minutes=50)
PIN_EARLY = {"4.5": {"over": 2.07, "under": 1.78}, "3.5": {"over": 1.46, "under": 2.63}}  # casa ~46% no mais de 4,5
PIN_CLOSE = {"4.5": {"over": 1.95, "under": 1.88}}


def _setup(db):
    user = User(email="v@exemplo.com", password_hash="x", adult_confirmed_at=NOW)
    home, away = Team(country="England", name="A"), Team(country="England", name="B")
    db.add_all([user, home, away])
    db.flush()
    match = Match(
        league="EPL", season="2026/27", kickoff_utc=KICKOFF, home_team_id=home.id, away_team_id=away.id,
        status="scheduled", source="football_data_org",
    )  # fmt: skip
    db.add(match)
    db.flush()
    # Modelo: 6 cartões esperados → mais de 4,5 bem acima dos 46% da Pinnacle.
    db.add(
        LineProjection(
            match_id=match.id,
            market="cards",
            computed_at=NOW,
            lam=6.0,
            alpha=0.06,
            league_mean=4.2,
            referee=None,
            referee_games=0,
            h2h_games=0,
            factors={},
        )  # fmt: skip
    )
    db.add(
        PrematchOdds(
            match_id=match.id,
            source="api_football_early",
            captured_at=NOW - timedelta(hours=2),
            books=5,
            prices={"cards_lines": {"pinnacle": PIN_EARLY, "bet365": {"4.5": {"over": 3.0, "under": 1.4}}}},
        )  # fmt: skip
    )
    db.commit()
    return user, match


def test_register_counts_in_n_and_only_once(session_factory):
    with session_factory() as db:
        user, _ = _setup(db)
        before = trial_count(db, user.id)
        lvp.register(db, user, NOW - timedelta(days=1))
        assert trial_count(db, user.id) == before + 1
        with pytest.raises(ObservationError):
            lvp.register(db, user, NOW)


def test_freeze_once_settle_by_bookmaker_count_and_clv(session_factory):
    with session_factory() as db:
        user, match = _setup(db)
        reg = lvp.register(db, user, NOW - timedelta(days=1))
        assert lvp.freeze(db, reg, NOW - timedelta(hours=1)) == 0  # ainda falta mais de 70 min
        assert lvp.freeze(db, reg, NOW) == 1
        entry = reg.result["entries"][0]
        # Só a Pinnacle (a Bet365 pagaria 3,0) e a entrada de maior diferença com valor.
        assert entry["market"] == "cards" and entry["side"] == "over" and entry["odd"] in (2.07, 1.46)
        assert entry["edge"] >= 0.05 and 1.4 <= entry["odd"] <= 5.0
        assert lvp.freeze(db, reg, NOW + timedelta(minutes=10)) == 0  # cada jogo uma vez

        db.add(
            PrematchOdds(
                match_id=match.id,
                source="api_football",
                captured_at=KICKOFF - timedelta(hours=1),
                books=5,
                prices={"cards_lines": {"pinnacle": {**PIN_CLOSE, "3.5": {"over": 1.40, "under": 2.80}}}},
            )  # fmt: skip
        )
        for minute, detail in [(10, "Yellow Card"), (30, "Yellow Card"), (50, "Yellow Card"), (70, "Red Card")]:
            db.add(
                LiveEvent(
                    source="api_football",
                    match_id=match.id,
                    minute=minute,
                    side="home",
                    type="Card",
                    detail=detail,
                    player=f"Jogador {minute}",
                    seen_at=KICKOFF + timedelta(minutes=minute),
                )  # fmt: skip
            )
        match.status = "finished"
        db.commit()
        assert lvp.settle(db, reg, KICKOFF + timedelta(hours=1)) == 0  # liquida só 3 h depois do apito
        assert lvp.settle(db, reg, KICKOFF + timedelta(hours=4)) == 1
        entry = reg.result["entries"][0]
        assert entry["total"] == 5  # 3 amarelos + 1 vermelho (vale 2)
        assert entry["profit"] == pytest.approx(entry["odd"] - 1)
        closing = 1.95 if entry["line"] == 4.5 else 1.40
        assert entry["clv"] == pytest.approx(entry["odd"] / closing - 1, abs=1e-4)


def test_no_entry_without_value_or_without_pinnacle(session_factory):
    with session_factory() as db:
        user, match = _setup(db)
        proj = db.get(LineProjection, (match.id, "cards"))
        proj.lam = 4.4  # modelo colado na casa nas duas linhas: sem valor
        db.commit()
        reg = lvp.register(db, user, NOW - timedelta(days=1))
        assert lvp.freeze(db, reg, NOW) == 1 and reg.result["entries"] == []
        assert reg.result["decided"] == {str(match.id): []}


def test_evaluate_and_hidden_until_target(session_factory, monkeypatch):
    good = [{"profit": 1.5, "clv": 0.03, "model": 0.55, "market_prob": 0.46} for _ in range(160)]
    good += [{"profit": -1.0, "clv": 0.01, "model": 0.55, "market_prob": 0.46} for _ in range(140)]
    assert lvp.evaluate(good, complete=True)["verdict"] == "approved"
    no_clv = [{**e, "clv": -0.02} for e in good]
    assert lvp.evaluate(no_clv, complete=True)["verdict"] == "rejected"  # lucro sem bater o fechamento não aprova
    with session_factory() as db:
        user, _ = _setup(db)
        reg = lvp.register(db, user, NOW - timedelta(days=1))
        fake = [
            {"match_id": i, "market": "cards", "kickoff": (NOW + timedelta(hours=i)).isoformat(), "profit": 0.5,
             "clv": 0.01, "model": 0.5, "market_prob": 0.45, "line": 4.5, "side": "over", "odd": 2.0}
            for i in range(299)
        ]  # fmt: skip
        reg.result = {"decided": {}, "entries": fake}
        db.commit()
        view = lvp.section(db, user.id, NOW)
        assert view["collected"] == 299 and view["result"] is None
        reg.result = {"decided": {}, "entries": [*fake, {**fake[0], "match_id": 999}]}
        db.commit()
        view = lvp.section(db, user.id, NOW)
        assert view["ready"] and view["result"]["entries"] == 300
        frozen = view["result"]
        assert lvp.section(db, user.id, NOW + timedelta(days=1))["result"] == frozen


def test_shots_on_protocol_uses_bet365_and_snapshot_shots(session_factory):
    from intellisports.models import LiveSnapshot

    with session_factory() as db:
        user, match = _setup(db)
        db.add(
            LineProjection(
                match_id=match.id,
                market="shots_on",
                computed_at=NOW,
                lam=11.0,
                alpha=0.01,
                league_mean=8.5,
                referee=None,
                referee_games=0,
                h2h_games=0,
                factors={},
            )  # fmt: skip
        )
        early = db.get(PrematchOdds, (match.id, "api_football_early"))
        early.prices = {**early.prices, "shots_on_books": {"bet365": {"9.5": {"over": 1.83, "under": 1.83}}}}
        db.commit()
        before = trial_count(db, user.id)
        reg = lvp.register(db, user, NOW - timedelta(days=1), lvp.SHOTS)
        assert trial_count(db, user.id) == before + 1
        assert lvp.freeze(db, reg, NOW) == 1
        (entry,) = reg.result["entries"]  # só chutes no gol: os cartões são do outro protocolo
        assert entry["market"] == "shots_on" and entry["side"] == "over" and entry["odd"] == 1.83
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=KICKOFF + timedelta(minutes=110),
                status="FT",
                minute=90,
                extra=None,
                home_goals=1,
                away_goals=0,
                stats={"home": {"shots_on": 6}, "away": {"shots_on": 5}},
            )  # fmt: skip
        )
        match.status = "finished"
        db.commit()
        assert lvp.settle(db, reg, KICKOFF + timedelta(hours=4)) == 1
        entry = reg.result["entries"][0]
        assert entry["total"] == 11 and entry["profit"] == pytest.approx(0.83) and entry["clv"] is None
        view = lvp.section(db, user.id, NOW, lvp.SHOTS)
        assert view["registered"] and view["collected"] == 1 and view["result"] is None
        assert lvp.section(db, user.id, NOW)["registered"] is False  # o dos cartões é outro registro


def test_team_corners_protocol_one_entry_per_game_and_side_total(session_factory):
    from intellisports.models import LiveSnapshot

    with session_factory() as db:
        user, match = _setup(db)
        for market, lam in (("home_corners", 7.5), ("away_corners", 5.0)):
            db.add(
                LineProjection(
                    match_id=match.id,
                    market=market,
                    computed_at=NOW,
                    lam=lam,
                    alpha=0.07,
                    league_mean=5.0,
                    referee=None,
                    referee_games=0,
                    h2h_games=0,
                    factors={},
                )  # fmt: skip
            )
        early = db.get(PrematchOdds, (match.id, "api_football_early"))
        early.prices = {
            **early.prices,
            "home_corners_books": {"pinnacle": {"5.5": {"over": 1.95, "under": 1.85}}},  # modelo 7,5: valor no mais
            "away_corners_books": {"pinnacle": {"3.5": {"over": 1.60, "under": 2.30}}},  # modelo 5: valor menor
        }
        db.commit()
        reg = lvp.register(db, user, NOW - timedelta(days=1), lvp.TEAM_CORNERS)
        assert lvp.freeze(db, reg, NOW) == 1
        (entry,) = reg.result["entries"]  # uma só, a de maior diferença entre os dois times
        assert entry["market"] == "home_corners" and entry["side"] == "over" and entry["line"] == 5.5
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=KICKOFF + timedelta(minutes=110),
                status="FT",
                minute=90,
                extra=None,
                home_goals=1,
                away_goals=0,
                stats={"home": {"corners": 7}, "away": {}},
            )  # fmt: skip
        )
        match.status = "finished"
        db.commit()
        assert lvp.settle(db, reg, KICKOFF + timedelta(hours=4)) == 1
        entry = reg.result["entries"][0]
        assert entry["total"] == 7 and entry["profit"] == pytest.approx(0.95)
        assert lvp.section(db, user.id, NOW, lvp.TEAM_CORNERS)["collected"] == 1


def test_settles_15_minutes_after_the_final_snapshot(session_factory):
    from intellisports.models import LiveSnapshot

    with session_factory() as db:
        user, match = _setup(db)
        reg = lvp.register(db, user, NOW - timedelta(days=1))
        lvp.freeze(db, reg, NOW)
        final = KICKOFF + timedelta(minutes=112)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=final,
                status="FT",
                minute=90,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={"home": {"yellow": 3}, "away": {"yellow": 3}},
            )  # fmt: skip
        )
        match.status = "finished"
        match.home_yellow, match.away_yellow, match.home_red, match.away_red = 3, 3, 0, 0
        db.commit()
        assert lvp.settle(db, reg, final + timedelta(minutes=5)) == 0  # folga para correções da fonte
        assert lvp.settle(db, reg, final + timedelta(minutes=16)) == 1  # sem esperar as 3 h
        reg_id = reg.id
    with session_factory() as db:  # gravado de fato (não só alterado em memória)
        from intellisports.models import ProtocolRegistration

        saved = db.get(ProtocolRegistration, reg_id)
        assert saved is not None
        assert all("profit" in e for e in saved.result["entries"])
        assert lvp.settle(db, saved, final + timedelta(minutes=30)) == 0


def test_study_entry_decided_live_does_not_count_until_the_final_whistle(session_factory):
    from intellisports.models import LiveSnapshot, ProtocolRegistration
    from intellisports.services import entries

    with session_factory() as db:
        user, match = _setup(db)
        reg = lvp.register(db, user, NOW - timedelta(days=1))
        lvp.freeze(db, reg, NOW)  # mais de 4,5 cartões
        match.status = "live"
        for minute, cards in ((30, 2), (70, 5)):
            for i in range(cards - (2 if minute == 70 else 0)):
                db.add(LiveEvent(match_id=match.id, minute=minute, side="home", type="Card", detail="Yellow Card",
                                 player=f"Jogador {minute}{i}"))  # fmt: skip
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match.id,
                    captured_at=KICKOFF + timedelta(minutes=minute + 15),
                    status="2H",
                    minute=minute,
                    extra=None,
                    home_goals=0,
                    away_goals=0,
                    stats={},
                )  # fmt: skip
            )
            db.commit()
            lvp.settle(db, reg, KICKOFF + timedelta(minutes=minute + 16))
        reg_id = reg.id
    with session_factory() as db:
        saved = db.get(ProtocolRegistration, reg_id)
        entry = saved.result["entries"][0]
        assert entry["early_profit"] == pytest.approx(1.07) and entry["decided_minute"] == 70
        assert "profit" not in entry  # não conta na amostra antes do apito final
        row = entries.listing(db, user.id, origin="study")["entries"][0]
        # Resultado de cada entrada de estudo lacrado até a regra de parada (opção A, 30/11/2026).
        assert row["status"] == "settled" and row["result_hidden"] and row["result_text"] is None


def test_stalled_snapshot_never_settles_counts(session_factory):
    """Foto parada no meio do jogo (coletor travado, 29/11/2026) não liquida: espera o CSV ou a foto final."""
    from intellisports.models import LiveSnapshot

    with session_factory() as db:
        _, match = _setup(db)
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match.id,
                captured_at=KICKOFF + timedelta(minutes=30),
                status="1H",
                minute=28,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={"home": {"corners": 3, "shots_on": 2}, "away": {"corners": 1, "shots_on": 1}},
            )  # fmt: skip
        )
        db.add(LiveEvent(source="api_football", match_id=match.id, minute=20, type="Card", detail="Yellow Card",
                         side="home"))  # fmt: skip
        match.status = "finished"
        db.commit()
        for market in ("corners", "home_corners", "shots_on", "cards"):
            assert lvp._total(db, match, market) is None
        match.home_corners, match.away_corners = 7, 5
        match.home_shots_on_target, match.away_shots_on_target = 4, 3
        match.home_yellow, match.away_yellow, match.home_red, match.away_red = 2, 1, 0, 0
        db.commit()
        assert lvp._total(db, match, "corners") == 12 and lvp._total(db, match, "home_corners") == 7
        assert lvp._total(db, match, "shots_on") == 7 and lvp._total(db, match, "cards") == 3
