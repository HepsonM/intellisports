from datetime import UTC, datetime, timedelta

from intellisports.services import team_matching as tm

T = datetime(2026, 2, 7, 15, tzinfo=UTC)


def test_normalize_name_drops_accents_and_club_prefixes():
    assert tm.normalize_name("Grêmio FBPA") == "gremio"
    assert tm.normalize_name("FC Bayern München") == "bayern munchen"
    assert tm.normalize_name("Brentford FC") == "brentford"


def test_match_by_name_requires_clear_winner():
    candidates = {1: "Brentford", 2: "Brighton", 3: "Man City", 4: "Man United"}
    assert tm.match_by_name("Brentford FC", candidates) == 1
    assert tm.match_by_name("Mystery Town FC", candidates) is None
    assert tm.match_by_name("Brentford", {}) is None


def test_vote_needs_two_votes():
    known = [tm.KnownMatch(T, 1, 2, (3, 0))]
    games = [tm.SourceGame(T, "a", "b", (3, 0))]
    assert tm.vote_by_games(games, known, timedelta(hours=1), use_score=True) == {}


def test_vote_by_kickoff_only_resolves_simultaneous_games():
    """Sem placar, só o horário: jogos simultâneos geram votos falsos, mas o par verdadeiro se repete mais."""
    known, games = [], []
    rounds = [((1, 2), (3, 4)), ((1, 3), (2, 4)), ((4, 1), (3, 2)), ((2, 1), (4, 3))]
    names = {1: "A", 2: "B", 3: "C", 4: "D"}
    for week, pairs in enumerate(rounds):
        when = T + timedelta(days=7 * week)
        for home, away in pairs:  # os dois jogos da rodada no mesmo horário
            known.append(tm.KnownMatch(when, home, away))
            games.append(tm.SourceGame(when + timedelta(minutes=2), names[home], names[away]))
    mapping = tm.vote_by_games(games, known, timedelta(minutes=15), use_score=False)
    assert mapping == {"A": 1, "B": 2, "C": 3, "D": 4}


def test_vote_ignores_games_outside_window():
    known = [tm.KnownMatch(T, 1, 2), tm.KnownMatch(T + timedelta(days=7), 2, 1)]
    games = [tm.SourceGame(T + timedelta(hours=3), "a", "b"), tm.SourceGame(T + timedelta(days=7, hours=3), "b", "a")]
    assert tm.vote_by_games(games, known, timedelta(minutes=15), use_score=False) == {}


def test_two_source_teams_on_same_db_team_are_dropped():
    known = [tm.KnownMatch(T, 1, 2, (1, 0)), tm.KnownMatch(T + timedelta(days=7), 1, 3, (2, 0))]
    games = [
        tm.SourceGame(T, "x", "b", (1, 0)),
        tm.SourceGame(T + timedelta(days=7), "y", "c", (2, 0)),
        tm.SourceGame(T + timedelta(days=14), "x", "c", (0, 0)),
    ]
    known.append(tm.KnownMatch(T + timedelta(days=14), 1, 3, (0, 0)))
    known.append(tm.KnownMatch(T + timedelta(days=21), 1, 2, (5, 5)))
    games.append(tm.SourceGame(T + timedelta(days=21), "y", "b", (5, 5)))
    mapping = tm.vote_by_games(games, known, timedelta(hours=1), use_score=True)
    assert "x" not in mapping and "y" not in mapping


def test_progressive_elimination_resolves_teams_that_only_play_in_shared_slots():
    """O caso do Gladbach na Bundesliga: o time só joga em horários com outros jogos simultâneos.

    "a" tem jogos sozinho no horário e é pareado com folga. "d" só joga junto com "a": sem eliminação, o voto empata
    entre os dois mandantes do horário (1 e 4). Com "a" já pareado ao 1, o 1 deixa de ser candidato e "d" vai para o 4.
    """
    w = timedelta(minutes=15)
    slots = [
        (T, [(1, 2)]),
        (T + timedelta(days=7), [(1, 3)]),
        (T + timedelta(days=14), [(1, 5), (4, 6)]),
        (T + timedelta(days=21), [(1, 6), (4, 5)]),
    ]
    names = {1: "a", 2: "b", 3: "c", 4: "d", 5: "e", 6: "f"}
    known = [tm.KnownMatch(when, h, a) for when, pairs in slots for h, a in pairs]
    games = [tm.SourceGame(when, names[h], names[a]) for when, pairs in slots for h, a in pairs]
    mapping = tm.vote_by_games(games, known, w, use_score=False)
    assert mapping["a"] == 1 and mapping["d"] == 4


def test_initial_pairs_are_used_but_not_returned():
    known = [tm.KnownMatch(T, 1, 2), tm.KnownMatch(T, 3, 4), tm.KnownMatch(T + timedelta(days=7), 3, 2)]
    known += [tm.KnownMatch(T + timedelta(days=7), 1, 4)]
    games = [tm.SourceGame(k.kickoff_utc, k.home_team_id * 10, k.away_team_id * 10) for k in known]
    mapping = tm.vote_by_games(games, known, timedelta(minutes=15), use_score=False, initial={10: 1})
    assert 10 not in mapping and mapping[30] == 3
