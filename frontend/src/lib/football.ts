export const LEAGUE_NAMES: Record<string, string> = {
  EPL: "Premier League",
  SERIE_A: "Serie A",
  LA_LIGA: "La Liga",
  BUNDESLIGA: "Bundesliga",
  BRASILEIRAO: "Brasileirão",
  // Ligas com histórico do football-data.co.uk (no ao vivo desde 15/12/2026).
  LIGUE_1: "Ligue 1",
  EREDIVISIE: "Eredivisie",
  PRIMEIRA_LIGA: "Primeira Liga",
  SUPER_LIG: "Süper Lig",
  CHAMPIONSHIP: "Championship",
  LEAGUE_ONE: "League One",
  LEAGUE_TWO: "League Two",
  SERIE_B: "Serie B",
  SEGUNDA: "Segunda División",
  BUNDESLIGA_2: "2. Bundesliga",
  LIGUE_2: "Ligue 2",
  // Competições só do ao vivo (API-Football Pro).
  UCL: "Champions League",
  UEL: "Liga Europa",
  COPA_DO_BRASIL: "Copa do Brasil",
  LIBERTADORES: "Libertadores",
  BRASILEIRAO_B: "Série B",
  // Ampliação de 15/12/2026.
  SCOTLAND_PREM: "Premiership (Escócia)",
  BELGIUM_PRO: "Pro League (Bélgica)",
  GREECE_SL: "Super League (Grécia)",
  AUSTRIA_BL: "Bundesliga (Áustria)",
  SWISS_SL: "Super League (Suíça)",
  DENMARK_SL: "Superliga (Dinamarca)",
  POLAND_EKS: "Ekstraklasa (Polônia)",
  SAUDI_PL: "Pro League (Arábia Saudita)",
  JAPAN_J1: "J1 League (Japão)",
  AUSTRALIA_AL: "A-League (Austrália)",
  LIGA_MX: "Liga MX (México)",
  MLS: "MLS (Estados Unidos)",
  ARGENTINA_LP: "Liga Profesional (Argentina)",
  COLOMBIA_A: "Primera A (Colômbia)",
  PERU_L1: "Liga 1 (Peru)",
  CHILE_PD: "Primera División (Chile)",
  LEAGUE_CUP: "Copa da Liga Inglesa",
  FA_CUP: "Copa da Inglaterra",
  COPPA_ITALIA: "Copa da Itália",
  COPA_DEL_REY: "Copa do Rei",
  DFB_POKAL: "Copa da Alemanha",
  TACA_PORTUGAL: "Taça de Portugal",
  UECL: "Liga Conferência",
  SUDAMERICANA: "Copa Sul-Americana",
};

/** Copas e torneios continentais: sem tabela de pontos corridos. */
export const CUP_CODES = [
  "UCL",
  "UEL",
  "UECL",
  "LIBERTADORES",
  "SUDAMERICANA",
  "COPA_DO_BRASIL",
  "LEAGUE_CUP",
  "FA_CUP",
  "COPPA_ITALIA",
  "COPA_DEL_REY",
  "DFB_POKAL",
  "TACA_PORTUGAL",
];

/** Ligas nacionais além das 7 que aparecem em destaque. */
export const MORE_LEAGUES = [
  "LIGUE_1",
  "PRIMEIRA_LIGA",
  "EREDIVISIE",
  "SUPER_LIG",
  "BELGIUM_PRO",
  "SCOTLAND_PREM",
  "GREECE_SL",
  "AUSTRIA_BL",
  "SWISS_SL",
  "DENMARK_SL",
  "POLAND_EKS",
  "SAUDI_PL",
  "JAPAN_J1",
  "AUSTRALIA_AL",
  "LIGA_MX",
  "MLS",
  "ARGENTINA_LP",
  "COLOMBIA_A",
  "PERU_L1",
  "CHILE_PD",
  "SERIE_B",
  "SEGUNDA",
  "BUNDESLIGA_2",
  "LIGUE_2",
  "LEAGUE_ONE",
  "LEAGUE_TWO",
];

export const LEAGUE_ORDER = ["EPL", "SERIE_A", "LA_LIGA", "BUNDESLIGA", "BRASILEIRAO"];

// Ordem das competições coletadas ao vivo (quadro de jogos, filtros e grupos).
export const LIVE_LEAGUE_ORDER = [
  "UCL",
  "UEL",
  "EPL",
  "LA_LIGA",
  "SERIE_A",
  "BUNDESLIGA",
  "BRASILEIRAO",
  "LIBERTADORES",
  "COPA_DO_BRASIL",
  "CHAMPIONSHIP",
  "BRASILEIRAO_B",
];

export const BOOKMAKER_NAMES: Record<string, string> = {
  pinnacle: "Pinnacle",
  betfair_exchange: "Betfair Exchange",
  bet365: "Bet365",
  market_avg: "Média do mercado",
};

export const MARKET_NAMES: Record<string, string> = {
  "1x2": "1X2",
  ou: "Mais/menos 2,5",
  ah: "Handicap asiático",
};

export const SELECTION_NAMES: Record<string, string> = {
  home: "Mandante",
  draw: "Empate",
  away: "Visitante",
  over: "Mais",
  under: "Menos",
};

/** Seleção por extenso, com a linha: "Mais de 2,5 gols", "Visitante +0,25", "Empate". */
export function selectionLabel(market: string, line: number, selection: string, home?: string, away?: string) {
  const fmt = (n: number) => n.toLocaleString("pt-BR", { signDisplay: "exceptZero", maximumFractionDigits: 2 });
  if (market === "ou") return `${selection === "over" ? "Mais" : "Menos"} de ${line.toLocaleString("pt-BR")} gols`;
  const team = selection === "home" ? (home ?? "Mandante") : selection === "away" ? (away ?? "Visitante") : "Empate";
  if (market === "ah") return `${team} ${fmt(selection === "home" ? line : -line)}`;
  return team;
}
