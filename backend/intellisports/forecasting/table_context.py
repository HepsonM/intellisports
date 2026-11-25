"""Contexto da tabela: o que cada time ainda disputa, calculado só com os jogos já disputados.

Hipótese (pré-registrada em `trials/estrategia_1_contexto_tabela.json`): na reta final, quando um time já não disputa
mais nada e o adversário ainda disputa, o mercado subestima o time motivado.

Como se decide "sem objetivo", de forma matemática e sem parâmetro ajustável:
- melhor colocação ainda possível = 1 + quantos times já têm mais pontos do que este time consegue fazer vencendo
  todos os jogos restantes (esses ficam acima com certeza);
- pior colocação possível = n − quantos times não alcançam mais os pontos atuais deste time (ficam abaixo com
  certeza);
- fronteiras da tabela: título (entre 1º e 2º), Champions (entre 4º e 5º), vaga europeia (entre 6º e 7º) e
  rebaixamento (entre o (n−3)º e o (n−2)º; na Bundesliga, o 16º vai ao playoff e conta como zona);
- o time está **sem objetivo** se a melhor e a pior colocação possíveis ficam do mesmo lado de todas as fronteiras:
  nada do que acontecer muda o destino dele.

Desempates por saldo de gols são ignorados de propósito (exige-se ficar à frente ou atrás em pontos, com folga):
isso deixa a regra conservadora, isto é, só declara "sem objetivo" quando é certo. Punições com perda de pontos
(ex.: Juventus 2022/23) não estão nos dados e não entram.

A previsão não traz probabilidade: só indica a vitória do time motivado (regra de aposta `pick`).
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast


@dataclass
class _Standing:
    points: int = 0
    played: int = 0


@dataclass
class _Table:
    teams: dict[int, _Standing] = field(default_factory=lambda: defaultdict(_Standing))


def boundaries(n_teams: int, league: str = "") -> list[int]:
    """Posições logo antes de cada fronteira.

    Europa: 1 (título), 4 (Champions), 6 (vaga europeia), n−3 (rebaixamento; na Bundesliga o 16º vai ao playoff).
    Brasileirão: 1 (título), 4 (G4, Libertadores direto), 6 (G6), 12 (Sul-Americana) e 16 (Z4: caem quatro).
    O número de vagas variou um pouco ao longo dos anos (Copa do Brasil, regulamentos); estas fronteiras são a
    aproximação pré-registrada.
    """
    if league == "BRASILEIRAO":
        return [1, 4, 6, 12, n_teams - 4]
    if league in RESEARCH_BOUNDARIES:
        return RESEARCH_BOUNDARIES[league](n_teams)
    return [1, 4, 6, n_teams - 3]


# Ligas só de pesquisa (pré-registrado em 23/11/2026, regra mais recente de cada liga; aproximação: vagas mudaram em
# alguns anos). Primeiras divisões: título, vagas europeias e rebaixamento. Segundas e terceiras: acesso direto,
# playoff de acesso e rebaixamento (o título da divisão de baixo vale pouco e fica de fora).
RESEARCH_BOUNDARIES: dict[str, Callable[[int], list[int]]] = {
    "LIGUE_1": lambda n: [1, 4, 6, n - 3],
    "EREDIVISIE": lambda n: [1, 2, 4, 8, n - 3],  # 5º a 8º disputam o playoff europeu; 16º playoff, 17º e 18º caem
    "PRIMEIRA_LIGA": lambda n: [1, 2, 3, 5, n - 3],  # 16º playoff, 17º e 18º caem
    "SUPER_LIG": lambda n: [1, 2, 4, 6, n - 3],
    "CHAMPIONSHIP": lambda n: [2, 6, n - 3],  # 1º e 2º sobem, 3º a 6º playoff, 3 caem
    "LEAGUE_ONE": lambda n: [2, 6, n - 4],  # 4 caem
    "LEAGUE_TWO": lambda n: [3, 7, n - 2],  # 3 sobem, 4º a 7º playoff, 2 caem
    "SERIE_B": lambda n: [2, 8, n - 5],  # 3º a 8º playoff; 16º e 17º playout, 18º a 20º caem
    "SEGUNDA": lambda n: [2, 6, n - 4],  # 4 caem
    "BUNDESLIGA_2": lambda n: [2, 3, n - 3],  # 3º playoff de acesso; 16º playout, 17º e 18º caem
    "LIGUE_2": lambda n: [2, 5, n - 3],
}


def possible_positions(table: dict[int, tuple[int, int]], team: int, games_per_team: int) -> tuple[int, int]:
    """(melhor, pior) colocação ainda possível. `table`: time -> (pontos, jogos disputados)."""
    points, played = table[team]
    best_points = points + 3 * (games_per_team - played)
    surely_above = sum(1 for t, (p, _) in table.items() if t != team and p > best_points)
    surely_below = sum(1 for t, (p, pl) in table.items() if t != team and p + 3 * (games_per_team - pl) < points)
    return 1 + surely_above, len(table) - surely_below


def has_nothing_to_play_for(
    table: dict[int, tuple[int, int]], team: int, games_per_team: int, league: str = ""
) -> bool:
    best, worst = possible_positions(table, team, games_per_team)
    # Uma fronteira b separa as posições 1..b das posições b+1..n. Sem objetivo = nenhuma fronteira entre melhor e pior.
    return all(not (best <= b < worst) for b in boundaries(len(table), league))


class TableContextModel:
    def __init__(self, side: str = "both") -> None:
        """`side`: "both" (padrão) indica o motivado em casa ou fora; "away" só quando o motivado joga fora."""
        if side not in ("both", "away", "home"):
            raise ValueError("side precisa ser both, away ou home.")
        self.side = side
        self.tables: dict[tuple[str, str], _Table] = defaultdict(_Table)

    def _snapshot(self, info: MatchInfo) -> dict[int, tuple[int, int]] | None:
        n_teams = info.rounds_total // 2 + 1
        table = self.tables[(info.league, info.season)].teams
        if len(table) < n_teams:
            return None  # ainda há times sem jogo registrado: a tabela não está completa
        return {t: (s.points, s.played) for t, s in table.items()}

    def predict(self, match: MatchInfo) -> Forecast | None:
        snapshot = self._snapshot(match)
        if snapshot is None or match.home_team_id not in snapshot or match.away_team_id not in snapshot:
            return None
        games = match.rounds_total
        home_done = has_nothing_to_play_for(snapshot, match.home_team_id, games, match.league)
        away_done = has_nothing_to_play_for(snapshot, match.away_team_id, games, match.league)
        if home_done == away_done:
            return None  # os dois disputam algo, ou nenhum: a hipótese não se aplica
        pick = "away" if home_done else "home"
        if self.side != "both" and pick != self.side:
            return None
        return Forecast(picks={"1x2": pick})

    def update(self, result: MatchResult) -> None:
        info = result.info
        table = self.tables[(info.league, info.season)].teams
        home, away = table[info.home_team_id], table[info.away_team_id]
        home.played += 1
        away.played += 1
        if result.home_goals > result.away_goals:
            home.points += 3
        elif result.home_goals < result.away_goals:
            away.points += 3
        else:
            home.points += 1
            away.points += 1
