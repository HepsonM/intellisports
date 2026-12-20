"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Siren } from "lucide-react";
import { useState } from "react";
import Link from "next/link";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import { marketLabel } from "@/lib/live-markets";

export type LiveEntry = {
  id: number;
  at: string;
  rule_id: number;
  rule: string;
  match_id: number;
  league: string;
  home: string;
  away: string;
  minute: number;
  score: string;
  side: "home" | "away" | null;
  market: string | null;
  line: number | null;
  odd: number | null;
  fair?: number | null;
  status: string;
  profit?: number | null;
  decided_text?: string | null;
  focus_side: "home" | "away" | null;
  focus_pressure: number | null;
  focus_appm_10: number | null;
  focus_shots_on_10: number | null;
  focus_xg_10: number | null;
};

const br = (v: number | null, digits = 2) =>
  v === null ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: digits, minimumFractionDigits: digits });

/** Ordem do rank: pressão do time em foco no disparo, depois o APPM próprio dos últimos 10 minutos. */
export function rankAlerts(entries: LiveEntry[]): LiveEntry[] {
  return entries
    .filter((e) => e.status === "pendente" && e.odd !== null)
    .sort(
      (a, b) =>
        (b.focus_pressure ?? -1) - (a.focus_pressure ?? -1) || (b.focus_appm_10 ?? -1) - (a.focus_appm_10 ?? -1),
    );
}

/**
 * Alertas em aberto agora, em ordem de força do time em foco no minuto do disparo. Quando a entrada é decidida
 * (ganhou, perdeu, devolvida), ela sai daqui e fica só no histórico de Regras ao vivo.
 */
export function AlertsNow({ compact = false }: { compact?: boolean }) {
  // Só as entradas do dia (leve), a cada 30 s e ao voltar para o app (19/12/2026).
  const query = useQuery({
    queryKey: ["journal-today"],
    queryFn: () => api<{ entries: LiveEntry[] }>("/api/live/journal?today=true"),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
    placeholderData: keepPreviousData,
  });
  const [open, setOpen] = useState(false);
  const ranked = rankAlerts(query.data?.entries ?? []);
  const decided = (query.data?.entries ?? []).filter((e) => e.status !== "pendente" && e.odd !== null);
  if (!query.data || (compact && ranked.length === 0 && decided.length === 0)) return null;
  if (compact && !open)
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-expanded={false}
        className="bg-card hover:bg-muted/40 flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-sm"
      >
        <Siren className="text-primary size-4 shrink-0" aria-hidden="true" />
        <span className="font-medium">
          {ranked.length} {ranked.length === 1 ? "entrada em aberto" : "entradas em aberto"}
        </span>
        <span className="text-muted-foreground text-xs">· {decided.length} decididas hoje</span>
        <ChevronRight className="text-muted-foreground ml-auto size-4" aria-hidden="true" />
      </button>
    );
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {compact && (
            <button type="button" onClick={() => setOpen(false)} aria-label="Recolher" className="-ml-1">
              <ChevronDown className="size-4" aria-hidden="true" />
            </button>
          )}
          <Siren className="text-primary size-5" aria-hidden="true" /> Alertas agora
          <span className="text-muted-foreground text-sm font-normal">({ranked.length} em aberto)</span>
        </CardTitle>
        <CardDescription>
          Em ordem pela pressão do time em foco no minuto do disparo (depois, o APPM próprio dos últimos 10 min). O rank
          só descreve: ainda não provou que o primeiro acerta mais. Decidida, a entrada sai daqui e fica no{" "}
          <Link href="/diario?aba=entradas" className="underline">
            histórico
          </Link>
          .
        </CardDescription>
      </CardHeader>
      <CardContent>
        {ranked.length === 0 ? (
          <p className="text-muted-foreground text-sm">Nenhum alerta em aberto agora.</p>
        ) : (
          <ol className="flex flex-col gap-2">
            {ranked.map((e, i) => {
              const focus = e.focus_side === "home" ? e.home : e.focus_side === "away" ? e.away : null;
              return (
                <li key={e.id} className="flex flex-wrap items-start gap-3 rounded-xl border p-3 text-sm">
                  <span className="bg-muted flex size-8 shrink-0 items-center justify-center rounded-full font-semibold tabular-nums">
                    {i + 1}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">
                      {e.home} × {e.away}{" "}
                      <span className="text-muted-foreground text-xs font-normal">
                        {LEAGUE_NAMES[e.league] ?? e.league}
                      </span>
                    </p>
                    <p className="text-muted-foreground text-xs">
                      <Link href={`/diario?aba=entradas&regra=${e.rule_id}`} className="underline">
                        {e.rule}
                      </Link>{" "}
                      · disparou aos {e.minute}&apos; com {e.score} · {marketLabel(e, e.home, e.away)} · odd {br(e.odd)}
                      {e.fair ? ` (a casa dava ${Math.round(e.fair * 100)}% sem a margem)` : ""} ·{" "}
                      <Link href={`/ao-vivo?jogo=${e.match_id}`} className="underline">
                        abrir jogo
                      </Link>
                    </p>
                  </div>
                  <dl className="grid grid-cols-4 gap-x-4 gap-y-0.5 text-xs tabular-nums">
                    <dt className="text-muted-foreground col-span-4">
                      {focus ? `${focus} no disparo` : "Time mais forte no disparo"}
                    </dt>
                    <div>
                      <dt className="text-muted-foreground">Pressão</dt>
                      <dd className="font-semibold">{br(e.focus_pressure, 0)}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">APPM 10&apos;</dt>
                      <dd>{br(e.focus_appm_10)}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">No gol 10&apos;</dt>
                      <dd>{e.focus_shots_on_10 ?? "–"}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">xG 10&apos;</dt>
                      <dd>{br(e.focus_xg_10)}</dd>
                    </div>
                  </dl>
                </li>
              );
            })}
          </ol>
        )}
        {decided.length > 0 && (
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-xs font-medium">Decididas hoje ({decided.length})</summary>
            <ul className="mt-2 flex flex-col divide-y">
              {decided.map((e) => (
                <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-2 py-1.5 text-xs">
                  <span className="min-w-0">
                    <b>
                      {e.home} × {e.away}
                    </b>{" "}
                    <span className="text-muted-foreground">
                      {e.rule} · {e.minute}&apos; · {marketLabel(e, e.home, e.away)} · odd {br(e.odd)}
                      {e.fair ? ` · casa ${Math.round(e.fair * 100)}%` : ""}
                    </span>
                  </span>
                  <span className="tabular-nums">
                    {e.status}
                    {e.profit !== null && e.profit !== undefined
                      ? ` (${e.profit > 0 ? "+" : ""}${e.profit.toFixed(2).replace(".", ",")} u)`
                      : ""}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </CardContent>
    </Card>
  );
}
