/** Resultados (redesenho de 30/11/2026): estratégias descritivas (Diário e Múltiplas por família), sem posição nem
 * ordem por saldo. Os estudos pré-registrados ficam fora: o total deles só abre na regra de parada (opção A). */

export type Breakdown = {
  key: string;
  label: string;
  entries: number;
  wins: number;
  expected: number;
  units: number;
};

export type Strategy = {
  key: string;
  label: string;
  kind: string;
  kind_label: string;
  family: string | null;
  family_label: string;
  href: string;
  note: string | null;
  entries: number;
  wins: number;
  losses: number;
  hit_rate: number | null;
  implied: number | null;
  avg_odd: number | null;
  profit_units: number;
  roi: number | null;
  roi_ci: [number, number] | null;
  max_drawdown: number;
  clv: number | null;
  clv_entries: number;
  confidence: "empty" | "small" | "luck" | "positive" | "negative";
  confidence_label: string;
  curve: [string, number][];
  expected_wins: number | null;
  profit_ci_units: [number, number] | null;
  target: number;
  by_market: Breakdown[];
  by_reference: Breakdown[];
  paused: boolean;
  paused_reason: string | null;
  /** Medições descritivas (12/12/2026): acerto para empatar, CLV das odds que se mexeram, fechamento de ~5 min e o
   * resultado sem o melhor dia. */
  break_even: number | null;
  clv_still_share: number | null;
  clv_moved: number | null;
  clv_moved_entries: number;
  clv5: number | null;
  clv5_entries: number;
  best_day: { day: string; units: number } | null;
  without_best_day: number | null;
};

export type Season = { id: number; started_at: string; note: string | null };

export type Ranking = {
  season: Season & { ended_at: string | null; current: boolean };
  all_time: boolean;
  seasons: Season[];
  initial: number;
  stake: number;
  strategies: Strategy[];
};

export function rankingPath(view: string) {
  return view === "tudo"
    ? "/api/strategies?all_time=true"
    : view === "atual"
      ? "/api/strategies"
      : `/api/strategies?season=${view}`;
}

export const units = (x: number, digits = 1) =>
  `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toLocaleString("pt-BR", { maximumFractionDigits: digits })}`;

export const whole = (x: number) => x.toLocaleString("pt-BR", { maximumFractionDigits: 1 });

/** Só o veredito além da margem de erro ganha cor; o resto fica neutro (lucro dentro do ruído não é verde). */
export function verdictClass(s: Pick<Strategy, "confidence">) {
  if (s.confidence === "positive") return "text-up";
  if (s.confidence === "negative") return "text-down";
  return "text-muted-foreground";
}

/** Unidades acumuladas a partir da curva de banca (R$ 1.000 + R$ 10 por unidade). */
export function unitsCurve(s: Strategy, initial = 1000, stake = 10): [string, number][] {
  return s.curve.map(([when, bank]) => [when, (bank - initial) / stake]);
}
