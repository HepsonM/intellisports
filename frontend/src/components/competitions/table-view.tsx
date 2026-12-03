"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { ClubLink, FormStrip } from "@/components/explore/parts";
import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { type CompetitionDetail, type Standing } from "@/lib/explore";
import { cn } from "@/lib/utils";

type Split = {
  played: number;
  win: number;
  draw: number;
  lose: number;
  goals_for: number;
  goals_against: number;
  points: number;
};
type Stakes = { best: number; worst: number; zones: string[]; text: string; kind: "settled" | "fight" | "relegation" };
type Row = Standing & { home?: Split; away?: Split; stakes?: Stakes | null };

/** O que o time ainda disputa: texto curto e a faixa de colocações possíveis. Cor neutra; só o rebaixamento em vermelho. */
function StakesText({ s }: { s: Stakes }) {
  return (
    <span className="text-xs">
      <span
        className={cn(
          s.kind === "relegation" || s.text === "rebaixado"
            ? "text-down"
            : s.kind === "settled"
              ? "text-muted-foreground"
              : "text-foreground",
        )}
      >
        {s.text}
      </span>
      {s.best !== s.worst && (
        <span className="text-muted-foreground">
          {" "}
          ({s.best}º a {s.worst}º)
        </span>
      )}
    </span>
  );
}
type View = "all" | "home" | "away";

/** Zonas pela descrição da fonte (Champions, rebaixamento...), com o texto em português na dica. */
function zone(description: string) {
  const d = description.toLowerCase();
  if (d.includes("relegation")) return "bg-down";
  if (d.includes("champions league") || d.includes("promotion") || d.includes("libertadores")) return "bg-up";
  if (d.includes("europa") || d.includes("conference") || d.includes("sudamericana") || d.includes("play"))
    return "bg-warning";
  return "bg-transparent";
}

const ZONE_NAMES: [string, string][] = [
  ["bg-up", "classificação / acesso"],
  ["bg-warning", "outras vagas / repescagem"],
  ["bg-down", "rebaixamento"],
];

function line(r: Row, view: View): Split {
  if (view === "home" && r.home) return r.home;
  if (view === "away" && r.away) return r.away;
  return {
    played: r.played,
    win: r.win,
    draw: r.draw,
    lose: r.lose,
    goals_for: r.goals_for,
    goals_against: r.goals_against,
    points: r.points,
  };
}

/** Tabela: classificação geral (da API-Football, cache de 3 h) ou só em casa / só fora. */
export function TableView({ code, onRounds }: { code: string; onRounds: () => void }) {
  const [view, setView] = useState<View>("all");
  const query = useQuery({
    queryKey: ["explore", "competition", code],
    queryFn: () => api<CompetitionDetail>(`/api/explore/competitions/${code}`),
    staleTime: 300_000,
  });
  if (query.isPending) return <LoadingState rows={8} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const rows = query.data.standings as Row[];
  if (!rows.length)
    return query.data.standings_error ? (
      <Callout tone="warning" title="Classificação indisponível">
        {query.data.standings_error}
      </Callout>
    ) : (
      <EmptyState
        title="Sem classificação"
        action={
          <button type="button" onClick={onRounds} className="text-primary text-sm hover:underline">
            Ver as rodadas ›
          </button>
        }
      >
        Copa em mata-mata ou fase sem tabela.
      </EmptyState>
    );
  const groups = [...new Set(rows.map((r) => r.group))];
  const hasSplit = rows.some((r) => r.home && r.home.played);
  const hasStakes = rows.some((r) => r.stakes);
  return (
    <div className="flex flex-col gap-3">
      {hasSplit && (
        <Chips
          label="Recorte"
          size="sm"
          value={view}
          onChange={setView}
          options={[
            { value: "all", label: "Geral" },
            { value: "home", label: "Só em casa" },
            { value: "away", label: "Só fora" },
          ]}
        />
      )}
      {groups.map((group) => {
        const mine = rows.filter((r) => r.group === group);
        const ordered =
          view === "all"
            ? mine
            : [...mine].sort((a, b) => {
                const x = line(a, view);
                const y = line(b, view);
                return (
                  y.points - x.points ||
                  y.goals_for - y.goals_against - (x.goals_for - x.goals_against) ||
                  y.goals_for - x.goals_for
                );
              });
        return (
          <div key={group} className="bg-card overflow-x-auto rounded-xl border">
            {groups.length > 1 && <p className="px-3 pt-2 text-sm font-medium">{group}</p>}
            <table className="w-full text-sm sm:min-w-[560px]">
              <thead className="text-muted-foreground text-xs">
                <tr className="border-b">
                  <th className="w-10 py-2 pl-3 text-left font-normal">#</th>
                  <th className="py-2 text-left font-normal">Clube</th>
                  {["J", "V", "E", "D", "Gols", "SG", "Pts"].map((h) => (
                    <th
                      key={h}
                      className={cn(
                        "px-1.5 py-2 text-right font-normal",
                        ["V", "E", "D", "Gols"].includes(h) && "hidden sm:table-cell",
                      )}
                    >
                      {h}
                    </th>
                  ))}
                  {view === "all" && hasStakes && (
                    <th className="hidden px-3 py-2 text-left font-normal md:table-cell">Ainda disputa</th>
                  )}
                  {view === "all" && (
                    <th className="hidden px-3 py-2 text-left font-normal sm:table-cell">
                      Últimos 5 (antigo → recente)
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {ordered.map((r, i) => {
                  const s = line(r, view);
                  const gd = s.goals_for - s.goals_against;
                  return (
                    <tr key={`${r.group}-${r.api_team_id}`} className="h-10 border-b last:border-0">
                      <td className="pl-3">
                        <span className="flex items-center gap-1.5 tabular-nums">
                          <span
                            className={cn(
                              "h-5 w-1 rounded-full",
                              view === "all" ? zone(r.description) : "bg-transparent",
                            )}
                            title={r.description}
                          />
                          {view === "all" ? r.rank : i + 1}
                        </span>
                      </td>
                      <td className="max-w-52 py-1">
                        <ClubLink id={r.team_id} apiId={r.api_team_id} name={r.team} />
                        {view === "all" && r.stakes && (
                          <span className="block pl-7 md:hidden">
                            <StakesText s={r.stakes} />
                          </span>
                        )}
                      </td>
                      {[
                        s.played,
                        s.win,
                        s.draw,
                        s.lose,
                        `${s.goals_for}:${s.goals_against}`,
                        gd > 0 ? `+${gd}` : gd,
                      ].map((v, k) => (
                        <td
                          key={k}
                          className={cn(
                            "text-muted-foreground px-1.5 text-right tabular-nums",
                            k >= 1 && k <= 4 && "hidden sm:table-cell",
                          )}
                        >
                          {v}
                        </td>
                      ))}
                      <td className="px-1.5 text-right font-semibold tabular-nums">{s.points}</td>
                      {view === "all" && hasStakes && (
                        <td className="hidden px-3 md:table-cell">{r.stakes && <StakesText s={r.stakes} />}</td>
                      )}
                      {view === "all" && (
                        <td className="hidden px-3 sm:table-cell">
                          <FormStrip results={r.form.split("").reverse()} />
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        );
      })}
      {view === "all" && (
        <p className="text-muted-foreground flex flex-wrap gap-3 text-xs">
          {ZONE_NAMES.map(([tone, label]) => (
            <span key={tone} className="flex items-center gap-1.5">
              <span className={cn("h-3 w-1 rounded-full", tone)} aria-hidden="true" /> {label}
            </span>
          ))}
        </p>
      )}
      <ChartGuide title="Como ler">
        <p>
          A classificação vem da API-Football e fica guardada por 3 horas. <b>Só em casa</b> e <b>só fora</b> refazem a
          tabela com os jogos de cada mando (3 pontos por vitória, 1 por empate). Nos <b>últimos 5</b>, o mais antigo
          fica à esquerda: V vitória, E empate, D derrota. <b>Ainda disputa</b> é matemático: a melhor e a pior
          colocação que o time ainda pode alcançar (ganhando ou perdendo tudo o que falta, sem contar saldo de gols)
          contra as faixas da liga (título, vagas, rebaixamento); &quot;garantido&quot; só aparece quando é certo. As
          faixas são uma aproximação do regulamento. Toque num clube para abrir a página dele.
        </p>
      </ChartGuide>
    </div>
  );
}
