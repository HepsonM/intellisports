"use client";

import { Lock, X } from "lucide-react";
import Link from "next/link";

import type { Entry } from "@/lib/entries";
import { BOOK_NAMES, br, pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

export const LINE_MARKETS = new Set([
  "cards",
  "corners",
  "shots_on",
  "home_corners",
  "away_corners",
  "home_cards",
  "away_cards",
  "home_goals",
  "away_goals",
]);

export function when(iso: string) {
  return new Date(iso).toLocaleString("pt-BR", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

export function odd(x: number | null) {
  return x === null ? "–" : br(x, 2);
}

export function StatusBadge({ entry }: { entry: Entry }) {
  const lost = !entry.result_hidden && entry.profit !== null && entry.profit < 0;
  const won = !entry.result_hidden && entry.profit !== null && entry.profit > 0;
  const text = entry.result_hidden
    ? entry.status === "settled"
      ? "Liquidada · resultado em 300"
      : entry.status_label
    : entry.profit !== null
      ? `${entry.profit > 0 ? "+" : ""}${br(entry.profit, 2)} u`
      : entry.status_label;
  return (
    <span
      className={cn(
        "inline-flex w-fit items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-semibold",
        lost && "border-down/60 text-down",
        won && "border-up/60 text-up",
        !lost && !won && "text-muted-foreground",
      )}
    >
      {entry.result_hidden && entry.status === "settled" && <Lock className="size-3" aria-hidden="true" />}
      {text}
      {entry.descriptive && entry.origin === "study" ? " · descritivo" : ""}
    </span>
  );
}

/** A tela "dona" de cada tipo de entrada: onde se explica e se avalia o conjunto. */
const STUDY_HOME: Record<string, string> = {
  line_value_cards_v1: "/observacao?aba=linhas",
  line_value_shots_on_v1: "/observacao?aba=linhas",
  line_value_team_corners_v1: "/observacao?aba=linhas",
  pressure_vs_live_odds_v1: "/observacao?aba=pressao",
};

export function homeOf(entry: Entry): { href: string; label: string } | null {
  if (entry.origin === "study") {
    const key = entry.study_key ?? "";
    return { href: STUDY_HOME[key] ?? `/entradas?aba=todas&estudo=${key}&periodo=tudo`, label: "Ver o estudo" };
  }
  if (entry.origin === "journal") return { href: "/diario-pre", label: "Ver o Diário" };
  if (entry.origin === "multiple") return { href: "/mercados?aba=multiplas", label: "Ver as múltiplas" };
  if (entry.origin === "signal" || entry.origin === "manual") return { href: "/banca", label: "Ver a banca" };
  if (entry.origin === "rule") return { href: "/diario", label: "Ver os alertas das regras" };
  return null;
}

export function Ficha({ entry, onClose, inGame = false }: { entry: Entry; onClose?: () => void; inGame?: boolean }) {
  const linesHref = `/jogo?id=${entry.match_id}&aba=pre${entry.market && LINE_MARKETS.has(entry.market) ? `&m=${entry.market}` : ""}`;
  // Jogo em andamento ou encerrado (ou entrada decidida ao vivo): o que interessa é o acompanhamento do jogo;
  // a análise pré-jogo fica num botão à parte.
  const started = entry.minute !== null || entry.match_status === "live" || entry.match_status === "finished";
  const liveHref = `/jogo?id=${entry.match_id}&aba=aovivo`;
  const rows: [string, React.ReactNode][] = [
    [
      "Decisão",
      entry.minute !== null
        ? `aos ${entry.minute}' do jogo`
        : entry.decided_at
          ? `congelada em ${when(entry.decided_at)}`
          : "–",
    ],
    [
      "Por quê",
      entry.model_prob !== null && entry.market_prob !== null
        ? `modelo ${pct(entry.model_prob)} × casa sem margem ${pct(entry.market_prob)} (${entry.edge !== null ? `${entry.edge >= 0 ? "+" : "−"}${br(Math.abs(entry.edge) * 100, 1)} pts` : "–"})`
        : entry.market_prob !== null
          ? `casa sem margem dava ${pct(entry.market_prob)}`
          : "–",
    ],
    [
      "Fechamento",
      entry.closing_odd !== null
        ? `${odd(entry.closing_odd)}${entry.clv !== null ? ` · CLV ${entry.clv >= 0 ? "+" : "−"}${br(Math.abs(entry.clv) * 100, 1)}%` : ""}`
        : entry.clv !== null
          ? `CLV ${br(entry.clv * 100, 1)}%`
          : "–",
    ],
    ["Situação", entry.status_label],
    ["Resultado", entry.result_hidden ? "guardado até a regra de parada" : (entry.result_text ?? "–")],
  ];
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-muted-foreground text-[11px] font-medium tracking-wider uppercase">
            Ficha da entrada
          </span>
          <span className="font-heading text-lg font-semibold">
            {entry.home} × {entry.away}
          </span>
          <span className="text-muted-foreground text-xs">
            {entry.league_name} · {when(entry.kickoff)}
            {entry.score ? ` · ${entry.score}` : ""}
          </span>
          <span className="text-muted-foreground text-xs">
            {entry.origin_label}
            {entry.study_title ? `: ${entry.study_title}` : entry.study_name ? `: ${entry.study_name}` : ""}
          </span>
        </div>
        {onClose && (
          <button type="button" onClick={onClose} aria-label="Fechar a ficha" className="hover:bg-muted rounded-md p-2">
            <X className="size-4" aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="bg-muted/50 flex flex-col gap-1 rounded-xl p-3">
        <span className="text-muted-foreground text-xs">{entry.market_label}</span>
        <span className="font-heading text-primary text-lg font-bold">{entry.selection_label}</span>
        <span className="text-sm">
          a <b>{odd(entry.odd)}</b> · {BOOK_NAMES[entry.book] ?? entry.book}
        </span>
      </div>
      <dl className="grid grid-cols-[6.5rem_1fr] gap-x-3 gap-y-2 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {entry.result_hidden && (
        <p className="text-muted-foreground flex items-start gap-2 rounded-lg border p-3 text-xs leading-relaxed">
          <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          Resultado de estudo fica guardado até a regra de parada: ver ganhou ou perdeu um a um é o mesmo que espiar o
          placar parcial.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {!inGame && (
          <Link
            href={started ? liveHref : linesHref}
            className="border-primary bg-primary/10 flex h-10 flex-1 items-center justify-center rounded-lg border px-3 text-sm font-semibold"
          >
            {started ? "Ver o jogo" : "Análise pré-jogo"}
          </Link>
        )}
        {started && !inGame && (
          <Link
            href={linesHref}
            className="hover:bg-muted flex h-10 flex-1 items-center justify-center rounded-lg border px-3 text-sm"
          >
            Análise pré-jogo
          </Link>
        )}
        {homeOf(entry) && (
          <Link
            href={homeOf(entry)!.href}
            className="hover:bg-muted flex h-10 flex-1 items-center justify-center rounded-lg border text-sm"
          >
            {homeOf(entry)!.label}
          </Link>
        )}
      </div>
    </div>
  );
}
