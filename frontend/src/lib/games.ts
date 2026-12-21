/** Jogos de hoje e entradas de agora (o centro do Início e da tela Entradas). */

import type { Entry } from "@/lib/entries";

export type Game = {
  match_id: number;
  league: string;
  league_name: string;
  kickoff: string;
  home: string;
  away: string;
  home_api_id: number | null;
  away_api_id: number | null;
  neutral: boolean;
  status: "scheduled" | "live" | "finished";
  period: string | null;
  minute: number | null;
  home_goals: number | null;
  away_goals: number | null;
  entries: Entry[];
  entry_counts: { pending: number; settled: number; void: number };
  in_multiple: boolean;
  league_country: string;
  league_order: number;
  // Só na lista de hoje: chance de cada resultado pelo mercado sem margem e, ao vivo, pelo modelo v2.
  insight?: {
    market: { home: number; draw: number; away: number; book: string; captured_at: string } | null;
    live: { home: number; draw: number; away: number } | null;
    result?: "home" | "draw" | "away";
    result_prob: number | null;
  };
  // Só na Hoje (03/12/2026): escalação, desfalques, o que cada lado disputa e os momentos de decisão do jogo.
  lineup?: string | null;
  absences?: { out: { home: number; away: number }; doubtful: { home: number; away: number } };
  stakes?: Record<"home" | "away", { text: string; kind: string; position: number | null }> | null;
  counts?: { journal: number; study: number; multiple: number };
  timeline?: Moment[];
};

/** Um momento de decisão do sistema, pelas regras fixas (Diário 70 min antes, escalação ~40 min antes, apito). */
export type Moment = {
  key: "journal" | "lineup" | "props" | "kickoff";
  at: string;
  label: string;
  state: "done" | "running" | "next" | "late" | "missed" | "none";
  note: string;
  match_id?: number;
  home?: string;
  away?: string;
};

type DayOrigin = {
  total: number;
  settled: number;
  pending: number;
  wins: number;
  expected_wins: number;
  units: number;
  items: {
    id: string;
    match_id: number;
    home: string;
    away: string;
    market_label: string;
    selection_label: string;
    odd: number | null;
    profit: number | null;
    status: string;
    result_text: string | null;
  }[];
};

export type TodayView = {
  day_start: string;
  day_end: string;
  games: Game[];
  counts: { live: number; scheduled: number; finished: number };
  agenda: {
    next: Moment[];
    later: Moment[];
    counts: { journal: number; study: number; multiple: number };
    waiting: { match_id: number; home: string; away: string; label: string; state: string }[];
  };
  yesterday: { date: string; studies: number; journal: DayOrigin; multiple: DayOrigin };
  generated_at: string;
};

export type NowView = {
  games: Game[];
  counts: { pre_waiting: number; live: number; finished_recent: number; entries: number };
};

/** Famílias de mercado: mesma ordem, mesmo rótulo e mesmo parâmetro de URL (`familia=`) em todas as telas. */
export const FAMILIES: { key: string; label: string }[] = [
  { key: "resultado", label: "Resultado" },
  { key: "gols", label: "Gols" },
  { key: "escanteios", label: "Escanteios" },
  { key: "cartoes", label: "Cartões" },
  { key: "chutes", label: "Chutes" },
];

/** Tipos de entrada, com a explicação de uma frase (a mesma de `domain/markets.py`). */
export const KINDS: { key: string; label: string; about: string }[] = [
  {
    key: "study",
    label: "Estudo",
    about:
      "Regra escrita e trancada antes; o sistema aplica sozinho até juntar a amostra. É a única que pode virar prova.",
  },
  {
    key: "journal",
    label: "Diário",
    about: "Quando o modelo vê diferença contra a casa antes do jogo, anota 1 unidade para aprender. Não é prova.",
  },
  {
    key: "multiple",
    label: "Múltipla",
    about: "Combinação de 2 ou 3 jogos próximos que paga acima da odd justa do modelo, anotada 70 min antes.",
  },
  {
    key: "signal",
    label: "Aposta no papel",
    about: "Aposta fictícia na banca, vinda de um modelo aprovado e liberada pelo Agente de Risco.",
  },
  {
    key: "manual",
    label: "Palpite",
    about: "Palpite seu, com 1% da banca fictícia, para medir o seu próprio CLV.",
  },
  {
    key: "rule",
    label: "Regra ao vivo",
    about: "Alerta ao vivo: quando as condições da regra batem, anota 1 unidade à odd do minuto.",
  },
];

export const KIND_LABEL: Record<string, string> = Object.fromEntries(KINDS.map((k) => [k.key, k.label]));

export function kickoffTime(iso: string) {
  return new Date(iso).toLocaleTimeString("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

/** "Sábado, 28/11" no horário de Brasília. */
export function dayTitle(iso: string) {
  const text = new Date(iso).toLocaleDateString("pt-BR", {
    weekday: "long",
    day: "2-digit",
    month: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Link do jogo: ao vivo abre na aba Ao vivo; os demais no Resumo. */
export function gameHref(game: Pick<Game, "match_id" | "status">) {
  return `/jogo?id=${game.match_id}${game.status === "live" ? "&aba=aovivo" : ""}`;
}

/** Uma frase sobre quem cria mais nos últimos 10 minutos (índice de pressão em teste, 0 a 100), sem números. */
export function pressurePhrase(teams: { home: string; away: string }, now: [number, number] | null | undefined) {
  if (!now) return null;
  const [h, a] = now;
  if (Math.max(h, a) < 15) return "pouca coisa acontecendo";
  const diff = Math.abs(h - a);
  const team = h > a ? teams.home : teams.away;
  if (diff >= 35) return `${team} domina`;
  if (diff >= 15) return `${team} cria mais`;
  return "jogo equilibrado";
}

type Labeled = { market_label: string; selection_label: string; odd: number | null };

/** "Escanteios (Atalanta): menos de 4,5 a 2,07" — mercado e seleção com o nome dos times, em vez de
 * "mandante/visitante". */
export function entryText(e: Labeled, home: string, away: string): string {
  const market = e.market_label
    .replace(/ do mandante$/, ` (${home})`)
    .replace(/ do visitante$/, ` (${away})`)
    .replace(/^Resultado$/, "Vitória");
  const selection = e.selection_label.replace(/^Mandante\b/, home).replace(/^Visitante\b/, away);
  const odd = e.odd ? ` a ${e.odd.toFixed(2).replace(".", ",")}` : "";
  return `${market}: ${selection}${odd}`;
}

/** Os grupos de anotação de um jogo, do mais simples ao mais técnico. */
export const ENTRY_GROUPS: { key: string; title: string; about: string; kinds: string[] }[] = [
  {
    key: "journal",
    title: "Diário (aprendizado)",
    about: "Onde o modelo, já calibrado, vê 5+ pontos acima da casa. Anotação de 1 unidade para aprender; não é prova.",
    kinds: ["journal"],
  },
  {
    key: "multiple",
    title: "Múltipla",
    about: "Combinação de jogos próximos anotada 70 min antes. Estudo, não recomendação.",
    kinds: ["multiple"],
  },
  {
    key: "bank",
    title: "Banca e palpites",
    about: "Apostas no papel (só de modelo aprovado) e palpites seus.",
    kinds: ["signal", "manual"],
  },
  {
    key: "study",
    title: "Estudos (provas em andamento)",
    about:
      "Cada estudo segue a regra registrada antes e anota sozinho, mesmo em mercados que hoje sabemos fracos; " +
      "o resultado só vale no fim. Não são recomendações.",
    kinds: ["study", "rule"],
  },
];
