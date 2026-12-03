"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { ClubLink } from "@/components/explore/parts";
import { Chips } from "@/components/patterns/chips";
import { FormBars } from "@/components/players/board-parts";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";

import { num, SortHead } from "./common";

type TeamRow = {
  team_id: number;
  name: string;
  api_id: number | null;
  games: number;
  for: number | null;
  against: number | null;
  total: number | null;
  form: number[];
};
type Teams = { stat: string; label: string; teams: TeamRow[]; league_avg: number | null };
type Sort = "for" | "against" | "total" | "name";

const STATS = [
  { value: "goals", label: "Gols" },
  { value: "xg", label: "xG" },
  { value: "shots", label: "Chutes" },
  { value: "shots_on", label: "Chutes no gol" },
  { value: "corners", label: "Escanteios" },
  { value: "fouls", label: "Faltas" },
  { value: "cards", label: "Cartões" },
];

/** Times em números: a favor e contra por jogo numa estatística, com recorte de período e de mando. */
export function TeamsView({ code }: { code: string }) {
  const [stat, setStat] = useState("goals");
  const [period, setPeriod] = useState("season");
  const [venue, setVenue] = useState("all");
  const [sort, setSort] = useState<Sort>("for");
  const query = useQuery({
    queryKey: ["leagues", "teams", code, stat, period, venue],
    queryFn: () => api<Teams>(`/api/explore/leagues/${code}/teams?stat=${stat}&period=${period}&venue=${venue}`),
    placeholderData: (prev) => prev,
    staleTime: 600_000,
  });
  const d = query.data;
  const rows = d
    ? [...d.teams].sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name) : (b[sort] ?? -1) - (a[sort] ?? -1)))
    : [];
  return (
    <div className="flex flex-col gap-3">
      <Chips label="Estatística" size="sm" value={stat} onChange={setStat} options={STATS} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Chips
          label="Período"
          size="sm"
          value={period}
          onChange={setPeriod}
          options={[
            { value: "season", label: "Temporada" },
            { value: "last10", label: "Últimos 10 jogos" },
            { value: "last5", label: "Últimos 5 jogos" },
          ]}
        />
        <Chips
          label="Mando"
          size="sm"
          value={venue}
          onChange={setVenue}
          options={[
            { value: "all", label: "Casa e fora" },
            { value: "home", label: "Em casa" },
            { value: "away", label: "Fora" },
          ]}
        />
      </div>
      {query.isPending && <LoadingState rows={8} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && rows.length === 0 && (
        <EmptyState title="Sem esse número nesta competição">
          A fonte não trouxe essa estatística nos jogos desta temporada (ex.: xG no Brasileirão, copas acompanhadas só
          ao vivo).
        </EmptyState>
      )}
      {d && rows.length > 0 && (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full min-w-[620px] text-sm">
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b text-left">
                <th className="w-8 py-2 pl-3 font-normal">#</th>
                <SortHead k="name" label="Clube" sort={sort} onSort={setSort} />
                <th className="px-2 py-2 text-right font-normal">Jogos</th>
                <SortHead k="for" label="A favor" sort={sort} onSort={setSort} className="text-right" />
                <SortHead k="against" label="Contra" sort={sort} onSort={setSort} className="text-right" />
                <SortHead k="total" label="Total no jogo" sort={sort} onSort={setSort} className="text-right" />
                <th className="px-3 py-2 font-normal">A favor nos últimos 10</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.team_id} className="h-10 border-b last:border-0">
                  <td className="text-muted-foreground pl-3 tabular-nums">{i + 1}</td>
                  <td className="max-w-52 px-2">
                    <ClubLink id={r.team_id} apiId={r.api_id} name={r.name} />
                  </td>
                  <td className="text-muted-foreground px-2 text-right tabular-nums">{r.games}</td>
                  <td className="px-2 text-right font-semibold tabular-nums">{num(r.for)}</td>
                  <td className="px-2 text-right tabular-nums">{num(r.against)}</td>
                  <td className="text-muted-foreground px-2 text-right tabular-nums">{num(r.total)}</td>
                  <td className="px-3">
                    <FormBars values={r.form} />
                  </td>
                </tr>
              ))}
              <tr className="bg-muted/40 text-muted-foreground text-xs">
                <td />
                <td className="px-2 py-2 font-medium">Média da liga (por time)</td>
                <td />
                <td className="px-2 text-right tabular-nums">{num(d.league_avg)}</td>
                <td colSpan={3} />
              </tr>
            </tbody>
          </table>
        </div>
      )}
      {d && (
        <ChartGuide title="Como ler">
          <p>
            <b>A favor</b> é a média do time por jogo em {d.label.toLowerCase()}; <b>contra</b>, a dos adversários
            contra ele; <b>total no jogo</b>, os dois somados. O período e o mando refazem as médias só com esses jogos
            (os últimos 5 com poucos jogos enganam). As barras mostram o número a favor em cada um dos últimos 10 jogos,
            do mais antigo ao mais recente. Ordenar só organiza a lista: é descrição, não sinal.
          </p>
        </ChartGuide>
      )}
    </div>
  );
}
