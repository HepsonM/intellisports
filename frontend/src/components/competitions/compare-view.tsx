"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";

import { Delta, num, pct, SortHead } from "./common";

type Nums = Record<string, number | null> & { games: number };
type LeagueRow = { code: string; name: string; country: string; season: string; now: Nums; history: Nums };
type Compare = { leagues: LeagueRow[]; average: Record<string, number | null> };

const COLUMNS = [
  { k: "goals", label: "Gols/jogo", pct: false },
  { k: "over_2_5", label: "+2,5", pct: true },
  { k: "btts", label: "Ambos marcam", pct: true },
  { k: "home_win", label: "Mandante vence", pct: true },
  { k: "draw", label: "Empate", pct: true },
  { k: "corners", label: "Escanteios", pct: false },
  { k: "cards", label: "Cartões", pct: false },
  { k: "shots", label: "Chutes", pct: false },
  { k: "xg", label: "xG", pct: false },
] as const;
type Key = (typeof COLUMNS)[number]["k"] | "name";

/** "Todas": uma linha por liga, a temporada atual contra as 3 anteriores e contra a média das ligas. */
export function CompareView({ onPick }: { onPick: (code: string) => void }) {
  const [sort, setSort] = useState<Key>("goals");
  const query = useQuery({
    queryKey: ["leagues", "compare"],
    queryFn: () => api<Compare>("/api/explore/leagues/compare"),
    staleTime: 600_000,
  });
  if (query.isPending) return <LoadingState rows={6} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  if (!d.leagues.length) return <EmptyState title="Sem jogos suficientes nas ligas nesta temporada" />;
  const rows = [...d.leagues].sort((a, b) =>
    sort === "name" ? a.name.localeCompare(b.name) : (b.now[sort] ?? -1) - (a.now[sort] ?? -1),
  );
  return (
    <div className="flex flex-col gap-2">
      <div className="bg-card overflow-x-auto rounded-xl border">
        <table className="w-full min-w-[920px] text-sm">
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b text-left">
              <SortHead k="name" label="Liga" sort={sort} onSort={setSort} className="pl-3" />
              <th className="px-2 py-2 text-right font-normal">Jogos</th>
              {COLUMNS.map((c) => (
                <SortHead key={c.k} k={c.k} label={c.label} sort={sort} onSort={setSort} className="text-right" />
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.code} className="border-b align-top last:border-0">
                <td className="py-2 pl-3">
                  <button
                    type="button"
                    onClick={() => onPick(r.code)}
                    className="text-left font-medium hover:underline"
                  >
                    {r.name}
                  </button>
                  <span className="text-muted-foreground block text-[11px]">
                    {r.country} · {r.season}
                  </span>
                </td>
                <td className="text-muted-foreground px-2 py-2 text-right tabular-nums">{r.now.games}</td>
                {COLUMNS.map((c) => (
                  <td key={c.k} className="px-2 py-2 text-right tabular-nums">
                    <span className="font-semibold">{c.pct ? pct(r.now[c.k]) : num(r.now[c.k])}</span>
                    <span className="block text-[11px]">
                      <Delta value={r.now[c.k]} base={r.history[c.k]} asPct={c.pct} />
                    </span>
                  </td>
                ))}
              </tr>
            ))}
            <tr className="bg-muted/40 text-muted-foreground">
              <td className="py-2 pl-3 text-xs font-medium">Média das ligas</td>
              <td />
              {COLUMNS.map((c) => (
                <td key={c.k} className="px-2 py-2 text-right text-xs tabular-nums">
                  {c.pct ? pct(d.average[c.k]) : num(d.average[c.k])}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <ChartGuide title="Como ler">
        <p>
          Cada linha é uma liga na temporada atual, com os dois times somados (escanteios, cartões e chutes por jogo;
          cartões contam amarelo 1 e vermelho 2). Embaixo de cada número, a seta compara com a média das 3 temporadas
          anteriores da mesma liga (&quot;pts&quot; = pontos percentuais). A última linha é a média das ligas. Toque no
          nome para abrir a liga; toque no cabeçalho para ordenar. É descrição da liga, não sinal.
        </p>
      </ChartGuide>
    </div>
  );
}
