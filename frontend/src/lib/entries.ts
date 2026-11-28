/** Entradas num formato único (estudos, apostas no papel, palpites e regras antigas). */

export type EntryOrigin = "study" | "journal" | "multiple" | "signal" | "manual" | "rule";
export type EntryStatus = "pending" | "settled" | "void";

export type Entry = {
  id: string;
  origin: EntryOrigin;
  origin_label: string;
  study_key: string | null;
  study_name: string | null;
  study_title?: string;
  descriptive: boolean;
  match_id: number;
  home: string;
  away: string;
  home_api_id: number | null;
  away_api_id: number | null;
  league: string;
  league_name: string;
  kickoff: string;
  match_status: string;
  score: string | null;
  market: string | null;
  market_label: string;
  selection_label: string;
  odd: number | null;
  book: string;
  decided_at: string | null;
  minute: number | null;
  model_prob: number | null;
  market_prob: number | null;
  edge: number | null;
  closing_odd: number | null;
  clv: number | null;
  status: EntryStatus;
  status_label: string;
  result_hidden: boolean;
  profit: number | null;
  result_text: string | null;
  kind?: EntryOrigin;
  moment?: "pre" | "live";
  moment_label?: string;
  family?: string | null;
  family_label?: string;
  stake?: number;
};

export type OriginSummary = {
  label: string;
  entries: number;
  settled: number;
  hidden: number;
  profit: number | null;
  hit_rate: number | null;
  clv: number | null;
};

export type EntriesResponse = { summary: Record<EntryOrigin, OriginSummary>; entries: Entry[] };

export const ORIGIN_OPTIONS: { key: EntryOrigin | ""; label: string }[] = [
  { key: "", label: "Todas" },
  { key: "study", label: "Estudos" },
  { key: "journal", label: "Diário pré-live" },
  { key: "signal", label: "Apostas no papel" },
  { key: "manual", label: "Palpites" },
  { key: "rule", label: "Regras antigas" },
];

export const STATUS_OPTIONS: { key: EntryStatus | ""; label: string }[] = [
  { key: "", label: "Todas" },
  { key: "pending", label: "Aguardando" },
  { key: "settled", label: "Liquidadas" },
  { key: "void", label: "Anuladas" },
];

/** Hoje em Brasília, no formato AAAA-MM-DD (o filtro de datas usa o dia do jogo em Brasília). */
export function todayBrasilia(offsetDays = 0): string {
  const d = new Date(Date.now() + offsetDays * 86_400_000);
  return d.toLocaleDateString("en-CA", { timeZone: "America/Sao_Paulo" });
}

export const DATE_PRESETS: { key: string; label: string; range: () => [string, string] | null }[] = [
  { key: "hoje", label: "Hoje", range: () => [todayBrasilia(), todayBrasilia()] },
  { key: "ontem", label: "Ontem", range: () => [todayBrasilia(-1), todayBrasilia(-1)] },
  { key: "7d", label: "7 dias", range: () => [todayBrasilia(-6), todayBrasilia()] },
  { key: "30d", label: "30 dias", range: () => [todayBrasilia(-29), todayBrasilia()] },
  { key: "tudo", label: "Tudo", range: () => null },
];
