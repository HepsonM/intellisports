"""Jogos da semana: prévia por jogo (esperado contra a liga, árbitro, descanso, escalação), "saiu em X de 10" e a escada
calibrada (sem ela, a lista mostrava diferenças exageradas contra a casa)."""

from datetime import UTC, datetime, timedelta

from intellisports.models import LineProjection, Match, PrematchOdds, Team
from intellisports.services import lines, week_board

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)


def _teams(db, n=6):
    teams = [Team(country="England", name=f"T{i}", api_football_id=100 + i) for i in range(n)]
    db.add_all(teams)
    db.flush()
    return teams


def _match(db, home, away, kickoff, *, status="finished", goals=(1, 1), corners=(6, 5), referee=None):
    m = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
              status=status, source="test", referee=referee,
              home_goals=goals[0] if status == "finished" else None,
              away_goals=goals[1] if status == "finished" else None,
              home_corners=corners[0], away_corners=corners[1], home_yellow=2, away_yellow=2, home_red=0,
              away_red=0)  # fmt: skip
    db.add(m)
    db.flush()
    return m


def test_week_row_expected_rest_and_lineup(session_factory):
    with session_factory() as db:
        t = _teams(db)
        _match(db, t[0], t[2], NOW - timedelta(days=4))
        _match(db, t[3], t[1], NOW - timedelta(days=3))
        nxt = _match(db, t[0], t[1], NOW + timedelta(days=2), status="scheduled", referee="M Oliver")
        db.add(LineProjection(match_id=nxt.id, market="cards", computed_at=NOW, lam=4.6, alpha=0.1, league_mean=4.0,
                              referee=None, referee_games=0, h2h_games=0, factors={}))  # fmt: skip
        db.add(PrematchOdds(match_id=nxt.id, source="api_football_lineup", captured_at=NOW, books=0, prices={}))
        db.commit()
        view = week_board.week(db, NOW)
        row = view["games"][0]
        assert row["home"] == "T0" and row["expected"]["cards"] == {"value": 4.6, "league": 4.0}
        assert row["expected"]["goals"]["value"] is None  # sem odds: o mercado não diz nada
        assert row["rest"] == {"home": 6, "away": 5} and row["lineup"] is True
        assert row["referee"]["name"] == "M Oliver" and row["referee"]["games"] == 0
        assert sum(d["games"] for d in view["days"]) == 1 and view["days"][row["day"]]["games"] == 1


def test_frequencies_count_over_the_league_line(session_factory):
    with session_factory() as db:
        t = _teams(db)
        _match(db, t[0], t[2], NOW - timedelta(days=9), goals=(3, 1), corners=(7, 5))  # 12 escanteios
        _match(db, t[0], t[3], NOW - timedelta(days=5), goals=(0, 0), corners=(3, 2))  # 5
        _match(db, t[4], t[1], NOW - timedelta(days=4), goals=(1, 2), corners=(4, 6))  # visitante fora
        nxt = _match(db, t[0], t[1], NOW + timedelta(days=1), status="scheduled")
        db.add(LineProjection(match_id=nxt.id, market="corners", computed_at=NOW, lam=10.0, alpha=0.1,
                              league_mean=9.8, referee=None, referee_games=0, h2h_games=0, factors={}))  # fmt: skip
        db.commit()
        view = week_board.frequencies(db, nxt)
        assert view["lines"]["corners"] == 9.5
        assert view["home"]["corners"] == {"hits": 1, "games": 2} and view["home"]["goals"] == {"hits": 1, "games": 2}
        assert view["away"]["corners"] == {"hits": 1, "games": 1} and view["away"]["btts"] == {"hits": 1, "games": 1}


def test_calibrated_ladder_shrinks_toward_the_house():
    rows = lines.ladder(5.5, 0.05, {"4.5": {"over": 1.9, "under": 1.9}}, (4.5,))
    raw = rows[0]["model"]
    fixed = lines.calibrated_ladder("cards", rows, {"cards": (0.0, 0.45)})[0]  # (deslocamento c, peso b)
    assert fixed["model_raw"] == raw and abs(fixed["model"] - 0.5) < abs(raw - 0.5)
    assert abs(fixed["edge"]) < abs(rows[0]["edge"])
