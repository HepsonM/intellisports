"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { num } from "@/components/competitions/common";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";

/** Aba Padrões do clube: como os jogos costumam correr, sempre com a amostra (02/12/2026). */

type Half = { for: number; against: number; games: number };
type Patterns = {
  games: number;
  with_events: number;
  league_name: string | null;
  minutes: { label: string; for: number; against: number }[];
  first_goal: { scored: number[]; conceded: number[]; none: number };
  comebacks: number;
  led_not_won: number;
  halves: { first: Half; second: Half };
  tiers: {
    tier: string;
    win: number;
    draw: number;
    loss: number;
    goals_for: number;
    goals_against: number;
    games: number;
  }[];
};

const TIER_NAMES: Record<string, string> = { cima: "Parte de cima", meio: "Meio", baixo: "Parte de baixo" };

function Box({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="bg-card flex flex-col gap-2 rounded-xl border p-3">
      <h3 className="text-sm font-semibold">{title}</h3>
      {children}
    </section>
  );
}

const wdl = (r: number[]) => `${r[0]}V ${r[1]}E ${r[2]}D`;
const total = (r: number[]) => r.reduce((a, b) => a + b, 0);

export function PatternsView({ id }: { id: number }) {
  const [comp, setComp] = useState("league");
  const query = useQuery({
    queryKey: ["clubs", "patterns", id, comp],
    queryFn: () => api<Patterns>(`/api/explore/club-board/${id}/patterns?comp=${comp}`),
    placeholderData: (prev) => prev,
    staleTime: 300_000,
  });
  const d = query.data;
  const max = d ? Math.max(1, ...d.minutes.map((b) => Math.max(b.for, b.against))) : 1;
  return (
    <div className="flex flex-col gap-3">
      <Chips
        label="Competições"
        size="sm"
        value={comp}
        onChange={setComp}
        options={[
          { value: "league", label: "Só a liga" },
          { value: "all", label: "Todas" },
        ]}
      />
      {query.isPending && <LoadingState rows={6} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && d.with_events === 0 && (
        <EmptyState title="Sem os gols minuto a minuto neste recorte">
          Os padrões usam os eventos de cada jogo, que não temos para os jogos de copa trazidos só com o placar.
        </EmptyState>
      )}
      {d && d.with_events > 0 && (
        <>
          <p className="text-muted-foreground text-xs">
            Temporada atual: {d.with_events} jogos com os gols minuto a minuto
            {d.games > d.with_events ? ` (de ${d.games}; os outros têm eventos incompletos e ficam de fora)` : ""}.
          </p>
          <div className="grid gap-3 lg:grid-cols-2">
            <Box title="Gols por faixa de minuto">
              <ul className="flex flex-col gap-1.5 text-xs">
                {d.minutes.map((b) => (
                  <li key={b.label} className="grid grid-cols-[3.5rem_1fr_1fr] items-center gap-2">
                    <span className="text-muted-foreground tabular-nums">{b.label}</span>
                    <span className="flex items-center justify-end gap-1.5">
                      <span className="tabular-nums">{b.for}</span>
                      <span className="bg-up/70 h-3 rounded-sm" style={{ width: `${(b.for / max) * 100}%` }} />
                    </span>
                    <span className="flex items-center gap-1.5">
                      <span className="bg-down/70 h-3 rounded-sm" style={{ width: `${(b.against / max) * 100}%` }} />
                      <span className="tabular-nums">{b.against}</span>
                    </span>
                  </li>
                ))}
              </ul>
              <p className="text-muted-foreground text-[11px]">À esquerda, gols feitos; à direita, sofridos.</p>
            </Box>
            <Box title="Primeiro gol">
              <ul className="flex flex-col gap-1 text-sm">
                <li>
                  Marcou primeiro em <b>{total(d.first_goal.scored)}</b> jogos:{" "}
                  <span className="tabular-nums">{wdl(d.first_goal.scored)}</span>
                </li>
                <li>
                  Sofreu primeiro em <b>{total(d.first_goal.conceded)}</b> jogos:{" "}
                  <span className="tabular-nums">{wdl(d.first_goal.conceded)}</span>
                </li>
                <li className="text-muted-foreground">Sem gols: {d.first_goal.none} jogos</li>
                <li>
                  Viradas (venceu depois de sofrer o 1º gol): <b>{d.comebacks}</b>
                </li>
                <li>
                  Esteve na frente e não venceu: <b>{d.led_not_won}</b>
                </li>
              </ul>
            </Box>
            <Box title="1º × 2º tempo">
              <table className="w-full text-sm">
                <thead className="text-muted-foreground text-xs">
                  <tr className="text-left">
                    <th className="font-normal" />
                    <th className="text-right font-normal">Feitos</th>
                    <th className="text-right font-normal">Sofridos</th>
                    <th className="text-right font-normal">Por jogo (feitos × sofridos)</th>
                  </tr>
                </thead>
                <tbody>
                  {(
                    [
                      ["1º tempo", d.halves.first],
                      ["2º tempo", d.halves.second],
                    ] as const
                  ).map(([label, h]) => (
                    <tr key={label} className="h-8">
                      <td>{label}</td>
                      <td className="text-right tabular-nums">{h.for}</td>
                      <td className="text-right tabular-nums">{h.against}</td>
                      <td className="text-muted-foreground text-right tabular-nums">
                        {num(h.games ? h.for / h.games : null)} × {num(h.games ? h.against / h.games : null)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Box>
            {d.tiers.some((t) => t.games > 0) && (
              <Box title={`Contra a tabela (${d.league_name ?? "liga"})`}>
                <table className="w-full text-sm">
                  <thead className="text-muted-foreground text-xs">
                    <tr className="text-left">
                      <th className="font-normal">Adversário</th>
                      <th className="text-right font-normal">Jogos</th>
                      <th className="text-right font-normal">V · E · D</th>
                      <th className="text-right font-normal">Gols</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.tiers.map((t) => (
                      <tr key={t.tier} className="h-8">
                        <td>{TIER_NAMES[t.tier] ?? t.tier}</td>
                        <td className="text-right tabular-nums">{t.games}</td>
                        <td className="text-right tabular-nums">
                          {t.win} · {t.draw} · {t.loss}
                        </td>
                        <td className="text-right tabular-nums">
                          {t.goals_for}:{t.goals_against}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="text-muted-foreground text-[11px]">
                  Terços pela posição atual do adversário na tabela montada com os resultados.
                </p>
              </Box>
            )}
          </div>
          <ChartGuide title="Como ler">
            <p>
              Descrição de como os jogos do time correram nesta temporada, com a amostra à vista. Padrão visto em poucos
              jogos engana: &quot;marca muito no fim&quot; com 8 gols pode ser acaso. O mercado conhece estes números;
              para um padrão virar regra de entrada, precisa de pré-registro e de jogos novos. Gol contra conta para
              quem se beneficiou; pênalti perdido não conta; jogos em que os eventos não batem com o placar (ex.: gol
              anulado pelo VAR) ficam de fora.
            </p>
          </ChartGuide>
        </>
      )}
    </div>
  );
}
