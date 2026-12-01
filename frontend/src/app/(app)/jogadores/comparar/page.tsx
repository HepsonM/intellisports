"use client";

import { useQuery } from "@tanstack/react-query";
import { Users } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const LEAGUES = [
  ["EPL", "Premier League"],
  ["SERIE_A", "Serie A"],
  ["LA_LIGA", "La Liga"],
  ["BUNDESLIGA", "Bundesliga"],
  ["BRASILEIRAO", "Brasileirão"],
] as const;
const STATS = [
  ["shots", "Chutes"],
  ["shots_on", "Chutes no gol"],
  ["fouls_committed", "Faltas cometidas"],
  ["fouls_drawn", "Faltas sofridas"],
  ["tackles", "Desarmes"],
  ["yellow", "Cartões amarelos"],
  ["goals", "Gols"],
  ["assists", "Assistências"],
  ["saves", "Defesas do goleiro"],
] as const;

type Row = {
  player_id: number;
  name: string;
  position_name: string;
  team: string;
  games: number;
  minutes: number;
  total: number;
  per90: number | null;
  per_game: number | null;
};

const num = (v: number | null, d = 2) => (v === null ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: d }));

export default function ComparePage() {
  const [league, setLeague] = useState("EPL");
  const [stat, setStat] = useState("shots");
  const [minMinutes, setMinMinutes] = useState(450);
  const query = useQuery({
    queryKey: ["props", "compare", league, stat, minMinutes],
    queryFn: () =>
      api<{ players: Row[]; label: string }>(
        `/api/explore/props/compare?league=${league}&stat=${stat}&min_minutes=${minMinutes}`,
      ),
  });
  const select = "bg-background text-foreground h-9 rounded-lg border px-2 text-sm";
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Users}
        title="Comparar jogadores"
        summary="Os jogadores de uma liga ordenados por uma estatística, por 90 minutos, nos últimos ~10 meses."
        about={
          <>
            Por 90 minutos para comparar quem joga muito com quem joga pouco. O mínimo de minutos evita que quem jogou
            só alguns jogos apareça no topo por acaso. Ordenar só organiza a lista: não indica onde apostar.
          </>
        }
      />
      <div className="flex flex-wrap gap-2">
        <select value={league} onChange={(e) => setLeague(e.target.value)} className={select} aria-label="Liga">
          {LEAGUES.map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
        <select value={stat} onChange={(e) => setStat(e.target.value)} className={select} aria-label="Estatística">
          {STATS.map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
        <select
          value={minMinutes}
          onChange={(e) => setMinMinutes(Number(e.target.value))}
          className={select}
          aria-label="Mínimo de minutos"
        >
          {[270, 450, 900, 1350].map((m) => (
            <option key={m} value={m}>
              {m}+ minutos
            </option>
          ))}
        </select>
      </div>
      {query.isPending && <LoadingState rows={8} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && query.data.players.length === 0 && <EmptyState title="Ninguém com minutos suficientes" />}
      {query.data && query.data.players.length > 0 && (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full min-w-[560px] text-sm">
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b text-left">
                <th className="px-3 py-2 font-normal">Jogador</th>
                <th className="px-3 py-2 text-right font-normal">Por 90 min</th>
                <th className="px-3 py-2 text-right font-normal">Por jogo</th>
                <th className="px-3 py-2 text-right font-normal">Total</th>
                <th className="px-3 py-2 text-right font-normal">Jogos · min</th>
              </tr>
            </thead>
            <tbody>
              {query.data.players.map((r) => (
                <tr key={r.player_id} className={cn("border-b last:border-0")}>
                  <td className="px-3 py-2">
                    <Link href={`/jogadores?id=${r.player_id}`} className="font-medium hover:underline">
                      {r.name}
                    </Link>
                    <span className="text-muted-foreground ml-1.5 text-xs">
                      {r.team} · {r.position_name}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-right font-semibold tabular-nums">{num(r.per90)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{num(r.per_game)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.total}</td>
                  <td className="text-muted-foreground px-3 py-2 text-right text-xs tabular-nums">
                    {r.games} · {r.minutes}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
