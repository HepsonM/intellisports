/** Tela da casa lenta: próximos jogos em que uma casa comum paga acima do preço justo da Pinnacle. */

export type SlowBookOption = {
  market: string;
  market_name: string;
  selection: string;
  book: string;
  odd: number;
  sharp_odd: number | null;
  fair_odd: number | null;
  sharp_prob: number;
  edge: number;
  above: boolean;
  in_study: boolean;
};

export type SlowBookGame = {
  match_id: number;
  league: string;
  kickoff: string;
  home: string;
  away: string;
  photo_at: string;
  study_league: boolean;
  study_decided: boolean;
  options: SlowBookOption[];
};

export type SlowBookBoard = {
  generated_at: string;
  min_edge: number;
  odds_range: [number, number];
  books: string[];
  games: SlowBookGame[];
  study: { registered: boolean; collected: number; target: number; games: number; ready: boolean };
};

export const SLOW_BOOK_NAMES: Record<string, string> = {
  bet365: "Bet365",
  "william hill": "William Hill",
  betvictor: "BetVictor",
  pinnacle: "Pinnacle",
};

/** Diferença sobre o justo da Pinnacle, com sinal: "+4,8%". */
export function edgeText(edge: number) {
  const pct = (edge * 100).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return `${edge > 0 ? "+" : ""}${pct}%`;
}
