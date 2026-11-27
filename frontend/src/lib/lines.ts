/** Tela Linhas: projeção do modelo de cartões, histórico dos times, árbitro e preço da casa (estudo). */

export type LadderRow = {
  line: number;
  model: number;
  over: number | null;
  under: number | null;
  fair: number | null;
  margin: number | null;
  edge: number | null;
  value: boolean;
};

export type LinesSummary = {
  match_id: number;
  kickoff: string;
  league: string;
  league_name: string;
  home: string;
  away: string;
  projection: number;
  league_mean: number;
  referee: string | null;
  book: string | null;
  main_line: LadderRow | null;
  value_line: LadderRow | null;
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
  cards: number | null;
  opponent_cards: number | null;
  total: number | null;
  fouls: number | null;
  fouls_drawn: number | null;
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
  books: string[];
  ladder: LadderRow[];
  value_line: LadderRow | null;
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
