"""Alertas com condições novas (xG, chutes, posse, vermelho, forte pressão) e com o mercado ao vivo do disparo:
odd gravada, liquidação do "próximo gol do time em foco" e de "mais gols na linha", e o resultado da regra."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import (
    AlertEvent,
    AlertRule,
    LiveEvent,
    LiveOdds,
    LiveSnapshot,
    Match,
    PrematchOdds,
    Team,
    User,
)
from intellisports.services import alerts

KICKOFF = datetime(2026, 11, 25, 20, 0, tzinfo=UTC)


@pytest.fixture
def game(session_factory):
    with session_factory() as db:
        user = User(email="a@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        home, away = Team(country="World", name="Casa"), Team(country="World", name="Fora")
        db.add_all([user, home, away])
        db.flush()
        match = Match(
            league="UCL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=home.id,
            away_team_id=away.id,
            status="live",
            source="api_football",
        )
        db.add(match)
        db.flush()
        # 70 minutos com o mandante chutando no gol a cada 2 minutos e com a bola.
        for minute in range(2, 72, 2):
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match.id,
                    captured_at=KICKOFF + timedelta(minutes=minute),
                    status="2H",
                    minute=minute,
                    extra=None,
                    home_goals=0,
                    away_goals=0,
                    stats={
                        "home": {"shots_on": minute / 2, "shots": minute, "xg": minute / 40, "possession": 62},
                        "away": {"shots_on": 0, "shots": 1, "xg": 0.05, "possession": 38},
                    },
                )
            )
        db.add(
            LiveOdds(
                match_id=match.id,
                captured_at=KICKOFF + timedelta(minutes=70),
                minute=70,
                home_goals=0,
                away_goals=0,
                blocked=False,
                markets={
                    "next_goal": {"n": 1, "home": 2.0, "none": 2.6, "away": 6.0},
                    "ou": {"line": 0.75, "over": 1.9, "under": 1.9},
                },
            )
        )
        db.commit()
        return session_factory, user.id, match.id


def rule(db, user_id, **config):
    r = AlertRule(user_id=user_id, created_at=KICKOFF, name="Teste", hypothesis="h" * 12, config=config, active=True)
    db.add(r)
    db.commit()
    return r


def test_new_conditions_and_market_recorded_at_trigger(game):
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        strict = rule(db, user_id, pressure_side="either", pressure_min=30, min_xg_10=0.2, min_possession_5=55)
        too_much = rule(db, user_id, pressure_side="either", pressure_min=30, min_xg_10=3.0)
        red = rule(db, user_id, pressure_side="either", pressure_min=30, red_card="opponent_down")
        fired = alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))
        assert [e.rule_id for e in fired] == [strict.id]  # xG alto demais e "adversário com um a menos" não disparam
        event = fired[0]
        assert event.side == "home" and event.market == "next_goal_side" and event.odd == 2.0
        assert 0.45 < event.fair < 0.5 and "odd 2.00" in event.message
        assert too_much.id and red.id


def test_open_game_conditions_max_possession_and_not_favorite(game):
    """Jogo aberto (27/12/2026): posse do time em foco no máximo X% e time em foco que não é o favorito."""
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        base = {"pressure_side": "either", "pressure_min": 30}
        too_much_ball = rule(db, user_id, **base, max_possession_total=60)  # o mandante tem 62%
        ok_ball = rule(db, user_id, **base, max_possession_total=65)
        underdog = rule(db, user_id, **base, focus_not_favorite=True)
        fired = {e.rule_id for e in alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))}
        assert ok_ball.id in fired and too_much_ball.id not in fired
        assert underdog.id not in fired  # sem odds pré-jogo não há favorito conhecido: não entra
        config = alerts.RuleConfig.model_validate(underdog.config)
        assert alerts.needs_favorite(config)
        snaps = list(db.query(LiveSnapshot).filter_by(match_id=match_id).order_by(LiveSnapshot.captured_at))
        from intellisports.services import pressure

        points = pressure.series(pressure.snapshot_points(snaps))
        assert not alerts.check(config, snaps, points, [], None, "home").ok  # o mandante pressiona e é o favorito
        assert alerts.check(config, snaps, points, [], None, "away").ok
        progress = alerts.progress(config, snaps, points, [], None, "home")
        assert progress is not None and ("Não é o favorito pelas odds pré-jogo", False) in progress.items
        db.add(
            PrematchOdds(
                match_id=match_id,
                source="api_football",
                captured_at=KICKOFF - timedelta(hours=1),
                books=5,
                prices={"market_avg": {"1x2": {"home": 3.5, "draw": 3.4, "away": 2.1}}},
            )
        )
        db.commit()
        assert alerts.favorite_of(db, match) == "away"
        text = " ".join(alerts.explain(alerts.RuleConfig.model_validate(ok_ball.config)))
        assert "posse no jogo de até 65%" in text
        assert "não é o favorito pelas odds pré-jogo" in " ".join(alerts.explain(config))


def test_focus_behind_only_when_losing(game):
    """Favorito perdendo (28/12/2026): `focus_score: behind` só deixa entrar o time que está perdendo, por qualquer
    diferença; empatando ou ganhando, não."""
    from intellisports.services import pressure

    factory, _user_id, match_id = game
    with factory() as db:
        snaps = list(db.query(LiveSnapshot).filter_by(match_id=match_id).order_by(LiveSnapshot.captured_at))
        points = pressure.series(pressure.snapshot_points(snaps))
        config = alerts.RuleConfig.model_validate(
            {"pressure_side": "favorite", "pressure_min": 0, "focus_score": "behind", "minute_from": 1, "minute_to": 95}
        )
        last = snaps[-1]
        for home, away, home_ok in [(0, 1, True), (1, 0, False), (1, 1, False), (0, 3, True)]:
            last.home_goals, last.away_goals = home, away
            assert alerts.check(config, snaps, points, [], None, "home").ok is home_ok
            assert alerts.check(config, snaps, points, [], None, "away").ok is (away < home)
            progress = alerts.progress(config, snaps, points, [], None, "home")
            assert progress is not None and ("Perdendo", home_ok) in progress.items
        assert "perdendo (por qualquer diferença)" in " ".join(alerts.explain(config))
        db.rollback()


def test_focus_ahead_only_when_winning(game):
    """Quem pressiona ganhando (28/12/2026): `focus_score: ahead` só deixa entrar o time que está ganhando, por
    qualquer diferença; empatando ou perdendo, não."""
    from intellisports.services import pressure

    factory, _user_id, match_id = game
    with factory() as db:
        snaps = list(db.query(LiveSnapshot).filter_by(match_id=match_id).order_by(LiveSnapshot.captured_at))
        points = pressure.series(pressure.snapshot_points(snaps))
        config = alerts.RuleConfig.model_validate(
            {"pressure_side": "favorite", "pressure_min": 0, "focus_score": "ahead", "minute_from": 1, "minute_to": 95}
        )
        last = snaps[-1]
        for home, away, home_ok in [(1, 0, True), (0, 1, False), (1, 1, False), (3, 0, True)]:
            last.home_goals, last.away_goals = home, away
            assert alerts.check(config, snaps, points, [], None, "home").ok is home_ok
            assert alerts.check(config, snaps, points, [], None, "away").ok is (away > home)
            progress = alerts.progress(config, snaps, points, [], None, "home")
            assert progress is not None and ("Ganhando", home_ok) in progress.items
        assert "ganhando (por qualquer diferença)" in " ".join(alerts.explain(config))
        db.rollback()


def test_activity_10_needs_shot_or_corner(game):
    """Sinal de vida (regra 101, 30/12/2026): `min_activity_10` exige chute ou escanteio do time em foco nos últimos 10
    minutos; com o jogo parado (mesmos números de 10 minutos atrás), não entra."""
    import copy

    from intellisports.services import pressure

    factory, _user_id, match_id = game
    with factory() as db:
        snaps = list(db.query(LiveSnapshot).filter_by(match_id=match_id).order_by(LiveSnapshot.captured_at))
        points = pressure.series(pressure.snapshot_points(snaps))
        config = alerts.RuleConfig.model_validate(
            {"pressure_side": "favorite", "pressure_min": 0, "min_activity_10": 1, "minute_from": 1, "minute_to": 95}
        )
        last = snaps[-1]
        base = [s for s in snaps if s.minute <= last.minute - 10][-1]
        frozen = copy.deepcopy(base.stats)
        last.stats = frozen
        assert alerts.check(config, snaps, points, [], None, "home").ok is False
        progress = alerts.progress(config, snaps, points, [], None, "home")
        assert progress is not None and ("1+ chute ou escanteio em 10 min", False) in progress.items
        alive = copy.deepcopy(frozen)
        alive["home"]["corners"] = float(alive["home"].get("corners", 0)) + 1
        last.stats = alive
        assert alerts.check(config, snaps, points, [], None, "home").ok is True
        assert "1+ chutes ou escanteios nos últimos 10 min" in " ".join(alerts.explain(config))
        db.rollback()


def test_settle_next_goal_and_over_line(game):
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        r = rule(db, user_id, pressure_side="home", pressure_min=30)
        over = rule(db, user_id, pressure_side="none", minute_from=60)  # sem time em foco: mercado de gols
        assert alerts.RuleConfig.model_validate(over.config).target == "over_main"
        fired = alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))
        by_rule = {e.rule_id: e for e in fired}
        assert by_rule[over.id].line == 0.75 and by_rule[over.id].odd == 1.9
        assert alerts.settle(db, by_rule[r.id]) is None  # ainda sem gol e jogo em andamento
        db.add(
            LiveEvent(
                source="api_football",
                match_id=match_id,
                minute=78,
                extra=0,
                side="home",
                type="Goal",
                detail="Normal Goal",
                player="X",
                seen_at=KICKOFF + timedelta(minutes=79),
            )
        )
        match.status, match.home_goals, match.away_goals = "finished", 1, 0
        db.commit()
        assert alerts.settle(db, by_rule[r.id]) == pytest.approx(1.0)  # odd 2,00: ganhou 1 unidade
        # Linha 0,75 com 1 gol: meia vitória (metade em 0,5 ganha, metade em 1,0 devolvida).
        assert alerts.settle(db, by_rule[over.id]) == pytest.approx(0.45)
        stats = alerts.rule_stats(db, over.id)
        assert stats.settled == 1 and stats.wins == 0.5 and stats.avg_odd == 1.9


def test_focus_not_down_blocks_only_the_team_with_fewer_players(game):
    """ "Time em foco sem um a menos" (19/12/2026, Empoli × Sampdoria): sem expulsão dispara; com o time em foco
    expulso não dispara; com o adversário expulso (o time em foco tem um a mais) dispara."""
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        r = rule(db, user_id, pressure_side="home", pressure_min=30, red_card="focus_not_down")
        red = LiveEvent(
            source="api_football",
            match_id=match_id,
            minute=50,
            extra=0,
            side="home",
            type="Card",
            detail="Red Card",
            player="Y",
            seen_at=KICKOFF + timedelta(minutes=50),
        )
        db.add(red)
        db.commit()
        assert r.id not in [e.rule_id for e in alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))]
        red.side = "away"  # quem tem um a menos é o adversário
        db.commit()
        assert r.id in [e.rule_id for e in alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))]


def test_decided_outcome_is_kept_until_the_game_changes(game, monkeypatch):
    """O resultado de uma entrada decidida fica guardado (a tela do Diário liquida centenas de entradas por vez), mas
    qualquer mudança no jogo (gol anulado na ressincronização dos eventos, placar corrigido) obriga a recalcular."""
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        r = rule(db, user_id, pressure_side="home", pressure_min=30)
        event = {e.rule_id: e for e in alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))}[r.id]
        goal = LiveEvent(
            source="api_football",
            match_id=match_id,
            minute=78,
            extra=0,
            side="home",
            type="Goal",
            detail="Normal Goal",
            player="X",
            seen_at=KICKOFF + timedelta(minutes=79),
        )
        db.add(goal)
        match.status, match.home_goals, match.away_goals = "finished", 1, 0
        db.commit()
        calls = []
        real = alerts.settle
        monkeypatch.setattr(alerts, "settle", lambda s, a: calls.append(a.id) or real(s, a))
        with alerts.snapshot_cache():
            assert alerts.outcome(db, event)[0] == pytest.approx(1.0)
        with alerts.snapshot_cache():
            assert alerts.outcome(db, event)[0] == pytest.approx(1.0)
        assert len(calls) == 1  # a segunda leitura veio da memória
        db.delete(goal)  # a fonte retirou o gol
        match.home_goals = 0
        db.commit()
        with alerts.snapshot_cache():
            assert alerts.outcome(db, event)[0] is None  # sem gol e sem a foto final: ainda não dá para saber
        assert len(calls) == 2


def test_alert_without_price_does_not_fire(game):
    """Sem preço do mercado-alvo (casa travou, foto velha, mercado inexistente) a regra não dispara: entrada sem odd
    não mede nada. Com o preço de volta, a regra pode disparar."""
    factory, user_id, match_id = game
    with factory() as db:
        db.query(LiveOdds).update({LiveOdds.blocked: True})  # casa travou as apostas naquele minuto
        db.commit()
        r = rule(db, user_id, pressure_side="home", pressure_min=30)
        fired = alerts.evaluate(db, user_id, db.get(Match, match_id), KICKOFF + timedelta(minutes=70))
        assert fired == [] and db.query(AlertEvent).count() == 0
        assert alerts.rule_stats(db, r.id).alerts == 0
        db.query(LiveOdds).update({LiveOdds.blocked: False})
        db.commit()
        fired = alerts.evaluate(db, user_id, db.get(Match, match_id), KICKOFF + timedelta(minutes=70))
        assert len(fired) == 1 and fired[0].odd is not None


def test_blocked_alerts_are_recorded_once_per_reason(game):
    """Registro dos bloqueios (30/12/2026): regra que cumpre as condições sem preço válido não dispara, mas fica em
    `alert_blocks`, uma linha por regra, jogo e motivo, somando as voltas; o disparo guarda a chance do modelo v2."""
    from intellisports.models import AlertBlock

    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        db.query(LiveOdds).update({LiveOdds.blocked: True})
        db.commit()
        r = rule(db, user_id, pressure_side="home", pressure_min=30)
        high = rule(db, user_id, pressure_side="home", pressure_min=30, min_odd=3.0)  # a odd do mandante é 2,00
        for _ in range(2):
            assert alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70)) == []
        rows = db.query(AlertBlock).filter_by(rule_id=r.id).all()
        assert [(b.reason, b.count, b.first_minute, b.odd) for b in rows] == [("odds_blocked", 2, 70, None)]
        assert rows[0].market == "next_goal_side" and rows[0].side == "home"
        db.query(LiveOdds).update({LiveOdds.blocked: False})
        db.commit()
        fired = alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))
        assert [e.rule_id for e in fired] == [r.id]
        assert fired[0].model_p is not None and 0 < fired[0].model_p < 1
        low = db.query(AlertBlock).filter_by(rule_id=high.id, reason="odd_below_min").one()
        assert low.odd == 2.0 and low.fair is not None and low.model_p == fired[0].model_p


def test_model_chance_only_for_goal_markets():
    """A chance do v2 só existe nos mercados de gols que ele sabe precificar."""
    from intellisports.services import live_model

    args = (1.5, 1.1, "2H", 70, None, 1, 1)
    ft = live_model.model_chance("goals_limit_ft", None, 2.5, *args)
    assert ft is not None and 0.2 < ft < 0.8
    assert live_model.model_chance("over_main", None, 2.5, *args) == ft  # linha principal = placar + 0,5
    assert live_model.model_chance("over_main", None, 3.5, *args) is None
    assert live_model.model_chance("goals_limit_ht", None, 2.5, *args) is None  # já no 2º tempo
    ht = live_model.model_chance("goals_limit_ht", None, 2.5, 1.5, 1.1, "1H", 30, None, 1, 1)
    assert ht is not None and ht < ft
    home = live_model.model_chance("next_goal_side", "home", None, *args)
    away = live_model.model_chance("next_goal_side", "away", None, *args)
    assert home is not None and away is not None and home > away and home + away == pytest.approx(ft, abs=1e-6)
    assert live_model.model_chance("corners_asian_main", "home", 9.5, *args) is None


def test_parse_corner_markets():
    from intellisports.services import live_feed

    item = {
        "fixture": {"id": 1, "status": {"elapsed": 30}},
        "teams": {"home": {"goals": 0}, "away": {"goals": 0}},
        "status": {},
        "odds": [
            {
                "name": "Which team will score the 5th corner? (2 Way)",
                "values": [{"value": "1", "odd": "1.444"}, {"value": "2", "odd": "2.625"}],
            },
            {
                "name": "Asian Corners",
                "values": [
                    {"value": "Over", "odd": "1.975", "handicap": "7.5"},
                    {"value": "Under", "odd": "1.825", "handicap": "7.5"},
                ],
            },
            {"name": "Race to the 7th corner?", "values": [{"value": "1", "odd": "7.5"}]},
        ],
    }
    row = live_feed.parse_live_odds(item, 1, KICKOFF)
    assert row.markets["next_corner"] == {"n": 5, "home": 1.444, "away": 2.625}
    assert row.markets["corners"] == {"line": 7.5, "over": 1.975, "under": 1.825}


def test_corner_alerts_settle_by_corner_counts(game):
    factory, user_id, match_id = game
    with factory() as db:
        odds = db.query(LiveOdds).one()
        odds.markets = {
            **odds.markets,
            "next_corner": {"n": 3, "home": 1.6, "away": 2.3},
            "corners": {"line": 2.5, "over": 1.9, "under": 1.9},
        }
        db.commit()
        nxt = rule(db, user_id, pressure_side="home", pressure_min=30, target="next_corner_side")
        line = rule(db, user_id, pressure_side="none", minute_from=60, target="next_corner_side")
        assert alerts.RuleConfig.model_validate(line.config).target == "corners_over_main"  # sem time em foco
        fired = {
            e.rule_id: e for e in alerts.evaluate(db, user_id, db.get(Match, match_id), KICKOFF + timedelta(minutes=70))
        }
        assert fired[nxt.id].odd == 1.6 and fired[line.id].line == 2.5
        # Escanteios: 1 × 1 até o disparo; depois, um do mandante (minuto 74) e um do visitante (minuto 80).
        for minute, home_c, away_c in ((0, 1, 1), (74, 2, 1), (80, 2, 2)):
            if minute == 0:
                for snap in db.query(LiveSnapshot):
                    snap.stats = {
                        **snap.stats,
                        "home": {**snap.stats["home"], "corners": 1},
                        "away": {**snap.stats["away"], "corners": 1},
                    }
                continue
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match_id,
                    captured_at=KICKOFF + timedelta(minutes=minute + 1),
                    status="FT" if minute == 80 else "2H",  # a última é a final: foto parada não liquida
                    minute=minute,
                    extra=None,
                    home_goals=0,
                    away_goals=0,
                    stats={"home": {"corners": home_c}, "away": {"corners": away_c}},
                )
            )
        db.get(Match, match_id).status = "finished"
        db.commit()
        assert alerts.settle(db, fired[nxt.id]) == pytest.approx(0.6)  # o próximo foi do mandante
        assert alerts.settle(db, fired[line.id]) == pytest.approx(0.9)  # 4 escanteios > 2,5


def test_default_rules_register_once_and_count_in_n(game):
    from intellisports.evaluation.trials import trial_count

    factory, user_id, _ = game
    with factory() as db:
        before = trial_count(db, user_id)
        created = alerts.register_defaults(db, user_id, KICKOFF)
        assert len(created) == len(alerts.DEFAULT_RULES) and trial_count(db, user_id) == before + len(created)
        assert all("não testada" in r.hypothesis for r in created)
        # O asiático do 1º tempo (06/12/2026) e o da linha principal (19/12/2026) só entram pelas regras do usuário,
        # não pelas regras-modelo.
        assert {alerts.RuleConfig.model_validate(r.config).target for r in created} == set(alerts.TARGETS) - {
            "corners_asian_ht",
            *alerts.ASIAN_MAIN_TARGETS,
        }
        assert alerts.register_defaults(db, user_id, KICKOFF) == []  # não duplica


def test_card_rules_use_fouls_and_cards_and_settle_by_total_cards(game):
    from intellisports.services import live_feed

    item = {
        "fixture": {"id": 1, "status": {"elapsed": 40}},
        "teams": {"home": {"goals": 0}, "away": {"goals": 0}},
        "status": {},
        "odds": [
            {
                "name": "Total Cards",
                "values": [
                    {"value": "Over", "odd": "1.909", "handicap": "4.5"},
                    {"value": "Under", "odd": "1.8", "handicap": "4.5"},
                ],
            }
        ],
    }
    assert live_feed.parse_live_odds(item, 1, KICKOFF).markets["cards"] == {"line": 4.5, "over": 1.909, "under": 1.8}

    factory, user_id, match_id = game
    with factory() as db:
        # Faltas: 2 por minuto no total nos últimos minutos; 2 amarelos já mostrados.
        for snap in db.query(LiveSnapshot):
            fouls = snap.minute  # cresce 1 por minuto para cada time
            snap.stats = {
                **snap.stats,
                "home": {**snap.stats["home"], "fouls": fouls, "yellow": 1},
                "away": {**snap.stats["away"], "fouls": fouls, "yellow": 1},
            }
        odds = db.query(LiveOdds).one()
        odds.markets = {**odds.markets, "cards": {"line": 4.5, "over": 1.9, "under": 1.9}}
        db.commit()
        hot = rule(db, user_id, pressure_side="none", min_fouls_10=15, min_cards=2, target="cards_over_main")
        calm = rule(db, user_id, pressure_side="none", min_fouls_10=30, target="cards_over_main")
        capped = rule(db, user_id, pressure_side="none", max_cards=1, target="cards_over_main")
        fired = {
            e.rule_id: e for e in alerts.evaluate(db, user_id, db.get(Match, match_id), KICKOFF + timedelta(minutes=70))
        }
        assert set(fired) == {hot.id} and fired[hot.id].line == 4.5 and calm.id and capped.id
        # Fim do jogo com 3 amarelos e 3 vermelhos... (6 cartões) > 4,5: ganhou.
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match_id,
                captured_at=KICKOFF + timedelta(minutes=110),
                status="FT",
                minute=90,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={"home": {"yellow": 2, "red": 1}, "away": {"yellow": 1, "red": 2}},
            )
        )
        db.get(Match, match_id).status = "finished"
        db.commit()
        assert alerts.settle(db, fired[hot.id]) == pytest.approx(0.9)


def test_cards_settle_like_the_bookmaker_counts(game):
    """Casa: amarelo 1, vermelho 2 (segundo amarelo = amarelo + vermelho = 3). Medido em 26/11/2026."""
    from intellisports.models import AlertEvent, LiveEvent

    factory, user_id, match_id = game
    with factory() as db:
        r = rule(db, user_id, pressure_side="none", target="cards_over_main")
        alert = AlertEvent(
            rule_id=r.id, match_id=match_id, at=KICKOFF + timedelta(minutes=50), minute=50, home_goals=0,
            away_goals=0, message="x", side=None, market="cards_over_main", line=4.5, odd=2.0, fair=0.48,
        )  # fmt: skip
        db.add(alert)
        cards = [(20, "home", "Yellow Card"), (55, "away", "Yellow Card"), (60, "away", "Red Card")]
        for minute, side, detail in cards:
            db.add(
                LiveEvent(
                    source="api_football",
                    match_id=match_id,
                    minute=minute,
                    side=side,
                    type="Card",
                    detail=detail,
                    player="p",
                    seen_at=KICKOFF + timedelta(minutes=minute),
                )  # fmt: skip
            )
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match_id,
                captured_at=KICKOFF + timedelta(minutes=110),
                status="FT",
                minute=90,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={"home": {"yellow": 1}, "away": {"yellow": 1, "red": 1}},
            )  # fmt: skip
        )
        db.get(Match, match_id).status = "finished"
        db.commit()
        # 3 cartões mostrados, mas 4 na conta da casa: com a linha 3,5 ganharia; com 4,5 perde.
        assert alerts.settle(db, alert) == pytest.approx(-1.0)
        alert.line = 3.5
        db.commit()
        assert alerts.settle(db, alert) == pytest.approx(1.0)
        how = alerts.resolution(db, alert)
        assert how is not None and how.minute == 60 and "4 na conta da casa" in how.text


def test_ht_limit_won_when_the_first_photo_after_the_goal_is_halftime(game):
    """Coleta parada durante o gol (19/12/2026, Fortuna Sittard): a foto seguinte já é o intervalo com 1 × 0."""
    from intellisports.models import AlertEvent, LiveEvent

    factory, user_id, match_id = game
    with factory() as db:
        r = rule(db, user_id, pressure_side="none", target="goals_limit_ht")
        alert = AlertEvent(
            rule_id=r.id, match_id=match_id, at=KICKOFF + timedelta(minutes=24), minute=24, home_goals=0,
            away_goals=0, message="x", side=None, market="goals_limit_ht", line=0.5, odd=1.73, fair=0.54,
        )  # fmt: skip
        db.add(alert)
        db.add(
            LiveEvent(
                source="api_football",
                match_id=match_id,
                minute=36,
                side="home",
                type="Goal",
                detail="Normal Goal",
                player="p",
                seen_at=KICKOFF + timedelta(minutes=50),
            )  # fmt: skip
        )
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match_id,
                captured_at=KICKOFF + timedelta(minutes=50),
                status="HT",
                minute=45,
                extra=None,
                home_goals=1,
                away_goals=0,
                stats={},
            )  # fmt: skip
        )
        db.commit()
        how = alerts.resolution(db, alert)
        assert how is not None and how.minute == 36 and "Saiu o gol aos 36'" in how.text


def test_ht_limit_settles_on_the_first_half_goal_without_the_halftime_photo(game):
    """Coleta parada no intervalo (19/12/2026, Osasuna × Villarreal): o gol do 1º tempo já decide o "mais"."""
    from intellisports.models import AlertEvent

    factory, user_id, match_id = game
    with factory() as db:
        r = rule(db, user_id, pressure_side="none", target="goals_limit_ht")
        alert = AlertEvent(
            rule_id=r.id, match_id=match_id, at=KICKOFF + timedelta(minutes=22), minute=22, home_goals=1,
            away_goals=1, message="x", side=None, market="goals_limit_ht", line=2.5, odd=1.73, fair=0.54,
        )  # fmt: skip
        db.add(alert)
        for minute, away in ((30, 1), (40, 2)):
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=match_id,
                    captured_at=KICKOFF + timedelta(minutes=minute),
                    status="1H",
                    minute=minute,
                    extra=None,
                    home_goals=1,
                    away_goals=away,
                    stats={},
                )  # fmt: skip
            )
        db.commit()
        assert alerts.settle(db, alert) == pytest.approx(0.73)
        # Gol anulado pelo VAR: a foto seguinte volta a 1 × 1 e a entrada fica sem resultado de novo.
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match_id,
                captured_at=KICKOFF + timedelta(minutes=42),
                status="1H",
                minute=42,
                extra=None,
                home_goals=1,
                away_goals=1,
                stats={},
            )  # fmt: skip
        )
        db.commit()
        assert alerts.settle(db, alert) is None
        assert alerts.resolution(db, alert) is None


def test_card_defaults_are_registered_too(game):
    factory, user_id, _ = game
    with factory() as db:
        created = alerts.register_defaults(db, user_id, KICKOFF)
        cards = [r for r in created if alerts.RuleConfig.model_validate(r.config).target == "cards_over_main"]
        assert len(cards) == 3 and all("não testada" in r.hypothesis for r in cards)


def test_parse_corner_race_and_first_half_corner_line():
    from intellisports.services import live_feed

    item = {
        "fixture": {"id": 1, "status": {"elapsed": 30}},
        "teams": {"home": {"goals": 0}, "away": {"goals": 0}},
        "status": {},
        "odds": [
            {
                "name": "Race to the 5th corner?",
                "values": [
                    {"value": "1", "odd": "2.875"},
                    {"value": "2", "odd": "4.333"},
                    {"value": "Neither", "odd": "1.909"},
                ],
            },
            {
                "name": "Race to the 7th corner?",
                "values": [
                    {"value": "1", "odd": "7.5"},
                    {"value": "2", "odd": "15"},
                    {"value": "Neither", "odd": "1.1"},
                ],
            },
            {
                "name": "Corners Asian Handicap (1st Half)",
                "values": [
                    {"value": "Over", "odd": "1.725", "handicap": "3.5"},
                    {"value": "Under", "odd": "2.075", "handicap": "3.5"},
                ],
            },
        ],
    }
    markets = live_feed.parse_live_odds(item, 1, KICKOFF).markets
    assert markets["corner_race"]["5"] == {"home": 2.875, "away": 4.333, "neither": 1.909}
    assert set(markets["corner_race"]) == {"5", "7"}
    assert markets["corners_ht"] == {"line": 3.5, "over": 1.725, "under": 2.075}


def test_every_target_fits_the_market_column():
    """O nome de todo mercado-alvo cabe no campo do alerta (antes, 16 caracteres derrubavam o coletor)."""
    from typing import get_args

    from intellisports.models import AlertEvent

    width = AlertEvent.__table__.c.market.type.length
    targets = get_args(alerts.RuleConfig.model_fields["target"].annotation)
    assert targets and max(len(t) for t in targets) <= width


def test_evaluate_safely_never_breaks_the_collector(game, monkeypatch):
    factory, user_id, match_id = game

    def broken(*args, **kwargs):
        raise RuntimeError("campo recusado pelo banco")

    monkeypatch.setattr(alerts, "evaluate", broken)
    with factory() as db:
        assert alerts.evaluate_safely(db, user_id, db.get(Match, match_id), KICKOFF + timedelta(minutes=70)) == []


def test_name_words_transliterate_nordic_letters():
    """O NFKD não decompõe ø, æ, ß, ł: sem transliterar, "O. Bjørtuft" (elenco) não batia com "Odin Luras Bjortuft"
    (evento) e o cartão sumia da contagem (Lens × Bodø/Glimt, 09/12/2026)."""
    assert alerts._name_words("O. Bjørtuft") & alerts._name_words("Odin Luras Bjortuft") == {"bjortuft"}
    assert alerts._name_words("Kasper Højlund") == {"kasper", "hojlund"}
    assert "aeroe" in alerts._name_words("Ærøe") and "strass" in alerts._name_words("Straß")
    assert "lewandowski" in alerts._name_words("Łewandowski")


def test_coach_card_is_not_counted(game):
    """Cartão do técnico aparece nos eventos, mas a casa (e a estatística do time) não conta."""
    from intellisports.models import AlertEvent, LiveEvent, LivePlayer

    factory, user_id, match_id = game
    with factory() as db:
        r = rule(db, user_id, pressure_side="none", target="cards_over_main")
        alert = AlertEvent(
            rule_id=r.id, match_id=match_id, at=KICKOFF + timedelta(minutes=10), minute=10, home_goals=0,
            away_goals=0, message="x", side=None, market="cards_over_main", line=1.5, odd=2.0, fair=0.48,
        )  # fmt: skip
        db.add(alert)
        for minute, who in [(20, "Antonio Galeano"), (71, "Thiago Carpini Barbosa")]:
            db.add(
                LiveEvent(
                    source="api_football",
                    match_id=match_id,
                    minute=minute,
                    side="away",
                    type="Card",
                    detail="Yellow Card",
                    player=who,
                    seen_at=KICKOFF + timedelta(minutes=minute),
                )  # fmt: skip
            )
        db.add(LivePlayer(match_id=match_id, player_id=1, side="away", name="A. Galeano"))  # nome abreviado
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match_id,
                captured_at=KICKOFF + timedelta(minutes=110),
                status="FT",
                minute=90,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={"home": {}, "away": {"yellow": 1}},
            )  # fmt: skip
        )
        db.get(Match, match_id).status = "finished"
        db.commit()
        assert alerts.settle(db, alert) == pytest.approx(-1.0)  # 1 cartão de jogador: não passou de 1,5


def test_cards_dropped_by_incomplete_roster_come_back_from_team_stats():
    """Elenco incompleto na fonte (Plymouth × Mansfield, 19/12/2026): o cartão do jogador fora do elenco gravado volta
    até completar a estatística do time na foto final; o do técnico continua fora (a estatística não conta). O segundo
    amarelo volta com o vermelho (a estatística só conta o vermelho; a casa soma 1 + 2)."""
    from intellisports.models import LiveEvent

    def card(i: int, side: str, who: str, detail: str = "Yellow Card") -> LiveEvent:
        return LiveEvent(id=i, minute=10 * i, extra=0, side=side, type="Card", detail=detail, player=who)

    kept = [card(1, "home", "Antonio Galeano")]
    missing = card(2, "home", "Jared Rendle")  # jogador fora do elenco gravado
    coach = card(3, "home", "Thiago Carpini Barbosa")
    first, red = card(4, "away", "Baily Cargill"), card(5, "away", "Baily Cargill", "Red Card")
    events = [*kept, missing, coach, first, red]
    stats = {"home": {"yellow": 2, "red": 0}, "away": {"yellow": 0, "red": 1}}
    out = alerts.restore_by_team_stats(events, kept, stats)
    assert [e.id for e in out] == [1, 2, 4, 5]
    assert alerts.card_points([e for e in out if e.side == "home"]) == 2
    assert alerts.card_points([e for e in out if e.side == "away"]) == 3
    # Estatística igual ao que sobrou: nada volta (o técnico segue fora).
    assert alerts.restore_by_team_stats(events, kept, {"home": {"yellow": 1}, "away": {"yellow": 0, "red": 0}}) == kept


@pytest.mark.parametrize(("away", "expected"), [({"yellow": 0, "red": 0}, (0, 0)), ({"yellow": 1}, None)])
def test_cards_without_events_count_zero_only_when_final_shows_none(game, away, expected):
    """Jogo de copa sem nenhum cartão (sem eventos e sem CSV): a foto final com 0 cartões liquida como 0 × 0 (antes,
    ficava sem resultado; Bayern × Slavia Praha, 08/12/2026). Foto final com cartão e sem os lances continua sem
    contagem, porque a conta da casa precisa dos eventos."""
    from intellisports.services import grid_lines, line_value_protocol

    factory, _user_id, match_id = game
    with factory() as db:
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match_id,
                captured_at=KICKOFF + timedelta(minutes=110),
                status="FT",
                minute=90,
                extra=None,
                home_goals=1,
                away_goals=0,
                stats={"home": {"yellow": 0, "red": 0}, "away": away},
            )  # fmt: skip
        )
        match = db.get(Match, match_id)
        match.status = "finished"
        db.commit()
        assert grid_lines.actual_counts(db, match, "cards") == expected
        assert line_value_protocol._total(db, match, "cards") == (None if expected is None else 0)


def test_explain_lists_every_condition_in_portuguese():
    config = alerts.RuleConfig(
        minute_from=22,
        minute_to=35,
        scenarios=["level", "favorite_behind_by_1"],
        max_total_goals=2,
        no_goal_from=22,
        no_goal_to=35,
        pressure_side="either",
        pressure_min=0,
        min_possession_total=55,
        min_shots_on_total=3,
        min_cg_total=4,
        min_appm_total=0.33,
        red_card="focus_not_down",
        target="goals_limit_ht",
        min_odd=1.7,
        cooldown_minutes=120,
    )
    text = " ".join(alerts.explain(config))
    for piece in (
        "do minuto 22 ao 35",
        "empate ou favorito",
        "No máximo 2 gol(s)",
        "Aborta se sair gol entre 22' e 35'",
        "posse no jogo 55%+",
        "3+ chutes no gol no jogo",
        "CG (chutes + escanteios não seguidos) 4+",
        "APPM próprio 0,33+ no jogo",
        "não está com um a menos",
        "odd 1,7 ou mais",
    ):
        assert piece in text


def test_strength_uses_only_what_was_known_at_the_trigger(game):
    factory, user_id, match_id = game
    with factory() as db:
        match = db.get(Match, match_id)
        r = rule(db, user_id, pressure_side="home", pressure_min=30)
        event = {e.rule_id: e for e in alerts.evaluate(db, user_id, match, KICKOFF + timedelta(minutes=70))}[r.id]
        power = alerts.strength(db, event)
        assert power is not None and power.side == "home"
        assert power.pressure > 0 and power.shots_on_10 == 5  # 1 chute no gol a cada 2 minutos, nos últimos 10
        # Uma foto depois do disparo, com muito mais chutes, não muda a força no disparo.
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=match_id,
                captured_at=KICKOFF + timedelta(minutes=75),
                status="2H",
                minute=75,
                extra=None,
                home_goals=0,
                away_goals=0,
                stats={"home": {"shots_on": 99, "shots": 99}, "away": {}},
            )
        )
        db.commit()
        assert alerts.strength(db, event) == power
