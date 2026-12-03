"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ClubLink } from "@/components/explore/parts";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

import { dayShort, when } from "./common";

type Game = {
  match_id: number;
  kickoff: string;
  status: string;
  home: string;
  away: string;
  home_id: number;
  away_id: number;
  home_api_id: number | null;
  away_api_id: number | null;
  home_goals: number | null;
  away_goals: number | null;
  referee: string | null;
};
type Round = { key: string; games: number; done: number; until?: string };
type Rounds = { by: "matchday" | "day"; rounds: Round[]; key: string | null; matches: Game[] };

function roundLabel(by: Rounds["by"], r: Round) {
  if (by === "matchday") return `Rodada ${r.key}`;
  return r.until && r.until !== r.key ? `${dayShort(r.key)} a ${dayShort(r.until)}` : dayShort(r.key);
}

/** Rodadas: resultados e próximos jogos da mesma rodada (ou dos mesmos dias, sem rodada na fonte), com link ao jogo. */
export function RoundsView({ code }: { code: string }) {
  const [key, setKey] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["leagues", "rounds", code, key],
    queryFn: () => api<Rounds>(`/api/explore/leagues/${code}/rounds${key ? `?key=${encodeURIComponent(key)}` : ""}`),
    placeholderData: (prev) => prev,
    refetchInterval: (q) => (q.state.data?.matches.some((m) => m.status === "live") ? 60_000 : false),
  });
  if (query.isPending) return <LoadingState rows={8} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  if (!d.rounds.length) return <EmptyState title="Nenhum jogo desta competição no nosso calendário" />;
  const index = d.rounds.findIndex((r) => r.key === d.key);
  const current = d.rounds[index];
  const go = (i: number) => setKey(d.rounds[Math.max(0, Math.min(d.rounds.length - 1, i))].key);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => go(index - 1)}
          disabled={index <= 0}
          className="hover:bg-muted rounded-lg border p-1.5 disabled:opacity-40"
          aria-label="Rodada anterior"
        >
          <ChevronLeft className="size-4" />
        </button>
        <select
          value={d.key ?? ""}
          onChange={(e) => setKey(e.target.value)}
          className="bg-background text-foreground h-9 rounded-lg border px-2 text-sm font-medium"
          aria-label="Rodada"
        >
          {d.rounds.map((r) => (
            <option key={r.key} value={r.key}>
              {roundLabel(d.by, r)} · {r.done}/{r.games} jogos
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={() => go(index + 1)}
          disabled={index >= d.rounds.length - 1}
          className="hover:bg-muted rounded-lg border p-1.5 disabled:opacity-40"
          aria-label="Próxima rodada"
        >
          <ChevronRight className="size-4" />
        </button>
        {current && (
          <span className="text-muted-foreground text-xs">
            {current.done === current.games
              ? "rodada encerrada"
              : `${current.done} de ${current.games} jogos encerrados`}
          </span>
        )}
      </div>
      <ul className="bg-card divide-y rounded-xl border">
        {d.matches.map((g) => {
          const live = g.status === "live";
          const done = g.status === "finished";
          return (
            <li
              key={g.match_id}
              className="grid grid-cols-[4.5rem_1fr_auto_1fr_auto] items-center gap-2 px-3 py-2 text-sm sm:grid-cols-[7.5rem_1fr_auto_1fr_auto]"
            >
              <span
                className={cn(
                  "text-xs tabular-nums sm:whitespace-nowrap",
                  live ? "text-down font-semibold" : "text-muted-foreground",
                )}
              >
                {live ? "ao vivo" : g.status === "postponed" ? "adiado" : when(g.kickoff)}
              </span>
              <ClubLink id={g.home_id} apiId={g.home_api_id} name={g.home} className="justify-end text-right" />
              <span className="w-14 text-center font-semibold tabular-nums">
                {done || live ? `${g.home_goals ?? 0} × ${g.away_goals ?? 0}` : "×"}
              </span>
              <ClubLink id={g.away_id} apiId={g.away_api_id} name={g.away} />
              <Link href={`/jogo?id=${g.match_id}`} className="text-primary text-xs whitespace-nowrap hover:underline">
                abrir ›
              </Link>
              {g.referee && (
                <span className="text-muted-foreground col-span-5 -mt-1 text-[11px] sm:col-span-4 sm:col-start-2">
                  árbitro: {g.referee}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      <p className="text-muted-foreground text-[11px]">
        Horários de Brasília.{" "}
        {d.by === "day"
          ? "A fonte não traz o número da rodada nesta competição: sexta a segunda forma uma rodada; terça a quinta, outra."
          : "Ao abrir, aparece a primeira rodada com jogo por terminar."}
      </p>
    </div>
  );
}
