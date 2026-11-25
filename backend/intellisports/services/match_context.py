"""Contexto estatístico de um jogo a partir do nosso histórico: confronto direto, forma recente, cartões e escanteios.

Tudo calculado pelo código com os jogos já disputados antes do apito (sem dado futuro) e sem o Claude: é descrição
do passado, não previsão. O mercado já conhece esses números; eles não viram sinal nem entram no Agente de Risco.
Cartões e escanteios só existem nas ligas europeias (o arquivo do Brasileirão no football-data.co.uk não os traz).
"""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from intellisports.models import Match, Team, as_utc

H2H_LIMIT = 10
FORM_GAMES = 6
STATS_GAMES = 10


@dataclass(frozen=True)
class PastGame:
    kickoff_utc: datetime
    league: str
    season: str
    home: str
    away: str
    home_goals: int
    away_goals: int


@dataclass(frozen=True)
class HeadToHead:
    games: list[PastGame]
    home_wins: int  # vitórias do mandante deste jogo (em qualquer campo)
    draws: int
    away_wins: int
    average_goals: float | None
    over_2_5: float | None
    both_scored: float | None


@dataclass(frozen=True)
class TeamForm:
    team: str
    results: str  # ex.: "VVEDV" (mais recente primeiro)
    games: int
    goals_for: float | None
    goals_against: float | None
    yellow: float | None  # média de amarelos do time por jogo
    red: float | None
    opponent_yellow: float | None
    corners: float | None
    card_games: int  # jogos com cartões no histórico (o tamanho da amostra)


@dataclass(frozen=True)
class MatchContext:
    match_id: int
    home: TeamForm
    away: TeamForm
    head_to_head: HeadToHead
    notes: list[str] = field(default_factory=list)


def _finished_before(team_ids: list[int], before: datetime) -> Select[Match]:
    return (
        select(Match)
        .where(
            Match.status == "finished",
            Match.home_goals.is_not(None),
            Match.away_goals.is_not(None),
            Match.kickoff_utc < before,
            or_(Match.home_team_id.in_(team_ids), Match.away_team_id.in_(team_ids)),
        )
        .order_by(Match.kickoff_utc.desc())
    )


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _form(db: Session, team: Team, before: datetime) -> TeamForm:
    games = list(db.scalars(_finished_before([team.id], before).limit(max(FORM_GAMES, STATS_GAMES))))
    recent = games[:FORM_GAMES]
    letters, scored, conceded = [], [], []
    for m in recent:
        is_home = m.home_team_id == team.id
        # Gols nulos já foram filtrados na consulta.
        home_goals, away_goals = int(m.home_goals or 0), int(m.away_goals or 0)
        mine, theirs = (home_goals, away_goals) if is_home else (away_goals, home_goals)
        letters.append("V" if mine > theirs else "D" if mine < theirs else "E")
        scored.append(float(mine))
        conceded.append(float(theirs))
    yellow, red, opp_yellow, corners = [], [], [], []
    for m in games[:STATS_GAMES]:
        is_home = m.home_team_id == team.id
        my_y, their_y = (m.home_yellow, m.away_yellow) if is_home else (m.away_yellow, m.home_yellow)
        my_r = m.home_red if is_home else m.away_red
        my_c = m.home_corners if is_home else m.away_corners
        if my_y is not None and their_y is not None:
            yellow.append(float(my_y))
            opp_yellow.append(float(their_y))
            red.append(float(my_r or 0))
        if my_c is not None:
            corners.append(float(my_c))
    return TeamForm(
        team=team.name,
        results="".join(letters),
        games=len(recent),
        goals_for=_mean(scored),
        goals_against=_mean(conceded),
        yellow=_mean(yellow),
        red=_mean(red),
        opponent_yellow=_mean(opp_yellow),
        corners=_mean(corners),
        card_games=len(yellow),
    )


def build(db: Session, match_id: int) -> MatchContext | None:
    match = db.get(Match, match_id)
    if match is None:
        return None
    home, away = db.get(Team, match.home_team_id), db.get(Team, match.away_team_id)
    if home is None or away is None:
        return None
    before = as_utc(match.kickoff_utc)
    names = {home.id: home.name, away.id: away.name}
    meetings = [
        m
        for m in db.scalars(_finished_before([home.id], before))
        if {m.home_team_id, m.away_team_id} == {home.id, away.id}
    ][:H2H_LIMIT]
    games, home_wins, draws, away_wins, totals, both = [], 0, 0, 0, [], []
    for m in meetings:
        hg, ag = int(m.home_goals or 0), int(m.away_goals or 0)
        games.append(
            PastGame(as_utc(m.kickoff_utc), m.league, m.season, names[m.home_team_id], names[m.away_team_id], hg, ag)
        )
        winner = m.home_team_id if hg > ag else m.away_team_id if ag > hg else None
        if winner is None:
            draws += 1
        elif winner == home.id:
            home_wins += 1
        else:
            away_wins += 1
        totals.append(hg + ag)
        both.append(1.0 if hg > 0 and ag > 0 else 0.0)
    h2h = HeadToHead(
        games=games,
        home_wins=home_wins,
        draws=draws,
        away_wins=away_wins,
        average_goals=_mean([float(t) for t in totals]),
        over_2_5=_mean([1.0 if t > 2.5 else 0.0 for t in totals]),
        both_scored=_mean(both),
    )
    notes = ["Descrição do passado, não previsão: o mercado já conhece estes números."]
    if len(games) < 5:
        notes.append(f"Só {len(games)} confronto(s) no histórico: amostra pequena demais para concluir algo.")
    context = MatchContext(match.id, _form(db, home, before), _form(db, away, before), h2h, notes)
    if context.home.card_games == 0 and context.away.card_games == 0:
        notes.append("Sem dados de cartões e escanteios para esta liga no histórico.")
    return context
