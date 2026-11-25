"use client";

import { useQuery } from "@tanstack/react-query";

import { ErrorState, LoadingState } from "@/components/states";
import { api, formatPct } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import type { MatchContext, TeamForm } from "@/lib/types";

const num = (v: number | null, digits = 1) =>
  v === null ? "–" : v.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const pct = (v: number | null) => (v === null ? "–" : formatPct(v, 0));
const date = (iso: string) => new Date(iso).toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" });

function FormRow({ form }: { form: TeamForm }) {
  return (
    <tr className="border-b last:border-0">
      <th scope="row" className="px-2 py-1 text-left font-medium">
        {form.team}
      </th>
      <td className="px-2 py-1 font-mono tracking-wider">{form.results || "–"}</td>
      <td className="px-2 py-1 text-right tabular-nums">
        {num(form.goals_for)} / {num(form.goals_against)}
      </td>
      <td className="px-2 py-1 text-right tabular-nums">
        {num(form.yellow)} / {num(form.red, 2)}
      </td>
      <td className="px-2 py-1 text-right tabular-nums">{num(form.corners)}</td>
    </tr>
  );
}

/** Confronto direto, forma, cartões e escanteios calculados pelo nosso histórico (sem o Claude, sem custo). */
export function MatchContextPanel({ matchId }: { matchId: number }) {
  const query = useQuery({
    queryKey: ["match-context", matchId],
    queryFn: () => api<MatchContext>(`/api/matches/${matchId}/context`),
    staleTime: 10 * 60_000,
  });
  if (query.isPending) return <LoadingState label="Calculando..." />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const c = query.data;
  const h = c.head_to_head;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[480px] text-xs">
          <caption className="text-muted-foreground mb-1 text-left">
            Últimos 6 jogos no histórico (V vitória, E empate, D derrota; mais recente à esquerda). Cartões e
            escanteios: média dos últimos 10 jogos com esse dado.
          </caption>
          <thead className="text-muted-foreground">
            <tr className="border-b">
              <th scope="col" className="px-2 py-1 text-left">
                Time
              </th>
              <th scope="col" className="px-2 py-1 text-left">
                Forma
              </th>
              <th scope="col" className="px-2 py-1 text-right">
                Gols pró / contra
              </th>
              <th scope="col" className="px-2 py-1 text-right">
                Amarelos / vermelhos
              </th>
              <th scope="col" className="px-2 py-1 text-right">
                Escanteios
              </th>
            </tr>
          </thead>
          <tbody>
            <FormRow form={c.home} />
            <FormRow form={c.away} />
          </tbody>
        </table>
      </div>
      <div>
        <p className="font-medium">
          Confronto direto: {h.games.length} jogo(s) no histórico
          {h.games.length > 0 &&
            ` · ${c.home.team} ${h.home_wins} vitória(s), ${h.draws} empate(s), ${c.away.team} ${h.away_wins} · ` +
              `média de ${num(h.average_goals)} gols · mais de 2,5 em ${pct(h.over_2_5)} · ambos marcam em ${pct(h.both_scored)}`}
        </p>
        {h.games.length > 0 && (
          <ul className="text-muted-foreground mt-1 grid gap-x-4 text-xs sm:grid-cols-2">
            {h.games.map((g) => (
              <li key={g.kickoff_utc}>
                {date(g.kickoff_utc)} · {g.home} {g.home_goals}–{g.away_goals} {g.away}{" "}
                <span>({LEAGUE_NAMES[g.league] ?? g.league})</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {c.notes.map((n) => (
        <p key={n} className="text-muted-foreground text-xs">
          {n}
        </p>
      ))}
    </div>
  );
}
