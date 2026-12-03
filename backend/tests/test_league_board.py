"""Tela Competições: perfil da liga, comparador, rodadas, times em números, árbitros e classificação casa/fora."""

from datetime import UTC, datetime, timedelta

from intellisports.models import Match, Team
from intellisports.services import explore, league_board

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)


def _teams(db, n=12):
    teams = [Team(country="England", name=f"T{i}", api_football_id=100 + i) for i in range(n)]
    db.add_all(teams)
    db.flush()
    return teams


def _match(db, home, away, kickoff, goals=(1, 0), *, season="2026/27", status="finished", matchday=1, league="EPL",
           corners=(5, 3), yellow=(2, 1), red=(0, 0), referee=None):  # fmt: skip
    m = Match(league=league, season=season, kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
              status=status, source="test", matchday=matchday, referee=referee,
              home_goals=goals[0] if status == "finished" else None,
              away_goals=goals[1] if status == "finished" else None,
              home_corners=corners[0], away_corners=corners[1], home_yellow=yellow[0], away_yellow=yellow[1],
              home_red=red[0], away_red=red[1])  # fmt: skip
    db.add(m)
    db.flush()
    return m


def test_numbers_and_cards_count_like_the_house():
    m = Match(home_goals=2, away_goals=1, home_corners=6, away_corners=4, home_yellow=2, away_yellow=1, home_red=1,
              away_red=0)  # fmt: skip
    out = league_board.numbers([m] * 5)
    assert out["goals"] == 3 and out["over_2_5"] == 1 and out["btts"] == 1 and out["home_win"] == 1
    assert out["corners"] == 10 and out["cards"] == 5  # amarelo 1, vermelho 2
    assert out["xg"] is None  # a fonte não trouxe xG


def test_rounds_by_matchday_and_by_consecutive_days(session_factory):
    with session_factory() as db:
        a, b, c, d = _teams(db)[:4]
        _match(db, a, b, NOW - timedelta(days=7), matchday=12)
        _match(db, c, d, NOW + timedelta(days=1), status="scheduled", matchday=13)
        view = league_board.rounds(db, "EPL", NOW)
        assert view["by"] == "matchday" and view["key"] == "13"  # a primeira rodada com jogo por terminar
        assert [r["key"] for r in view["rounds"]] == ["12", "13"]
        assert league_board.rounds(db, "EPL", NOW, "12")["matches"][0]["home"] == "T0"
        # Championship: sem rodada na fonte; sexta a domingo vira uma rodada, a terça seguinte outra.
        fri = datetime(2026, 11, 27, 20, 0, tzinfo=UTC)
        for days, (h, w) in ((0, (a, b)), (2, (c, d)), (4, (a, c)), (5, (b, d))):
            _match(db, h, w, fri + timedelta(days=days), league="CHAMPIONSHIP", matchday=None)
        champ = league_board.rounds(db, "CHAMPIONSHIP", NOW + timedelta(days=30))
        assert champ["by"] == "day" and [r["games"] for r in champ["rounds"]] == [2, 2]
        assert champ["rounds"][0]["until"] == "2026-11-29"


def test_team_numbers_for_against_period_and_venue(session_factory):
    with session_factory() as db:
        a, b, c = _teams(db)[:3]
        _match(db, a, b, NOW - timedelta(days=10), corners=(8, 2))
        _match(db, c, a, NOW - timedelta(days=5), corners=(4, 6))
        view = league_board.team_numbers(db, "EPL", "corners")
        mine = next(r for r in view["teams"] if r["name"] == "T0")
        assert mine["games"] == 2 and mine["for"] == 7 and mine["against"] == 3 and mine["form"] == [8, 6]
        home = next(
            r for r in league_board.team_numbers(db, "EPL", "corners", venue="home")["teams"] if r["name"] == "T0"
        )
        assert home["games"] == 1 and home["for"] == 8
        last = next(r for r in league_board.team_numbers(db, "EPL", "corners", "last5")["teams"] if r["name"] == "T0")
        assert last["games"] == 2


def test_referees_unified_names_history_and_announced(session_factory):
    with session_factory() as db:
        t = _teams(db)
        for i in range(3):
            _match(db, t[i], t[i + 1], NOW - timedelta(days=400 + i), season="2025/26", referee="P Tierney",
                   yellow=(3, 3))  # fmt: skip
        _match(db, t[2], t[3], NOW - timedelta(days=3), referee="P Tierney", yellow=(1, 1))
        for i in range(3):
            _match(db, t[i + 5], t[i + 6], NOW - timedelta(days=450 + i), season="2025/26", referee="Michael Oliver",
                   yellow=(1, 1))  # fmt: skip
        _match(db, t[0], t[3], NOW + timedelta(days=1), status="scheduled", referee="Paul Tierney")
        view = league_board.referees(db, "EPL", NOW)
        tierney = next(r for r in view["referees"] if "Tierney" in r["name"])
        assert tierney["games"] == 4 and tierney["season_games"] == 1 and tierney["season_cards"] == 2
        assert tierney["cards"] == 5 and tierney["diff"] > 0  # (6×3 + 2) ÷ 4 contra a média da liga
        assert view["upcoming"][0]["referee_games"] == 4  # "Paul Tierney" anunciado = "P Tierney" do histórico


def test_compare_has_reference_and_overview_hides_empty_cups(session_factory):
    with session_factory() as db:
        t = _teams(db)
        for i in range(6):
            _match(db, t[i], t[i + 1], NOW - timedelta(days=i + 1), goals=(2, 2))
            _match(db, t[i], t[i + 1], NOW - timedelta(days=400 + i), season="2025/26", goals=(1, 0))
        view = league_board.compare(db, NOW)
        epl = next(r for r in view["leagues"] if r["code"] == "EPL")
        assert epl["now"]["goals"] == 4 and epl["history"]["goals"] == 1 and view["average"]["goals"] == 4
        cups = {o["code"]: o for o in league_board.overview(db, NOW)}
        assert cups["EPL"]["active"] and cups["EPL"]["country"] == "Inglaterra"
        assert not cups["COPA_DO_BRASIL"]["active"] and "mata-mata" in cups["COPA_DO_BRASIL"]["reason"]


def test_standings_read_home_and_away():
    item = {"league": {"standings": [[{"rank": 1, "team": {"id": 1, "name": "A"}, "points": 7,
            "all": {"played": 3, "win": 2, "draw": 1, "lose": 0, "goals": {"for": 5, "against": 1}},
            "home": {"played": 2, "win": 2, "draw": 0, "lose": 0, "goals": {"for": 4, "against": 0}},
            "away": {"played": 1, "win": 0, "draw": 1, "lose": 0, "goals": {"for": 1, "against": 1}}}]]}}  # fmt: skip
    row = explore.parse_standings([item])[0]
    assert row.home["points"] == 6 and row.away["points"] == 1 and row.away["goals_against"] == 1


def test_stakes_settled_fight_and_relegation():
    # 20 times, 37 de 38 jogos: o líder já é campeão, o último já caiu, os outros ainda disputam algo.
    table = {0: (90, 37), 19: (10, 37), **{i: (70 - 2 * (i - 1), 37) for i in range(1, 19)}}
    view = league_board.stakes("BRASILEIRAO", table)
    assert view[0]["text"] == "garantido: título" and view[19]["text"] == "rebaixado"
    assert (view[16]["best"], view[16]["worst"]) == (16, 18) and view[16]["text"] == "luta contra o rebaixamento"
    assert view[4]["text"] == "briga por: Libertadores (G4) ou Libertadores (pré)"
    assert league_board.stakes("UCL", table) == {}


def test_stakes_early_season_is_open_and_match_view_uses_db_table(session_factory):
    table = {i: (20 - i, 10) for i in range(20)}  # 28 jogos pela frente: quase tudo possível
    view = league_board.stakes("EPL", table)
    assert view[10]["kind"] == "open" and view[10]["text"] == "em aberto: de título a rebaixamento"
    with session_factory() as db:
        t = _teams(db)
        for i in range(5):
            _match(db, t[i], t[i + 5], NOW - timedelta(days=i + 1), goals=(2, 0))
        upcoming = _match(db, t[0], t[6], NOW + timedelta(days=1), status="scheduled", matchday=2)
        view = league_board.match_stakes(db, upcoming)
        assert view["source"] == "resultados do nosso banco" and view["home"]["points"] == 3
        assert view["away"]["played"] == 1 and "Situação na tabela" in league_board.stakes_line(view)
