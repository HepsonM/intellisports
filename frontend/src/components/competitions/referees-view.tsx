"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";

import { num, SortHead, when } from "./common";

type Referee = {
  name: string;
  games: number;
  cards: number | null;
  fouls: number | null;
  diff: number | null;
  season_games: number;
  season_cards: number | null;
  last: string;
};
type Upcoming = {
  match_id: number;
  kickoff: string;
  home: string;
  away: string;
  referee: string;
  referee_cards: number | null;
  referee_games: number;
};
type Referees = {
  referees: Referee[];
  league_cards: number | null;
  games: number;
  upcoming: Upcoming[];
  seasons: string[];
};
type Sort = "season_games" | "games" | "cards" | "diff" | "name";

const SMALL = 8;

/** Árbitros da liga: cartões por jogo (amarelo 1, vermelho 2) contra a média, nesta temporada e no histórico. */
export function RefereesView({ code }: { code: string }) {
  const [sort, setSort] = useState<Sort>("season_games");
  const query = useQuery({
    queryKey: ["leagues", "referees", code],
    queryFn: () => api<Referees>(`/api/explore/leagues/${code}/referees`),
    staleTime: 600_000,
  });
  if (query.isPending) return <LoadingState rows={8} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  if (!d.referees.length)
    return (
      <EmptyState title="Sem árbitros registrados nesta competição">
        A fonte não trouxe o árbitro dos jogos desta competição nas últimas temporadas.
      </EmptyState>
    );
  const rows = [...d.referees].sort((a, b) => {
    if (sort === "name") return a.name.localeCompare(b.name);
    if (sort === "season_games") return b.season_games - a.season_games || b.games - a.games;
    return (b[sort] ?? -99) - (a[sort] ?? -99);
  });
  return (
    <div className="flex flex-col gap-3">
      {d.upcoming.length > 0 && (
        <section className="bg-card flex flex-col gap-1 rounded-xl border p-3">
          <h3 className="text-sm font-semibold">Próximos jogos com árbitro anunciado</h3>
          <ul className="divide-y text-sm">
            {d.upcoming.map((u) => (
              <li key={u.match_id} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-1.5">
                <span className="text-muted-foreground w-28 text-xs tabular-nums">{when(u.kickoff)}</span>
                <Link href={`/jogo?id=${u.match_id}`} className="min-w-0 flex-1 truncate hover:underline">
                  {u.home} × {u.away}
                </Link>
                <span className="text-xs">
                  {u.referee}
                  <span className="text-muted-foreground">
                    {u.referee_games
                      ? ` · ${num(u.referee_cards)} cartões/jogo em ${u.referee_games} jogos`
                      : " · sem histórico na liga"}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="bg-card overflow-x-auto rounded-xl border">
        <table className="w-full min-w-[680px] text-sm">
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b text-left">
              <SortHead k="name" label="Árbitro" sort={sort} onSort={setSort} className="pl-3" />
              <SortHead k="season_games" label="Nesta temporada" sort={sort} onSort={setSort} className="text-right" />
              <SortHead k="games" label="Jogos (histórico)" sort={sort} onSort={setSort} className="text-right" />
              <SortHead k="cards" label="Cartões/jogo" sort={sort} onSort={setSort} className="text-right" />
              <SortHead k="diff" label="Contra a média" sort={sort} onSort={setSort} className="text-right" />
              <th className="px-2 py-2 text-right font-normal">Faltas/jogo</th>
              <th className="px-3 py-2 text-right font-normal">Último jogo</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className="h-10 border-b last:border-0">
                <td className="py-1.5 pl-3 font-medium">
                  {r.name}
                  {r.games < SMALL && <span className="text-muted-foreground ml-1 text-[11px]">(amostra pequena)</span>}
                </td>
                <td className="px-2 text-right tabular-nums">
                  {r.season_games ? (
                    <>
                      {r.season_games} <span className="text-muted-foreground text-xs">· {num(r.season_cards)}</span>
                    </>
                  ) : (
                    <span className="text-muted-foreground">–</span>
                  )}
                </td>
                <td className="text-muted-foreground px-2 text-right tabular-nums">{r.games}</td>
                <td className="px-2 text-right font-semibold tabular-nums">{num(r.cards)}</td>
                <td className="px-2 text-right tabular-nums">
                  {r.diff === null ? "–" : `${r.diff > 0 ? "+" : ""}${num(r.diff)}`}
                </td>
                <td className="text-muted-foreground px-2 text-right tabular-nums">{num(r.fouls, 1)}</td>
                <td className="text-muted-foreground px-3 text-right text-xs tabular-nums">
                  {new Date(r.last).toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" })}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ChartGuide title="Como ler">
        <p>
          Cartões por jogo somam os dois times, como a casa conta (amarelo 1, vermelho 2), no histórico das temporadas{" "}
          {d.seasons.join(", ")} ({d.games} jogos com árbitro registrado). <b>Contra a média</b> compara com a média da
          liga nesse período ({num(d.league_cards)} por jogo). &quot;Nesta temporada&quot; mostra jogos e cartões por
          jogo só da temporada atual; em várias ligas a fonte só informa o árbitro perto do jogo. Com menos de {SMALL}{" "}
          jogos, a média engana. O árbitro é o fator mais forte do nosso modelo de cartões, mas isto é descrição, não
          sinal.
        </p>
      </ChartGuide>
    </div>
  );
}
