"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Side = {
  team: string;
  position: number | null;
  points: number;
  played: number;
  games_left: number;
  best: number;
  worst: number;
  text: string;
  kind: "settled" | "fight" | "relegation" | "open";
};
type Stakes = { source: string; updated_at: string | null; league: string; home: Side; away: Side } | null;

/** "O que cada time ainda disputa" na página do jogo (aba Notícias e contexto). Calculado pelos dados, não pelo Claude. */
export function MatchStakes({ matchId, league }: { matchId: number; league?: string }) {
  const query = useQuery({
    queryKey: ["leagues", "stakes", matchId],
    queryFn: () => api<Stakes>(`/api/explore/leagues/match/${matchId}/stakes`),
    staleTime: 600_000,
  });
  const d = query.data;
  if (!d) return null;
  return (
    <section className="bg-card flex flex-col gap-2 rounded-xl border p-3">
      <h3 className="text-sm font-semibold">O que cada time ainda disputa</h3>
      <div className="grid gap-2 sm:grid-cols-2">
        {(["home", "away"] as const).map((side) => {
          const s = d[side];
          return (
            <div key={side} className="rounded-lg border p-2.5">
              <p className={cn("text-sm font-semibold", side === "home" ? "text-home" : "text-away")}>{s.team}</p>
              <p className="text-muted-foreground text-xs tabular-nums">
                {s.position ? `${s.position}º · ` : ""}
                {s.points} pontos em {s.played} jogos · faltam {s.games_left}
              </p>
              <p
                className={cn(
                  "mt-1 text-sm",
                  s.kind === "relegation" || s.text === "rebaixado"
                    ? "text-down"
                    : s.kind === "settled"
                      ? "text-muted-foreground"
                      : "text-foreground",
                )}
              >
                {s.text}
                {s.best !== s.worst && (
                  <span className="text-muted-foreground text-xs">
                    {" "}
                    (pode terminar de {s.best}º a {s.worst}º)
                  </span>
                )}
              </p>
            </div>
          );
        })}
      </div>
      <p className="text-muted-foreground text-[11px]">
        Calculado pelos dados ({d.source}), não pelo Claude: a melhor e a pior colocação ainda possíveis contra as
        faixas da liga, sem saldo de gols. É contexto: o &quot;contexto da tabela&quot; já foi testado 3 vezes como
        regra de aposta e não mostrou vantagem (o mercado já embute a motivação).{" "}
        {league && (
          <Link href={`/competicoes?c=${league}&ver=tabela`} className="text-primary hover:underline">
            Ver a tabela ›
          </Link>
        )}
      </p>
    </section>
  );
}
