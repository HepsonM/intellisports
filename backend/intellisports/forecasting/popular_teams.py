"""Estratégia 7: contra os times populares (o viés da torcida).

Hipótese clássica (Levitt, 2004): a casa sabe que a torcida dos clubes grandes aposta neles por paixão e "encurta" a
odd desses times, deixando o adversário mais barato do que deveria. Se for verdade, apostar no adversário do time
popular dá CLV positivo contra o fechamento da Pinnacle.

A lista foi fixada em 21/12/2026, antes de qualquer cruzamento entre popularidade e resultados, pelos clubes de maior
torcida de cada liga (não pelo desempenho). Jogo entre dois populares, ou sem nenhum, não gera entrada.
"""

from intellisports.evaluation.dataset import MatchInfo, MatchResult
from intellisports.evaluation.forecast import Forecast

POPULAR: dict[str, frozenset[str]] = {
    "EPL": frozenset({"Man United", "Liverpool", "Arsenal", "Chelsea", "Man City", "Tottenham"}),
    "LA_LIGA": frozenset({"Real Madrid", "Barcelona", "Ath Madrid"}),
    "SERIE_A": frozenset({"Juventus", "Milan", "Inter", "Napoli", "Roma"}),
    "BUNDESLIGA": frozenset({"Bayern Munich", "Dortmund", "Schalke 04"}),
    "LIGUE_1": frozenset({"Paris SG", "Marseille"}),
    "EREDIVISIE": frozenset({"Ajax", "Feyenoord", "PSV Eindhoven"}),
    "PRIMEIRA_LIGA": frozenset({"Benfica", "Porto", "Sp Lisbon"}),
    "SUPER_LIG": frozenset({"Galatasaray", "Fenerbahce", "Besiktas"}),
}


def popular_side(match: MatchInfo) -> str | None:
    """'home' ou 'away' quando só um dos dois times é popular; senão None."""
    names = POPULAR.get(match.league, frozenset())
    home, away = match.home in names, match.away in names
    if home == away:
        return None
    return "home" if home else "away"


class PopularTeamsModel:
    def predict(self, match: MatchInfo) -> Forecast | None:
        side = popular_side(match)
        if side is None:
            return None
        return Forecast(picks={"1x2": "away" if side == "home" else "home"})

    def update(self, result: MatchResult) -> None:  # a lista é fixa: nada aprende com os resultados
        return None
