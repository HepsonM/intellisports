"""Método do usuário no Diário pré-live: projeção pelos últimos 10 jogos, entrada contra a casa e liquidação."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from intellisports.models import (
    LiveSnapshot,
    Match,
    PreliveJournalEntry,
    PrematchOdds,
    ProtocolRegistration,
    Team,
    User,
)
from intellisports.services import prelive_journal, user_method

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _game(db, kickoff, games=10):
    """Mandante: em casa 6 escanteios a favor e 4 contra; visitante: fora 5 a favor e 3 contra (projeção 9,0)."""
    home, away, other = (Team(country="England", name=n) for n in ("Casa", "Fora", "Outro"))
    db.add_all([home, away, other])
    db.flush()
    for i in range(games):
        when = kickoff - timedelta(days=7 * (i + 1))
        db.add_all([
            Match(league="EPL", season=f"s{i}", kickoff_utc=when, home_team_id=home.id, away_team_id=other.id,
                  status="finished", source="football_data_org", home_goals=1, away_goals=0, home_corners=6,
                  away_corners=4),
            Match(league="EPL", season=f"s{i}", kickoff_utc=when + timedelta(hours=1), home_team_id=other.id,
                  away_team_id=away.id, status="finished", source="football_data_org", home_goals=0, away_goals=1,
                  home_corners=3, away_corners=5),
        ])  # fmt: skip
    match = Match(league="EPL", season="2026/27", kickoff_utc=kickoff, home_team_id=home.id, away_team_id=away.id,
                  status="scheduled", source="football_data_org")  # fmt: skip
    db.add(match)
    db.flush()
    books = {"pinnacle": {"8.5": {"over": 1.60, "under": 2.30}, "10.5": {"over": 2.40, "under": 1.57},
                          "9": {"over": 1.20, "under": 4.50}}}  # fmt: skip
    db.add(PrematchOdds(match_id=match.id, source="api_football_early", captured_at=NOW, books=5,
                        prices={"corners_books": books}))  # fmt: skip
    db.commit()
    return match


def test_projection_uses_home_games_at_home_and_away_games_away(session_factory):
    with session_factory() as db:
        match = _game(db, NOW + timedelta(minutes=60))
        proj = user_method.projection(db, match, "corners")
        assert proj is not None and proj["lam"] == pytest.approx(9.0)  # (6 + 3)/2 + (5 + 4)/2
        assert proj["home_games"] == 10 and proj["away_games"] == 10 and proj["h2h_games"] == 0


def test_too_few_games_gives_no_projection(session_factory):
    with session_factory() as db:
        match = _game(db, NOW + timedelta(minutes=60), games=5)
        assert user_method.projection(db, match, "corners") is None


def test_entry_needs_registration_and_five_points_over_the_book_then_settles(session_factory):
    with session_factory() as db:
        match = _game(db, NOW + timedelta(minutes=60))
        assert user_method.freeze(db, NOW) == 0  # sem registro, nada
        user = User(email="u@x.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.flush()
        assert user_method.register(db, user.id, NOW - timedelta(days=1))
        assert not user_method.register(db, user.id, NOW)  # uma vez só
        regs = list(db.query(ProtocolRegistration))
        assert {r.key for r in regs} == {user_method.KEY, user_method.EXPLORATION_KEY}
        assert all(r.protocol["counts_in_n"] for r in regs)
        assert user_method.freeze(db, NOW) == 1
        assert user_method.freeze(db, NOW) == 0  # um por mercado por jogo
        entry = db.query(PreliveJournalEntry).one()
        # Poisson(9): P(mais de 10,5) ≈ 29% contra 40% da casa sem margem → "menos" com +10 pts; a 8,5 fica abaixo
        # de 5 pts e a linha inteira (9) fica de fora.
        assert (entry.method, entry.market, entry.line, entry.side, entry.odd) == ("user_l10", "corners", 10.5,
                                                                                  "under", 1.57)  # fmt: skip
        assert entry.edge >= user_method.EDGE
        # O Diário do sistema não enxerga a entrada do método (avaliação separada).
        assert prelive_journal.evaluation(db)["total"]["entries"] == 0
        closing = {"corners_books": {"pinnacle": {"10.5": {"over": 2.55, "under": 1.50}}}}
        db.add(PrematchOdds(match_id=match.id, source="api_football", captured_at=NOW + timedelta(minutes=5),
                            books=5, prices=closing))  # fmt: skip
        end = match.kickoff_utc + timedelta(hours=2)
        db.add(LiveSnapshot(source="api_football", match_id=match.id, captured_at=end, status="FT", minute=90,
                            extra=None, home_goals=1, away_goals=0,
                            stats={"home": {"corners": 4}, "away": {"corners": 3}}))  # fmt: skip
        db.commit()
        prelive_journal.settle(db, match.kickoff_utc + timedelta(hours=3))
        db.refresh(entry)
        assert (entry.home_n, entry.away_n) == (4, 3)
        assert entry.profit == pytest.approx(0.57)  # 7 escanteios: o "menos de 10,5" ganhou
        assert entry.clv == pytest.approx(1.57 / 1.50 - 1, abs=1e-4)


def _entries(db, count, start, profit=lambda i: 0.9 if i % 10 < 7 else -1.0):
    """Uma entrada por jogo, já liquidada."""
    home, away = (Team(country="England", name=f"{n}{count}") for n in "AB")
    db.add_all([home, away])
    db.flush()
    for i in range(count):
        at = start + timedelta(hours=i)
        match = Match(league="EPL", season=f"s{i}", kickoff_utc=at, home_team_id=home.id, away_team_id=away.id,
                      status="finished", source="football_data_org")  # fmt: skip
        db.add(match)
        db.flush()
        db.add(PreliveJournalEntry(match_id=match.id, market="corners", method="user_l10", line=9.5, side="under",
                                   selection_label="x", odd=1.9, book="pinnacle", model=0.6, market_prob=0.5, edge=0.1,
                                   kickoff=at, decided_at=at - timedelta(hours=1), price_at=at, profit=profit(i),
                                   settled_at=at + timedelta(hours=2)))  # fmt: skip
    db.commit()


def test_v2_counts_only_entries_decided_after_registration_and_evaluates_once(session_factory):
    with session_factory() as db:
        assert user_method.run_v2(db, NOW) == "v2 não registrado"
        user = User(email="u@x.com", password_hash="x", adult_confirmed_at=NOW)
        db.add(user)
        db.flush()
        assert user_method.register_v2(db, user.id, NOW)
        assert not user_method.register_v2(db, user.id, NOW)
        # 5 decididas antes do registro (até NOW + 4 h − 1 h − 4 h) ficam de fora; 399 válidas ainda não avaliam.
        _entries(db, 5 + 399, NOW - timedelta(hours=4) + timedelta(minutes=1))
        later = NOW + timedelta(days=30)
        assert user_method.run_v2(db, later) == "v2 com 399 de 400"
        assert not user_method.section_v2(db, user.id)["ready"]
        _entries(db, 5, NOW + timedelta(days=20))
        assert user_method.run_v2(db, later) == "v2 avaliado: approved"
        section = user_method.section_v2(db, user.id)
        assert section["ready"] and section["final"]["entries"] == 400 and section["collected"] == 400
        assert user_method.run_v2(db, later) == "v2 encerrado"  # uma avaliação só


def test_clustered_p_is_larger_when_entries_share_the_game():
    profits = np.array([0.9, 0.9, 0.9, -1.0, -1.0, -1.0, 0.9, 0.9, 0.9, 0.9, 0.9, 0.9])
    alone = user_method.clustered_p(profits, np.arange(12))
    grouped = user_method.clustered_p(profits, np.repeat(np.arange(4), 3))
    assert alone is not None and grouped is not None and grouped > alone
