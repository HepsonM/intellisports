export const LEAGUE_NAMES: Record<string, string> = {
  EPL: "Premier League",
  SERIE_A: "Serie A",
  LA_LIGA: "La Liga",
  BUNDESLIGA: "Bundesliga",
  BRASILEIRAO: "Brasileirão",
  // Ligas só de pesquisa (replicações no Avaliador; não aparecem no calendário nem na tela Dados).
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
};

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
