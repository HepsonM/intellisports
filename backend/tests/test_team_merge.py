"""Duplicados pela prova dos jogos (data e placar) e junção sem perder jogos nem criar jogo repetido."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.models import Match, Team, TeamAlias
from intellisports.services import team_merge as tm

T0 = datetime(2019, 5, 4, 19, 0, tzinfo=UTC)


def _game(db, league, season, home, away, kickoff, score, source="football_data_co_uk"):
    m = Match(
        league=league, season=season, kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
        status="finished", source=source, home_goals=score[0], away_goals=score[1],
    )  # fmt: skip
    db.add(m)
    return m


def test_find_points_the_code_to_the_team_with_the_history(session_factory):
    with session_factory() as db:
        old = Team(country="Brazil", name="Atletico GO")
        live = Team(country="Brazil", name="Atletico Goianiense", api_football_id=144)
        rivals = [Team(country="Brazil", name=f"R{i}") for i in range(12)]
        db.add_all([old, live, *rivals])
        db.flush()
        games = []
        for i, rival in enumerate(rivals):
            kickoff = T0 + timedelta(days=7 * i)
            _game(db, "BRASILEIRAO", "2019", old, rival, kickoff - timedelta(hours=3), (i % 3, 1))
            games.append(tm.ApiGame(kickoff, 144, True, (i % 3, 1)))
        db.commit()
        found = tm.find(db, games, {144: "Atletico Goianiense"}, ["Brazil"])
        assert [(d.keep, d.drop, d.votes) for d in found] == [(old.id, live.id, 12)]
        assert tm.find(db, games[:5], {}, ["Brazil"]) == []  # pouca prova: não mexe


def test_merge_moves_games_alias_and_code_and_refuses_repeated_game(session_factory):
    with session_factory() as db:
        keep, drop, rival = (
            Team(country="Brazil", name="A GO"),
            Team(country="Brazil", name="A Goianiense"),
            Team(country="Brazil", name="R"),
        )
        drop.api_football_id = 144
        db.add_all([keep, drop, rival])
        db.flush()
        _game(db, "BRASILEIRAO", "2019", keep, rival, T0, (1, 0))
        moved = _game(db, "BRASILEIRAO_B", "2026", drop, rival, T0 + timedelta(days=400), (2, 2), "api_football")
        db.commit()
        tm.merge(db, drop, keep)
        db.commit()
        assert db.get(Match, moved.id).home_team_id == keep.id and db.get(Team, keep.id).api_football_id == 144
        assert db.query(TeamAlias).filter_by(alias="A Goianiense", team_id=keep.id).count() == 1
        assert db.get(Team, drop.id) is None

        other = Team(country="Brazil", name="A GO (cópia)")
        db.add(other)
        db.flush()
        _game(db, "BRASILEIRAO", "2019", other, rival, T0 + timedelta(days=1), (0, 0))
        db.commit()
        with pytest.raises(tm.MergeConflictError):
            tm.merge(db, other, keep)  # o mesmo confronto na mesma temporada viraria dois jogos iguais
