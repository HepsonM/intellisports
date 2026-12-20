"""Coletor de vários jogos (API-Football Pro): agenda, pareamento, fotos em lote, odds pré-jogo, ritmo e recuo."""

from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet

from intellisports.config import Settings
from intellisports.models import (
    AlertRule,
    JobRun,
    LiveSnapshot,
    LiveTrack,
    Match,
    Notification,
    PrematchOdds,
    SourceQuota,
    Team,
    TeamAlias,
    User,
)
from intellisports.services import api_football, live, live_feed, live_model
from intellisports.services.http import HttpResponse

KICKOFF = datetime(2026, 11, 25, 20, 0, tzinfo=UTC)
CLUB_CODES = {"Arsenal": 42, "Arsenal FC": 42, "Flamengo": 127, "River Plate": 435}


def fx(fid, league, home, away, status="NS", minute=None, kickoff=KICKOFF, season=2026, goals=(None, None)):
    # O código do clube sai do nome: na fonte, o mesmo clube tem o mesmo código em qualquer jogo.
    home_id, away_id = (CLUB_CODES.get(home, fid * 10), CLUB_CODES.get(away, fid * 10 + 1))
    return {
        "fixture": {"id": fid, "timestamp": int(kickoff.timestamp()), "status": {"short": status, "elapsed": minute}},
        "league": {"id": league, "season": season},
        "teams": {"home": {"id": home_id, "name": home}, "away": {"id": away_id, "name": away}},
        "goals": {"home": goals[0], "away": goals[1]},
        "events": [],
        "statistics": [
            {
                "team": {"id": home_id},
                "statistics": [
                    {"type": "Shots on Goal", "value": 2},
                    {"type": "Shots insidebox", "value": 3},
                    {"type": "expected_goals", "value": "0.61"},
                ],
            },
            {"team": {"id": away_id}, "statistics": [{"type": "Shots on Goal", "value": 0}]},
        ]
        if status not in ("NS", "TBD")
        else [],
    }


def odds_body(pinnacle=(2.0, 3.6, 3.9), other=(1.95, 3.5, 4.0), broken=(1.01, 1.01, 1.01)):
    def book(name, prices):
        return {
            "name": name,
            "bets": [
                {
                    "name": "Match Winner",
                    "values": [
                        {"value": "Home", "odd": str(prices[0])},
                        {"value": "Draw", "odd": str(prices[1])},
                        {"value": "Away", "odd": str(prices[2])},
                    ],
                },
                {
                    "name": "Goals Over/Under",
                    "values": [{"value": "Over 2.5", "odd": "1.9"}, {"value": "Under 2.5", "odd": "1.95"}],
                },
            ],
        }

    return [{"bookmakers": [book("Pinnacle", pinnacle), book("Bet365", other), book("Broken", broken)]}]


class FakeApi:
    def __init__(self, limit="7500"):
        self.calls: list[str] = []
        self.limit = limit
        self.routes: dict[str, list] = {}
        self.status = 200

    def __call__(self, url, headers=None, **_):
        self.calls.append(url)
        path = url.split("v3.football.api-sports.io")[1]
        body = next((v for k, v in self.routes.items() if path.startswith(k)), [])
        return HttpResponse(
            self.status,
            {"errors": [], "response": body},
            {"x-ratelimit-requests-remaining": "7000", "x-ratelimit-requests-limit": self.limit},
        )


@pytest.fixture
def world(session_factory):
    live_feed.reset()
    settings = Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="j" * 40,
        credentials_encryption_key=Fernet.generate_key().decode(),
        api_football_api_key="k" * 32,
    )
    with session_factory() as db:
        user = User(email="f@exemplo.com", password_hash="x", adult_confirmed_at=KICKOFF)
        arsenal, chelsea = Team(country="England", name="Arsenal"), Team(country="England", name="Chelsea")
        db.add_all([user, arsenal, chelsea])
        db.flush()
        epl = Match(
            league="EPL",
            season="2026/27",
            kickoff_utc=KICKOFF,
            home_team_id=arsenal.id,
            away_team_id=chelsea.id,
            status="scheduled",
            source="football_data_org",
        )
        db.add(epl)
        db.commit()
        return session_factory, settings, user.id, epl.id


def paid(db, limit=7500, at=KICKOFF):
    db.merge(SourceQuota(source="api_football", remaining=7000, limit_day=limit, updated_at=at))
    db.commit()


def test_schedule_links_calendar_and_creates_cup_games(world):
    factory, settings, _, epl_id = world
    api = FakeApi()
    api.routes["/fixtures?date="] = [
        fx(901, 2, "Arsenal FC", "Sabah FA", kickoff=KICKOFF + timedelta(hours=1)),  # Champions
        fx(900, 39, "Arsenal", "Chelsea"),  # Premier League: pareia com o calendário
        fx(902, 270, "PSG", "Lyon"),  # liga 270: fora das competições
    ]
    with factory() as db:
        detail = live_feed.run_schedule(db, settings, KICKOFF - timedelta(hours=5), api)
        assert len(api.calls) == 3 and "date=2026-11-25" in api.calls[0] and "date=2026-11-27" in api.calls[2]
        assert db.get(Match, epl_id).api_football_id == 900
        ucl = db.query(Match).filter(Match.league == "UCL").one()
        assert ucl.api_football_id == 901 and ucl.season == "2026/27" and ucl.status == "scheduled"
        # "Arsenal FC" é parecido o bastante com o Arsenal do banco; o Sabah vira um time novo.
        assert ucl.home_team_id == db.get(Match, epl_id).home_team_id
        assert db.get(Team, ucl.away_team_id).country == "World"
        assert db.query(Match).count() == 2
        assert "1 jogos criados" in detail and "1 pareados" in detail
        # Rodar de novo não duplica nada.
        live_feed.run_schedule(db, settings, KICKOFF - timedelta(hours=4), api)
        assert db.query(Match).count() == 2


def test_cup_rematch_in_same_season_gets_suffix(world):
    factory, settings, _, _ = world
    api = FakeApi()
    api.routes["/fixtures?date="] = [
        fx(911, 13, "Flamengo", "River Plate", kickoff=KICKOFF),
        fx(912, 13, "Flamengo", "River Plate", kickoff=KICKOFF + timedelta(hours=1)),
    ]
    with factory() as db:
        live_feed.run_schedule(db, settings, KICKOFF - timedelta(hours=5), api)
        seasons = sorted(m.season for m in db.query(Match).filter(Match.league == "LIBERTADORES"))
        assert seasons == ["2026", "2026#2"]


def test_ambiguous_team_name_is_not_forced(world):
    factory, _, _, _ = world
    with factory() as db:
        db.add_all([Team(country="England", name="Bristol City"), Team(country="England", name="Bristol Rovers")])
        db.commit()
        league = live_feed.LIVE_ONLY_LEAGUES["CHAMPIONSHIP"]
        team_id = live_feed.resolve_team(db, league, "Bristol")
        assert db.get(Team, team_id).name == "Bristol"  # sem par seguro: time novo, nunca o errado
        db.add(TeamAlias(source="api_football", country="England", alias="Bristol C", team_id=2))
        db.commit()
        assert live_feed.resolve_team(db, league, "Bristol C") == 2  # apelido gravado vence


def test_team_code_wins_over_name_and_new_team_keeps_code(world):
    """'Atletico Goianiense' (API) × 'Atletico GO' (CSVs): pelo nome era ambíguo e virava time repetido."""
    factory, _, _, _ = world
    with factory() as db:
        go = Team(country="Brazil", name="Atletico GO", api_football_id=144)
        db.add_all([go, Team(country="Brazil", name="Atletico-MG")])
        db.commit()
        league = live_feed.LIVE_ONLY_LEAGUES["BRASILEIRAO_B"]
        assert live_feed.resolve_team(db, league, "Atletico Goianiense", 144) == go.id
        new_id = live_feed.resolve_team(db, league, "Clube Novo FC", 9999)
        assert db.get(Team, new_id).api_football_id == 9999
        assert live_feed.resolve_team(db, league, "Clube Novo (outro nome)", 9999) == new_id


def test_parse_odds_uses_only_plausible_complete_markets():
    books, prices = live_feed.parse_odds(odds_body())
    assert books == 2  # a casa com soma de probabilidades absurda fica de fora
    assert prices["pinnacle"]["1x2"] == {"home": 2.0, "draw": 3.6, "away": 3.9}
    assert prices["market_avg"]["1x2"]["home"] == pytest.approx(1.975)
    assert prices["market_avg"]["ou2.5"] == {"over": 1.9, "under": 1.95}
    assert live_feed.parse_odds([]) == (0, {})


def test_poll_batches_live_games_tracks_and_finishes(world):
    factory, settings, user_id, epl_id = world
    api = FakeApi()
    with factory() as db:
        paid(db)
        match = db.get(Match, epl_id)
        match.api_football_id = 900
        db.add(
            AlertRule(user_id=user_id, created_at=KICKOFF, name="regra", hypothesis="h" * 10, config={}, active=True)
        )
        db.commit()
        track = live.start(db, user_id, epl_id, KICKOFF + timedelta(minutes=5))  # o acompanhamento do protocolo v1
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "1H", 6, goals=(0, 0))]
        now = KICKOFF + timedelta(minutes=6)
        assert live_feed.poll_due(db, settings, now, api, sleep=lambda s: None) == 1
        assert api.calls == [
            "https://v3.football.api-sports.io/fixtures?ids=900",
            "https://v3.football.api-sports.io/odds/live",
        ]
        snap = db.query(LiveSnapshot).one()
        assert snap.source == "api_football" and snap.stats["home"]["xg"] == 0.61
        assert track.polls == 1 and track.api_fixture_id == 900
        # O acompanhamento não chama a fonte de novo: o coletor de vários jogos já cobre o jogo.
        assert live.poll_due(db, settings, now + timedelta(minutes=5), api) == 0 and len(api.calls) == 2
        # Ritmo: no máximo uma volta a cada 30 segundos (com folga na cota).
        assert live_feed.poll_due(db, settings, now + timedelta(seconds=20), api) == 0 and len(api.calls) == 2
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "FT", 90, goals=(2, 1))]
        assert live_feed.poll_due(db, settings, now + timedelta(minutes=100), api, sleep=lambda s: None) == 1
        assert track.status == "finished" and db.get(Match, epl_id).status == "finished"
        assert db.get(JobRun, "live_feed").ok
        # Jogo encerrado: nenhuma requisição a mais, mesmo se o calendário atrasar o status.
        db.get(Match, epl_id).status = "live"
        db.commit()
        calls = len(api.calls)
        assert live_feed.poll_due(db, settings, now + timedelta(minutes=102), api) == 0 and len(api.calls) == calls


def test_photos_every_30_seconds_keep_one_per_minute(world):
    """Com folga na cota (19/12/2026): volta a cada 30 s, a foto do mesmo minuto substitui a anterior e as odds ao vivo
    continuam 1 vez por minuto. Sem folga (ou saldo desconhecido), volta ao ritmo de 1 minuto."""

    factory, settings, _, epl_id = world
    api = FakeApi()
    with factory() as db:
        paid(db)
        db.get(Match, epl_id).api_football_id = 900
        now = KICKOFF + timedelta(minutes=6)
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "1H", 6, goals=(0, 0))]
        assert live_feed.poll_due(db, settings, now, api, sleep=lambda s: None) == 1
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "1H", 6, goals=(1, 0))]
        later = now + timedelta(seconds=30)
        assert live_feed.poll_due(db, settings, later, api, sleep=lambda s: None) == 1
        snap = db.query(LiveSnapshot).one()  # mesmo minuto: a foto foi atualizada, não duplicada
        assert snap.home_goals == 1 and snap.captured_at.replace(tzinfo=UTC) == later
        assert [c.rsplit("/", 1)[-1] for c in api.calls].count("live") == 1  # odds ao vivo só 1 vez no minuto
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "1H", 7, goals=(1, 0))]
        assert live_feed.poll_due(db, settings, now + timedelta(seconds=60), api, sleep=lambda s: None) == 1
        assert db.query(LiveSnapshot).count() == 2
        db.get(SourceQuota, "api_football").remaining = 1000  # cota apertada: 1 volta por minuto
        db.commit()
        calls = len(api.calls)
        assert live_feed.poll_due(db, settings, now + timedelta(seconds=90), api) == 0 and len(api.calls) == calls


def test_more_than_20_games_are_split_and_spaced(world):
    factory, settings, _, _ = world
    api = FakeApi()
    pauses: list[float] = []
    with factory() as db:
        paid(db)
        for i in range(25):
            home, away = Team(country="World", name=f"H{i}"), Team(country="World", name=f"A{i}")
            db.add_all([home, away])
            db.flush()
            db.add(
                Match(
                    league="UCL",
                    season="2026/27",
                    kickoff_utc=KICKOFF,
                    home_team_id=home.id,
                    away_team_id=away.id,
                    status="live",
                    source="api_football",
                    api_football_id=1000 + i,
                )
            )
        db.commit()
        live_feed.poll_due(db, settings, KICKOFF + timedelta(minutes=30), api, sleep=pauses.append)
        ids = [call.split("ids=")[1].split("-") for call in api.calls]
        assert [len(chunk) for chunk in ids] == [20, 5]
        assert pauses == [live_feed.SPACING_SECONDS]


def test_rate_limit_backs_off_and_warns_once(world):
    factory, settings, user_id, epl_id = world
    api = FakeApi()
    with factory() as db:
        paid(db)
        db.get(Match, epl_id).api_football_id = 900
        db.commit()
        live.start(db, user_id, epl_id, KICKOFF + timedelta(minutes=5))
        api.status = 429
        now = KICKOFF + timedelta(minutes=10)
        assert live_feed.poll_due(db, settings, now, api) == 0
        assert live_feed._state.backoff == timedelta(minutes=2)
        assert live_feed.poll_due(db, settings, now + timedelta(minutes=1), api) == 0 and len(api.calls) == 1
        assert live_feed.poll_due(db, settings, now + timedelta(minutes=2), api) == 0 and len(api.calls) == 2
        assert live_feed._state.backoff == timedelta(minutes=4)
        assert db.query(Notification).filter(Notification.title.like("API-Football: excesso%")).count() == 1
        assert not db.get(JobRun, "live_feed").ok
        api.status = 200
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "1H", 20)]
        assert live_feed.poll_due(db, settings, now + timedelta(minutes=6), api) == 1
        assert live_feed._state.backoff is None


def test_free_plan_keeps_the_old_one_game_mode(world):
    factory, settings, user_id, epl_id = world
    api = FakeApi(limit="100")
    with factory() as db:
        paid(db, limit=100)
        db.get(Match, epl_id).api_football_id = 900
        db.commit()
        assert live_feed.poll_due(db, settings, KICKOFF + timedelta(minutes=10), api) == 0 and api.calls == []
        assert live_feed.run_schedule(db, settings, KICKOFF, api) == "plano grátis: agenda desligada"
        assert not live.covered_by_feed(db, db.get(Match, epl_id), KICKOFF)


def test_prematch_odds_once_then_used_for_strength(world):
    factory, settings, _, epl_id = world
    api = FakeApi()
    api.routes["/odds?fixture="] = odds_body()
    with factory() as db:
        paid(db)
        db.get(Match, epl_id).api_football_id = 900
        db.commit()
        assert live_feed.poll_due(db, settings, KICKOFF - timedelta(hours=2), api) == 0 and api.calls == []
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=50), api)
        odds_calls = [c for c in api.calls if "/odds?" in c]
        assert odds_calls == ["https://v3.football.api-sports.io/odds?fixture=900"]
        assert any("/fixtures?ids=900" in c for c in api.calls)  # a escalação também é procurada (desde 02/12)
        row = db.get(PrematchOdds, (epl_id, "api_football"))
        assert row.books == 2
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=40), api)
        assert len([c for c in api.calls if "/odds?" in c]) == 1  # uma foto por jogo basta
        lambdas, label = live.prematch_lambdas(db, db.get(Match, epl_id))
        assert "Pinnacle" in label and lambdas != live_model.DEFAULT_LAMBDAS and lambdas[0] > lambdas[1]


def test_quota_reserve_scales_with_plan(world):
    factory, _, _, _ = world
    with factory() as db:
        assert api_football.quota_reserve(db) == api_football.QUOTA_RESERVE
        paid(db)
        assert api_football.quota_reserve(db) == 375


def test_live_overview_lists_cup_games_as_automatic(client, auth_headers, session_factory):
    with session_factory() as db:
        paid(db, at=datetime.now(UTC))
        home, away = Team(country="World", name="Sabah FA"), Team(country="World", name="Barcelona")
        db.add_all([home, away])
        db.flush()
        db.add(
            Match(
                league="UCL",
                season="2026/27",
                kickoff_utc=datetime.now(UTC) - timedelta(minutes=10),
                home_team_id=home.id,
                away_team_id=away.id,
                status="live",
                source="api_football",
                api_football_id=4242,
            )
        )
        db.commit()
    body = client.get("/api/live", headers=auth_headers).json()
    game = next(m for m in body["matches"] if m["league"] == "UCL")
    assert game["auto_source"] == "api_football"
    _ = LiveTrack  # o acompanhamento manual continua disponível nas 5 ligas


def test_old_plan_info_is_not_trusted(world):
    """Saldo do plano grátis de ontem não pode desligar o Pro de hoje: a próxima resposta da fonte decide."""
    factory, _, _, _ = world
    with factory() as db:
        paid(db, limit=100, at=KICKOFF - timedelta(days=1))
        assert api_football.paid_plan(db, KICKOFF) is None
        paid(db, limit=100, at=KICKOFF - timedelta(hours=1))
        assert api_football.paid_plan(db, KICKOFF) is False


def test_board_shows_live_games_with_pressure_and_momentum(client, auth_headers, session_factory):
    now = datetime.now(UTC)
    with session_factory() as db:
        paid(db, at=now)
        home, away = Team(country="World", name="Casa"), Team(country="World", name="Fora")
        db.add_all([home, away])
        db.flush()
        game = Match(
            league="UCL",
            season="2026/27",
            kickoff_utc=now - timedelta(minutes=40),
            home_team_id=home.id,
            away_team_id=away.id,
            status="live",
            source="api_football",
            api_football_id=777,
        )
        db.add(game)
        db.flush()
        for minute in range(2, 32, 2):
            db.add(
                LiveSnapshot(
                    source="api_football",
                    match_id=game.id,
                    captured_at=now - timedelta(minutes=32 - minute),
                    status="1H",
                    minute=minute,
                    extra=None,
                    home_goals=0,
                    away_goals=0,
                    stats={
                        "home": {"shots_on": minute, "xg": minute / 20, "corners": 1},
                        "away": {"shots_on": 0, "xg": 0.1, "corners": 0},
                    },
                )
            )
        db.commit()
    body = client.get("/api/live/board", headers=auth_headers).json()
    row = next(r for r in body["rows"] if r["match_id"] == game.id)
    assert row["status"] == "live" and row["minute"] == 30 and row["source"] == "api_football"
    assert row["stats"] == {}  # a lista não usa as estatísticas (19/12/2026): a ficha do jogo tem
    assert len(row["momentum"]) == 15 and row["pressure_now"][0] > row["pressure_now"][1]
    minute, home, away = row["momentum"][-1]  # mini gráfico compacto: (minuto, mandante, visitante)
    assert minute == 30 and home > away
    assert row["hot"] == "home"  # um chute no gol por minuto, por 30 minutos
    assert abs(sum(row["next_goal"]) - 1) < 1e-6


def live_odds_item(fid=900, suspended=False):
    return {
        "fixture": {"id": fid, "status": {"elapsed": 63}},
        "teams": {"home": {"goals": 1}, "away": {"goals": 0}},
        "status": {"stopped": False, "blocked": False, "finished": False},
        "update": "2026-11-25T20:03:30+00:00",
        "odds": [
            {
                "name": "Fulltime Result",
                "values": [
                    {"value": "Home", "odd": "1.444", "suspended": False},
                    {"value": "Draw", "odd": "3.75", "suspended": suspended},
                    {"value": "Away", "odd": "9", "suspended": False},
                ],
            },
            {
                "name": "Which team will score the 2nd goal?",
                "values": [
                    {"value": "1", "odd": "2.2", "suspended": False},
                    {"value": "No goal", "odd": "2.5", "suspended": False},
                    {"value": "2", "odd": "5", "suspended": False},
                ],
            },
            {
                "name": "Over/Under Line",
                "values": [
                    {"value": "Over", "odd": "1.8", "handicap": "1.75", "main": True, "suspended": False},
                    {"value": "Under", "odd": "1.95", "handicap": "1.75", "main": True, "suspended": False},
                    {"value": "Over", "odd": "2.6", "handicap": "2.25", "main": False, "suspended": False},
                    {"value": "Under", "odd": "1.45", "handicap": "2.25", "main": False, "suspended": False},
                ],
            },
            {"name": "Match Corners", "values": [{"value": "Over", "odd": "2", "handicap": "9"}]},
        ],
    }


def test_parse_live_odds_keeps_main_markets_and_drops_suspended():
    row = live_feed.parse_live_odds(live_odds_item(), 1, KICKOFF)
    assert row.minute == 63 and (row.home_goals, row.away_goals) == (1, 0) and not row.blocked
    assert row.markets["1x2"] == {"home": 1.444, "draw": 3.75, "away": 9.0}
    assert row.markets["next_goal"] == {"n": 2, "home": 2.2, "none": 2.5, "away": 5.0}
    assert row.markets["ou"] == {"line": 1.75, "over": 1.8, "under": 1.95}  # só a linha principal
    assert set(row.markets) == {"1x2", "next_goal", "ou"}
    suspended = live_feed.parse_live_odds(live_odds_item(suspended=True), 1, KICKOFF)
    assert "1x2" not in suspended.markets  # mercado com seleção suspensa não entra


def test_poll_stores_live_odds_only_for_our_live_games(world):
    from intellisports.models import LiveOdds

    factory, settings, _, epl_id = world
    api = FakeApi()
    with factory() as db:
        paid(db)
        db.get(Match, epl_id).api_football_id = 900
        db.commit()
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "2H", 63, goals=(1, 0))]
        api.routes["/odds/live"] = [live_odds_item(900), live_odds_item(12345)]  # o segundo não é nosso
        live_feed.poll_due(db, settings, KICKOFF + timedelta(minutes=80), api, sleep=lambda s: None)
        assert api.calls[-1].endswith("/odds/live")
        row = db.query(LiveOdds).one()
        assert row.match_id == epl_id and row.markets["next_goal"]["n"] == 2
        assert "1 odds ao vivo" in db.get(JobRun, "live_feed").detail
        # Sem jogo em andamento, nenhuma chamada de odds ao vivo.
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "FT", 90, goals=(1, 0))]
        calls = len(api.calls)
        live_feed.poll_due(db, settings, KICKOFF + timedelta(minutes=120), api, sleep=lambda s: None)
        assert len(api.calls) == calls + 1 and not api.calls[-1].endswith("/odds/live")


def test_match_view_shows_live_market_without_margin_next_to_model(client, auth_headers, session_factory):
    from intellisports.models import LiveOdds

    now = datetime.now(UTC)
    with session_factory() as db:
        home, away = Team(country="World", name="M1"), Team(country="World", name="M2")
        db.add_all([home, away])
        db.flush()
        game = Match(
            league="UCL",
            season="2026/27",
            kickoff_utc=now - timedelta(minutes=70),
            home_team_id=home.id,
            away_team_id=away.id,
            status="live",
            source="api_football",
        )
        db.add(game)
        db.flush()
        db.add(
            LiveSnapshot(
                source="api_football",
                match_id=game.id,
                captured_at=now,
                status="2H",
                minute=63,
                extra=None,
                home_goals=1,
                away_goals=0,
                stats={"home": {}, "away": {}},
            )
        )
        db.add(live_feed.parse_live_odds(live_odds_item(), game.id, now))
        db.commit()
        _ = LiveOdds
    body = client.get(f"/api/live/matches/{game.id}", headers=auth_headers).json()
    rows = {r["market"]: r for r in body["market"]["rows"]}
    assert set(rows) == {"1x2", "next_goal", "ou"}
    fair = [s["fair"] for s in rows["1x2"]["selections"]]
    assert abs(sum(fair) - 1) < 1e-9 and rows["1x2"]["overround"] > 0
    assert all(s["model"] is not None for s in rows["next_goal"]["selections"])
    assert all(s["model"] is None for s in rows["ou"]["selections"])  # o modelo não tem linhas quebradas


def test_interrupted_match_keeps_being_polled(session_factory):
    """Jogo interrompido (INT) ou suspenso (SUSP) pode voltar: continua na janela; encerrado (FT) ou abandonado sai."""
    from intellisports.models import LiveSnapshot, Match, Team

    now = datetime(2026, 11, 26, 18, 30, tzinfo=UTC)
    with session_factory() as db:
        home, away = Team(country="Turkey", name="Besiktas"), Team(country="Israel", name="Hapoel")
        db.add_all([home, away])
        db.flush()
        ids = []
        for i, last in enumerate(("INT", "SUSP", "FT", "ABD")):
            m = Match(
                league="UEL", season=f"20{10 + i}/{11 + i}", kickoff_utc=now - timedelta(minutes=45),
                home_team_id=home.id, away_team_id=away.id, status="live", api_football_id=100 + i,
                source="api_football",
            )  # fmt: skip
            db.add(m)
            db.flush()
            db.add(
                LiveSnapshot(
                    match_id=m.id, captured_at=now, status=last, minute=0, home_goals=0, away_goals=0,
                    stats={}, source="api_football",
                )
            )  # fmt: skip
            ids.append(m.id)
        db.flush()
        assert [m.id for m in live_feed.window_matches(db, now)] == ids[:2]


def test_events_follow_the_source_when_it_corrects_a_goal(session_factory):
    """Gol anulado ou trocado pela fonte sai do banco; lista vazia (resposta incompleta) não apaga nada."""
    from intellisports.models import LiveEvent, Match, Team

    now = datetime(2026, 11, 26, 18, 0, tzinfo=UTC)
    goal = api_football.FixtureEvent(minute=11, extra=0, side="home", type="Goal", detail="Normal Goal", player="")
    named = api_football.FixtureEvent(
        minute=19, extra=0, side="home", type="Goal", detail="Normal Goal", player="Iago Aspas"
    )
    with session_factory() as db:
        home, away = Team(country="Spain", name="Celta"), Team(country="England", name="Bournemouth")
        db.add_all([home, away])
        db.flush()
        m = Match(
            league="UEL", season="2026/27", kickoff_utc=now, home_team_id=home.id, away_team_id=away.id,
            status="live", api_football_id=1, source="api_football",
        )  # fmt: skip
        db.add(m)
        db.flush()
        assert live.sync_events(db, m.id, [goal], now, "api_football") == (1, 0)
        db.flush()
        # A fonte tirou o gol dos 11' e não pôs outro perto: vira gol anulado (VAR), não conta como gol.
        assert live.sync_events(db, m.id, [named], now, "api_football") == (1, 0)
        db.flush()
        assert live.sync_events(db, m.id, [], now, "api_football") == (0, 0)
        db.flush()
        assert live.sync_events(db, m.id, [named], now, "api_football") == (0, 0)  # o anulado fica
        db.flush()
        rows = db.query(LiveEvent).filter(LiveEvent.match_id == m.id).order_by(LiveEvent.minute).all()
        assert [(r.minute, r.type, r.detail, r.player) for r in rows] == [
            (11, "Var", live.RETRACTED_GOAL, ""),
            (19, "Goal", "Normal Goal", "Iago Aspas"),
        ]
        # Correção (mesmo time, minuto vizinho, autor preenchido): o antigo sai.
        fixed = api_football.FixtureEvent(
            minute=20, extra=0, side="home", type="Goal", detail="Normal Goal", player="I. Aspas"
        )
        assert live.sync_events(db, m.id, [fixed], now, "api_football") == (1, 1)
        db.flush()
        goals = db.query(LiveEvent).filter(LiveEvent.match_id == m.id, LiveEvent.type == "Goal").all()
        assert [(g.minute, g.player) for g in goals] == [(20, "I. Aspas")]


def test_parse_odds_keeps_card_lines_per_book():
    body = odds_body()
    pin, b365 = body[0]["bookmakers"][0], body[0]["bookmakers"][1]
    pin["bets"].append(
        {
            "name": "Cards Over/Under",
            "values": [
                {"value": "Over 3.5", "odd": "1.46"},
                {"value": "Under 3.5", "odd": "2.63"},
                {"value": "Over 4.5", "odd": "2.07"},
                {"value": "Under 4.5", "odd": "1.78"},
            ],
        }
    )
    b365["bets"].append(
        {
            "name": "Cards Over/Under",
            "values": [{"value": "Over 4.5", "odd": "1.83"}, {"value": "Under 4.5", "odd": "1.83"}],
        }
    )
    _, prices = live_feed.parse_odds(body)
    assert prices["cards_lines"]["pinnacle"]["3.5"] == {"over": 1.46, "under": 2.63}
    assert prices["cards_lines"]["bet365"] == {"4.5": {"over": 1.83, "under": 1.83}}


def test_early_odds_separate_source_refresh_and_quota_floor(world):
    """Odds antecipadas: fonte própria (a foto de 1 h antes fica intocada), renovação a cada 3 h, piso do ao vivo."""
    factory, settings, _, epl_id = world
    api = FakeApi()
    api.routes["/odds?fixture="] = odds_body()
    now = KICKOFF - timedelta(hours=20)
    with factory() as db:
        paid(db, at=now)
        db.get(Match, epl_id).api_football_id = 555
        db.commit()
        assert (
            live_feed.run_early_odds(db, settings, now, api, sleep=lambda s: None)
            == "1 de 1 jogos consultados, 1 com odds"
        )
        assert db.get(PrematchOdds, (epl_id, live_feed.EARLY_SOURCE)).books == 2
        assert db.get(PrematchOdds, (epl_id, "api_football")) is None  # a foto de 1 h antes não é tocada
        # Antes de 3 h, não consulta de novo; depois, renova.
        assert live_feed.run_early_odds(db, settings, now + timedelta(hours=1), api, sleep=lambda s: None).startswith(
            "0 de 0"
        )
        later = now + timedelta(hours=3)
        paid(db, at=later)
        assert live_feed.run_early_odds(db, settings, later, api, sleep=lambda s: None).startswith("1 de 1")
        # Cota no piso do ao vivo: para sem consultar.
        db.merge(
            SourceQuota(source="api_football", remaining=2400, limit_day=7500, updated_at=later + timedelta(hours=3))
        )
        db.commit()
        assert live_feed.run_early_odds(db, settings, later + timedelta(hours=3), api, sleep=lambda s: None).startswith(
            "0 de 1"
        )


def test_parse_odds_keeps_shots_on_target_lines():
    body = odds_body()
    body[0]["bookmakers"][1]["bets"].append(
        {
            "name": "Total ShotOnGoal",
            "values": [{"value": "Over 9.5", "odd": "1.83"}, {"value": "Under 9.5", "odd": "1.83"}],
        }
    )
    _, prices = live_feed.parse_odds(body)
    assert prices["shots_on_books"] == {"bet365": {"9.5": {"over": 1.83, "under": 1.83}}}


def test_parse_odds_keeps_team_corner_lines():
    body = odds_body()
    body[0]["bookmakers"][1]["bets"] += [
        {
            "name": "Home Corners Over/Under",
            "values": [{"value": "Over 5.5", "odd": "1.8"}, {"value": "Under 5.5", "odd": "1.91"}],
        },
        {
            "name": "Away Corners Over/Under",
            "values": [{"value": "Over 3.5", "odd": "1.67"}, {"value": "Under 3.5", "odd": "2.1"}],
        },
    ]
    _, prices = live_feed.parse_odds(body)
    assert prices["home_corners_books"] == {"bet365": {"5.5": {"over": 1.8, "under": 1.91}}}
    assert prices["away_corners_books"]["bet365"]["3.5"]["under"] == 2.1


def lineup_fx(fid, n_home=11, n_away=11):
    item = fx(fid, 39, "Arsenal", "Chelsea")

    def xi(base, n):
        return [{"player": {"id": base + i, "name": f"{'H' if base == 100 else 'A'}{i}"}} for i in range(n)]

    home_id, away_id = item["teams"]["home"]["id"], item["teams"]["away"]["id"]
    item["lineups"] = [{"team": {"id": home_id}, "startXI": xi(100, n_home)},
                       {"team": {"id": away_id}, "startXI": xi(200, n_away)}]  # fmt: skip
    return item


def test_starting_xi_only_with_both_full_lineups():
    xi = live_feed.parse_starting_xi(lineup_fx(900))
    assert xi is not None and xi["home"][0] == 100 and len(xi["away"]) == 11 and xi["names"]["200"] == "A0"
    assert live_feed.parse_starting_xi(lineup_fx(900, n_away=0)) is None
    assert live_feed.parse_starting_xi(fx(900, 39, "Arsenal", "Chelsea")) is None


def test_props_lineup_then_closing_snapshot(world, monkeypatch):
    factory, settings, _, epl_id = world
    decided: list[int] = []
    from intellisports.services import player_props_protocol

    monkeypatch.setattr(player_props_protocol, "decide_safely", lambda db, match, now: decided.append(match.id))
    api = FakeApi()
    shots = [{"name": "Bet365", "bets": [{"name": "Home Player Shots", "values": [{"value": "H1 - 2", "odd": "2.1"}]}]}]
    with factory() as db:
        paid(db)
        match = db.get(Match, epl_id)
        match.api_football_id = 900
        db.add(PrematchOdds(match_id=epl_id, source=live_feed.EARLY_SOURCE, captured_at=KICKOFF - timedelta(hours=5),
                            books=1, prices={"player_shots_books": {"bet365": {"H1": {"2": 2.0}}}}))  # fmt: skip
        db.commit()
        # 45 min antes: escalação ainda não saiu; nada gravado, nova tentativa só depois de 5 min.
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea")]
        api.routes["/odds?fixture="] = [{"bookmakers": shots}]
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=45), api, sleep=lambda s: None)
        assert db.get(PrematchOdds, (epl_id, live_feed.LINEUP_SOURCE)) is None
        calls = len(api.calls)
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=43), api, sleep=lambda s: None)
        assert len(api.calls) == calls
        # 30 min antes: escalação saiu; foto de odds com a escalação e decisão.
        api.routes["/fixtures?ids="] = [lineup_fx(900)]
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=30), api, sleep=lambda s: None)
        row = db.get(PrematchOdds, (epl_id, live_feed.LINEUP_SOURCE))
        assert row.prices["lineup"]["home"][1] == 101
        assert row.prices["player_shots_books"]["bet365"]["H1"] == {"2": 2.1}
        assert decided == [epl_id]
        # 5 min antes: foto de fechamento, uma vez só.
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=5), api, sleep=lambda s: None)
        assert db.get(PrematchOdds, (epl_id, live_feed.CLOSE_SOURCE)) is not None
        calls = len(api.calls)
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=3), api, sleep=lambda s: None)
        assert len(api.calls) == calls


def test_lineup_of_every_game_without_odds_when_no_player_props(world):
    factory, settings, _, epl_id = world
    api = FakeApi()
    with factory() as db:
        paid(db)
        db.get(Match, epl_id).api_football_id = 900
        db.add(PrematchOdds(match_id=epl_id, source=live_feed.SOURCE, captured_at=KICKOFF - timedelta(hours=1),
                            books=2, prices={}))  # fmt: skip
        db.commit()
        api.routes["/fixtures?ids="] = [lineup_fx(900)]
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=20), api, sleep=lambda s: None)
        row = db.get(PrematchOdds, (epl_id, live_feed.LINEUP_SOURCE))
        assert row.prices["lineup"]["away"][0] == 200 and row.books == 0
        assert not any("/odds?fixture=" in c for c in api.calls)  # sem chutes de jogador: nenhuma foto de odds
        live_feed.poll_due(db, settings, KICKOFF - timedelta(minutes=4), api, sleep=lambda s: None)
        assert db.get(PrematchOdds, (epl_id, live_feed.CLOSE_SOURCE)) is None


def test_recover_finals_fetches_only_missing_games_once(world):
    """Coletor caído no meio do jogo: ao religar, busca a ficha final; jogo não encerrado na fonte não é gravado."""
    from intellisports.services import replay

    factory, settings, _, epl_id = world
    api = FakeApi()
    with factory() as db:
        paid(db)
        match = db.get(Match, epl_id)
        match.api_football_id, match.status = 900, "finished"
        db.add(
            LiveSnapshot(
                match_id=epl_id, captured_at=KICKOFF + timedelta(minutes=63), status="2H", minute=63,
                home_goals=0, away_goals=0, stats={}, source="api_football",
            )
        )  # fmt: skip
        db.commit()
        later = KICKOFF + timedelta(hours=14)
        paid(db, at=later)
        # Ainda na janela normal do coletor (menos de 3 horas): não é com esta função.
        assert live_feed.missing_finals(db, KICKOFF + timedelta(hours=2)) == []
        assert replay.awaiting_final(db, match, later)
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "SUSP", 63, goals=(0, 0))]
        assert live_feed.recover_finals(db, settings, later, api, sleep=lambda s: None) == 0
        assert db.query(LiveSnapshot).count() == 1
        api.routes["/fixtures?ids="] = [fx(900, 39, "Arsenal", "Chelsea", "FT", 90, goals=(2, 1))]
        assert live_feed.recover_finals(db, settings, later + timedelta(minutes=5), api, sleep=lambda s: None) == 0
        assert len(api.calls) == 1  # uma tentativa a cada 15 minutos
        assert live_feed.recover_finals(db, settings, later + timedelta(minutes=15), api, sleep=lambda s: None) == 1
        assert (match.home_goals, match.away_goals) == (2, 1)
        assert not replay.awaiting_final(db, match, later)
        assert live_feed.recover_finals(db, settings, later + timedelta(minutes=30), api, sleep=lambda s: None) == 0
        assert len(api.calls) == 2  # já tem a foto final: nenhuma requisição


def test_stalled_collection_does_not_settle_as_nothing_happened(world):
    """Sem a foto final, "não saiu mais gol" não se sabe; com ela, o 1º tempo sai dos eventos."""
    from intellisports.models import AlertEvent, LiveEvent
    from intellisports.services import alerts

    factory, _, _, epl_id = world
    with factory() as db:
        match = db.get(Match, epl_id)
        match.status, match.home_goals, match.away_goals = "finished", 1, 0

        def add(minute, status, goals, hours=0):
            at = KICKOFF + timedelta(minutes=minute, hours=hours)
            db.add(
                LiveSnapshot(
                    match_id=epl_id, captured_at=at, status=status, minute=minute, home_goals=goals, away_goals=0,
                    stats={}, source="api_football",
                )
            )  # fmt: skip
            db.flush()

        def alert(market, line=None):
            return AlertEvent(
                rule_id=0, match_id=epl_id, at=KICKOFF + timedelta(minutes=35), minute=35, home_goals=0, away_goals=0,
                message="", side="away", market=market, line=line, odd=2.0,
            )  # fmt: skip

        add(39, "1H", 0)
        assert alerts.settle(db, alert("next_goal_side")) is None
        assert alerts.settle(db, alert("goals_limit_ht", 0.5)) is None
        add(90, "FT", 1, hours=14)
        assert alerts.settle(db, alert("goals_limit_ht", 0.5)) is None  # falta o gol na lista de eventos
        db.add(
            LiveEvent(
                match_id=epl_id, source="api_football", minute=43, side="home", type="Goal", detail="Normal Goal",
                seen_at=KICKOFF + timedelta(hours=14),
            )
        )  # fmt: skip
        db.flush()
        assert alerts.settle(db, alert("goals_limit_ht", 0.5)) == 1.0
        assert alerts.settle(db, alert("corners_limit_ht", 3.0)) is None  # escanteio não tem minuto: fica sem resultado
        assert alerts.settle(db, alert("next_goal_side")) == -1.0
