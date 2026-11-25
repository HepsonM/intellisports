"""As 5 ligas do projeto e os códigos delas em cada fonte de dados."""

from dataclasses import dataclass


@dataclass(frozen=True)
class League:
    id: str
    name: str
    country: str
    football_data_co_uk: str  # código do arquivo (E0, I1...) ou "BRA" no arquivo único do Brasil
    football_data_org: str  # vazio nas ligas só de pesquisa
    the_odds_api: str
    # "europe": temporada agosto–maio ("2025/26"); "year": temporada no ano civil ("2025").
    calendar: str


LEAGUES: dict[str, League] = {
    league.id: league
    for league in (
        League("EPL", "Premier League", "England", "E0", "PL", "soccer_epl", "europe"),
        League("SERIE_A", "Serie A", "Italy", "I1", "SA", "soccer_italy_serie_a", "europe"),
        League("LA_LIGA", "La Liga", "Spain", "SP1", "PD", "soccer_spain_la_liga", "europe"),
        League("BUNDESLIGA", "Bundesliga", "Germany", "D1", "BL1", "soccer_germany_bundesliga", "europe"),
        League("BRASILEIRAO", "Brasileirão", "Brazil", "BRA", "BSA", "soccer_brazil_campeonato", "year"),
    )
}

# Ligas só de pesquisa: importadas do football-data.co.uk para replicar hipóteses em dados que não foram olhados.
# Não entram no calendário, na OddsPapi nem no painel. Só ligas de turno e returno simples (a conta do contexto da
# tabela pressupõe isso): ficam de fora Escócia, Bélgica e Grécia, que se dividem em grupos ou playoffs no meio.
RESEARCH_LEAGUES: dict[str, League] = {
    league.id: league
    for league in (
        League("LIGUE_1", "Ligue 1", "France", "F1", "", "", "europe"),
        League("EREDIVISIE", "Eredivisie", "Netherlands", "N1", "", "", "europe"),
        League("PRIMEIRA_LIGA", "Primeira Liga", "Portugal", "P1", "", "", "europe"),
        League("SUPER_LIG", "Süper Lig", "Turkey", "T1", "", "", "europe"),
        League("CHAMPIONSHIP", "Championship", "England", "E1", "", "", "europe"),
        League("LEAGUE_ONE", "League One", "England", "E2", "", "", "europe"),
        League("LEAGUE_TWO", "League Two", "England", "E3", "", "", "europe"),
        League("SERIE_B", "Serie B", "Italy", "I2", "", "", "europe"),
        League("SEGUNDA", "Segunda División", "Spain", "SP2", "", "", "europe"),
        League("BUNDESLIGA_2", "2. Bundesliga", "Germany", "D2", "", "", "europe"),
        League("LIGUE_2", "Ligue 2", "France", "F2", "", "", "europe"),
    )
}
ALL_LEAGUES: dict[str, League] = {**LEAGUES, **RESEARCH_LEAGUES}

# Competições só do ao vivo (API-Football Pro, desde 24/11/2026): sem histórico de odds nem modelos pré-jogo. Os jogos
# são criados pela agenda da API-Football. O Championship usa o mesmo código da liga de pesquisa, para que um jogo
# criado aqui seja o mesmo que o importador de CSVs encontra depois (mesmos times, mesma temporada).
LIVE_ONLY_LEAGUES: dict[str, League] = {
    league.id: league
    for league in (
        League("UCL", "Champions League", "World", "", "", "", "europe"),
        League("UEL", "Liga Europa", "World", "", "", "", "europe"),
        League("CHAMPIONSHIP", "Championship", "England", "E1", "", "", "europe"),
        League("COPA_DO_BRASIL", "Copa do Brasil", "Brazil", "", "", "", "year"),
        League("LIBERTADORES", "Libertadores", "World", "", "", "", "year"),
        League("BRASILEIRAO_B", "Série B", "Brazil", "", "", "", "year"),
    )
}

# ~10 temporadas, como pedido no plano. A Europa começa em 2016/17; o arquivo do Brasil começa em 2012.
FIRST_EUROPE_SEASON = 2016
CURRENT_EUROPE_SEASON = 2026  # 2026/27
FIRST_BRAZIL_SEASON = 2012
CURRENT_BRAZIL_SEASON = 2026


def europe_season_label(start_year: int) -> str:
    return f"{start_year}/{(start_year + 1) % 100:02d}"


def europe_season_code(start_year: int) -> str:
    """Código usado nas URLs do football-data.co.uk: 2025/26 -> "2526"."""
    return f"{start_year % 100:02d}{(start_year + 1) % 100:02d}"


def seasons_for(league: League) -> list[str]:
    if league.calendar == "year":
        return [str(year) for year in range(FIRST_BRAZIL_SEASON, CURRENT_BRAZIL_SEASON + 1)]
    return [europe_season_label(year) for year in range(FIRST_EUROPE_SEASON, CURRENT_EUROPE_SEASON + 1)]


def is_current_season(league: League, season: str) -> bool:
    if league.calendar == "year":
        return season == str(CURRENT_BRAZIL_SEASON)
    return season == europe_season_label(CURRENT_EUROPE_SEASON)
