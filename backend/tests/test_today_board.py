"""Tela Hoje: agenda das decisões pelas regras fixas (70 min antes, escalação a partir de 50 min), situação de cada
momento, desfalques por lado e ontem só com Diário e Múltiplas (estudos em contagem, resultado lacrado)."""

import uuid
from datetime import UTC, datetime, timedelta

from intellisports.models import Injury, Match, PreliveJournalEntry, PrematchOdds, Team
from intellisports.services import today_board

NOW = datetime(2026, 11, 28, 20, 0, tzinfo=UTC)  # 17:00 em Brasília


def _match(db, n, kickoff, status="scheduled"):
    home = Team(country="England", name=f"H{n}", api_football_id=1000 + n)
    away = Team(country="England", name=f"A{n}", api_football_id=2000 + n)
    db.add_all([home, away])
    db.flush()
    m = Match(
        league="EPL", season=f"2026/27-{n}", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
        status=status, source="football_data_org",
    )  # fmt: skip
    db.add(m)
    db.flush()
    return m


def _early(db, m, props=False):
    prices = {"player_shots_books": {"bet365": {"x": {}}}} if props else {}
    db.add(PrematchOdds(match_id=m.id, source="api_football_early", captured_at=NOW - timedelta(hours=5), books=3,
                        prices=prices))  # fmt: skip


def test_timeline_follows_the_fixed_rules():
    m = Match(kickoff_utc=NOW + timedelta(hours=2), status="scheduled")
    early = PrematchOdds(match_id=1, source="api_football_early", captured_at=NOW, books=1,
                         prices={"player_shots_books": {"bet365": {"a": {}}}})  # fmt: skip
    steps = today_board._timeline(m, NOW, early, None)
    assert [s["key"] for s in steps] == ["journal", "lineup", "props", "kickoff"]
    assert steps[0]["at"] == (NOW + timedelta(minutes=50)).isoformat() and steps[0]["state"] == "next"
    assert steps[1]["at"] == (NOW + timedelta(minutes=80)).isoformat()
    # 25 min antes do apito: o diário já decidiu; a escalação está sendo buscada
    near = today_board._timeline(m, NOW + timedelta(minutes=95), early, None)
    assert near[0]["state"] == "done" and near[1]["state"] == "running" and near[2]["state"] == "next"
    # 15 min antes e nada de escalação: atrasada, em vez de sumir
    assert today_board._timeline(m, NOW + timedelta(minutes=105), early, None)[1]["state"] == "late"
    # sem odds antecipadas: o diário não decide e não há estudo de jogador
    bare = today_board._timeline(m, NOW, None, None)
    assert bare[0]["state"] == "none" and "props" not in [s["key"] for s in bare]


def test_view_adds_context_agenda_and_yesterday(session_factory):
    with session_factory() as db:
        soon = _match(db, 1, NOW + timedelta(minutes=30))
        later = _match(db, 2, NOW + timedelta(hours=3))
        old = _match(db, 3, NOW - timedelta(days=1), status="finished")
        _early(db, soon, props=True)
        _early(db, later)
        db.add(Injury(match_id=soon.id, player_id=1, team_api_id=1001, name="X", status="out", reason="Injury",
                      fetched_at=NOW))  # fmt: skip
        db.add(Injury(match_id=soon.id, player_id=2, team_api_id=2001, name="Y", status="doubtful", reason="Knock",
                      fetched_at=NOW))  # fmt: skip
        for market, profit in (("corners_ah", 0.9), ("cards_total", -1.0)):
            db.add(PreliveJournalEntry(
                match_id=old.id, market=market, line=-1.0, side="home", selection_label="Mandante",
                odd=1.9, book="pinnacle", model=0.6, market_prob=0.5, edge=0.1, kickoff=old.kickoff_utc,
                decided_at=old.kickoff_utc - timedelta(hours=1), profit=profit, settled_at=NOW - timedelta(hours=20),
            ))  # fmt: skip
        db.commit()
        v = today_board.view(db, uuid.uuid4(), NOW)
        g = next(x for x in v["games"] if x["match_id"] == soon.id)
        assert g["absences"] == {"out": {"home": 1, "away": 0}, "doubtful": {"home": 0, "away": 1}}
        assert g["lineup"] is None and g["counts"] == {"journal": 0, "study": 0, "multiple": 0}
        # o jogo das 17:30 já passou dos 70 min: a próxima decisão é a escalação dele
        assert v["agenda"]["next"][0]["key"] == "lineup" and v["agenda"]["next"][0]["match_id"] == soon.id
        assert {w["match_id"] for w in v["agenda"]["waiting"]} == {soon.id}
        y = v["yesterday"]
        assert y["journal"]["settled"] == 2 and y["journal"]["wins"] == 1 and y["journal"]["expected_wins"] == 1.0
        assert y["journal"]["units"] == -0.1 and y["studies"] == 0 and y["multiple"]["total"] == 0
