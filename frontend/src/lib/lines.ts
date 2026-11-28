/** Tela Linhas: projeção do modelo de cartões, histórico dos times, árbitro e preço da casa (estudo). */

export type MarketKey =
  | "cards"
  | "corners"
  | "shots_on"
  | "home_corners"
  | "away_corners"
  | "home_cards"
  | "away_cards"
  | "home_goals"
  | "away_goals";

export const MARKETS: { key: MarketKey; label: string; unit: string }[] = [
  { key: "cards", label: "Cartões no jogo", unit: "cartões" },
  { key: "corners", label: "Escanteios no jogo", unit: "escanteios" },
  { key: "shots_on", label: "Chutes no gol no jogo", unit: "chutes no gol" },
  { key: "home_corners", label: "Escanteios do mandante", unit: "escanteios do mandante" },
  { key: "away_corners", label: "Escanteios do visitante", unit: "escanteios do visitante" },
  { key: "home_cards", label: "Cartões do mandante", unit: "cartões do mandante" },
  { key: "away_cards", label: "Cartões do visitante", unit: "cartões do visitante" },
  { key: "home_goals", label: "Gols do mandante", unit: "gols do mandante" },
  { key: "away_goals", label: "Gols do visitante", unit: "gols do visitante" },
];

export type MarketGroup = "goals" | "corners" | "cards" | "shots";
export type MarketStatus = "journal" | "study" | "calibrating";

/** Família e situação de cada mercado do quadro de valor (a mesma divisão do diário pré-live no backend). */
export const MARKET_INFO: Record<string, { group: MarketGroup; status: MarketStatus }> = {
  goals_1x2: { group: "goals", status: "journal" },
  goals_dc: { group: "goals", status: "journal" },
  goals_ah: { group: "goals", status: "journal" },
  goals_ou: { group: "goals", status: "calibrating" },
  btts: { group: "goals", status: "journal" },
  home_goals: { group: "goals", status: "journal" },
  away_goals: { group: "goals", status: "journal" },
  corners: { group: "corners", status: "study" },
  home_corners: { group: "corners", status: "study" },
  away_corners: { group: "corners", status: "study" },
  corners_ah: { group: "corners", status: "journal" },
  corners_1x2: { group: "corners", status: "journal" },
  cards: { group: "cards", status: "study" },
  home_cards: { group: "cards", status: "calibrating" },
  away_cards: { group: "cards", status: "calibrating" },
  cards_ah: { group: "cards", status: "calibrating" },
  shots_on: { group: "shots", status: "study" },
};

export const GROUPS: { key: MarketGroup; label: string }[] = [
  { key: "goals", label: "Gols" },
  { key: "corners", label: "Escanteios" },
  { key: "cards", label: "Cartões" },
  { key: "shots", label: "Chutes no gol" },
];

export const STATUS_LABEL: Record<MarketStatus, string> = {
  journal: "no diário",
  study: "em estudo",
  calibrating: "em calibração",
};

export type LadderRow = {
  line: number;
  model: number;
  fair_odd: number | null;
  fair_odd_under: number | null;
  value_under: boolean;
  over: number | null;
  under: number | null;
  fair: number | null;
  margin: number | null;
  edge: number | null;
  value: boolean;
};

/** Uma entrada (linha e lado) com preço: a "linha de valor" é a de maior diferença, no mais ou no menos. */
export type Pick = {
  line: number;
  side: "over" | "under";
  odd: number | null;
  model: number;
  fair_odd: number | null;
  market_prob: number;
  edge: number;
  value: boolean;
};

export type LinesSummary = {
  match_id: number;
  kickoff: string;
  league: string;
  league_name: string;
  home: string;
  away: string;
  home_api_id: number | null;
  away_api_id: number | null;
  projection: number;
  league_mean: number;
  referee: string | null;
  book: string | null;
  price_at: string | null;
  main_line: LadderRow | null;
  value_line: Pick | null;
  value_lines: number;
};

export type SeriesGame = {
  date: string;
  opponent: string;
  home: boolean;
  season: string;
  league: string;
  total: number;
  score: string;
};

export type H2hGame = { date: string; home: boolean; score: string; total: number };

export type TeamAverages = {
  games: number;
  for: number | null;
  against: number | null;
  total: number | null;
  aux: number | null;
  aux_drawn: number | null;
};

export type RefereeStats = {
  name: string;
  games: number;
  avg: number | null;
  league_mean: number;
  season_games: number;
  last: { date: string; home: string; away: string; total: number }[];
};

export type Factor = { key: string; label: string; effect: number; neutral: boolean };

export type LinesTeam = { id: number; name: string; api_id: number | null };

export type LinesDetail = {
  market: MarketKey;
  market_name: string;
  unit: string;
  aux_label: [string, string];
  uses_referee: boolean;
  side: "home" | "away" | null;
  series_roles: { home: "for" | "against" | null; away: "for" | "against" | null };
  match_id: number;
  kickoff: string;
  league: string;
  league_name: string;
  season: string;
  status: string;
  home: LinesTeam;
  away: LinesTeam;
  referee: string | null;
  projection: { lam: number; alpha: number; league_mean: number; computed_at: string };
  factors: Factor[];
  series: { home: SeriesGame[]; away: SeriesGame[]; h2h: H2hGame[] };
  book: string | null;
  price_at: string | null;
  books: string[];
  ladder: LadderRow[];
  value_line: Pick | null;
  referee_stats: RefereeStats | null;
  team_stats: {
    home: { last20: TeamAverages; season: TeamAverages };
    away: { last20: TeamAverages; season: TeamAverages };
  };
};

export const BOOK_NAMES: Record<string, string> = {
  pinnacle: "Pinnacle",
  bet365: "Bet365",
  betano: "Betano",
  "1xbet": "1xBet",
};

export const br = (x: number, digits = 1) =>
  x.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
export const pct = (x: number) => `${Math.round(x * 100)}%`;
export const pts = (x: number) => `${x >= 0 ? "+" : "−"}${br(Math.abs(x) * 100, 1)} pts`;

export type ValuePick = {
  match_id: number;
  kickoff: string;
  league_name: string;
  home: string;
  away: string;
  home_api_id: number | null;
  away_api_id: number | null;
  market: string;
  market_name: string;
  unit: string;
  projection: number | null;
  book: string;
  price_at: string | null;
  line: number | null;
  side: string;
  selection_label: string;
  odd: number | null;
  model: number;
  fair_odd: number | null;
  market_prob: number;
  edge: number;
  value: boolean;
};

/** "hoje 15:10" ou "26/11 21:40", no horário de Brasília. */
export function priceTime(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const day = (x: Date) => x.toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" });
  const hour = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });
  return day(d) === day(new Date()) ? `hoje ${hour}` : `${day(d).slice(0, 5)} ${hour}`;
}
