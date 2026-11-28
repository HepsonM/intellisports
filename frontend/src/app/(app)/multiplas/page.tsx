"use client";

import { useQuery } from "@tanstack/react-query";
import { Layers } from "lucide-react";
import Link from "next/link";

import { Callout } from "@/components/patterns/callout";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { BOOK_NAMES, br, pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

type Leg = {
  match_id: number;
  kickoff: string;
  market: string;
  selection_label: string;
  odd: number;
  model: number;
  market_prob: number;
  book: string;
  home: string;
  away: string;
  result?: "won" | "lost" | "void";
};

type Combo = {
  family: string;
  name: string;
  legs: Leg[];
  odd: number;
  model_prob: number;
  market_prob: number;
  fair_odd: number | null;
  value: number;
};

type Entry = Combo & {
  id: number;
  decided_at: string;
  first_kickoff: string;
  profit: number | null;
  void: string | null;
  status: "pending" | "settled" | "void";
};

type Evaluation = {
  family: string;
  name: string;
  entries: number;
  settled: number;
  wins: number;
  hit_rate: number | null;
  model_prob: number | null;
  market_prob: number | null;
  avg_odd: number | null;
  profit: number | null;
  roi: number | null;
};

type View = { previews: Combo[]; entries: Entry[]; evaluation: Evaluation[] };

const ABOUT = (
  <>
    Em cada família (gols, vitória, escanteios), a múltipla de 2 ou 3 jogos com apito dentro de 3 horas que paga acima
    da odd justa do modelo. Cada perna precisa de valor: chance do modelo de 55% ou mais, pelo menos 3 pontos acima da
    casa sem margem e odd de 1,25 a 2,30. A múltipla precisa pagar 10% ou mais acima da odd justa (1 ÷ chance combinada
    do modelo), com odd total de 1,60 a 8,00; entre as que passam, fica a de maior chance. Ela é registrada 70 minutos
    antes do primeiro apito, com as odds da foto antecipada; antes disso é só prévia e pode mudar. Perde quando uma
    perna perde e ganha quando todas ganham. É estudo: fora da banca, do Agente de Risco e do N.
  </>
);

const LEG_CLASS: Record<string, string> = {
  won: "text-primary",
  lost: "text-destructive line-through",
  void: "text-muted-foreground line-through",
};

function time(iso: string) {
  return new Date(iso).toLocaleString("pt-BR", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

function Legs({ legs }: { legs: Leg[] }) {
  return (
    <ul className="flex flex-col divide-y">
      {legs.map((leg) => (
        <li key={`${leg.match_id}-${leg.market}`} className="flex flex-col gap-0.5 py-2 text-sm">
          <Link href={`/jogo?id=${leg.match_id}`} className="hover:text-primary font-medium">
            {leg.home} × {leg.away}
          </Link>
          <span className="text-muted-foreground text-xs">{time(leg.kickoff)}</span>
          <span className={cn("text-sm", leg.result && LEG_CLASS[leg.result])}>
            {leg.selection_label} a {br(leg.odd, 2)}{" "}
            <span className="text-muted-foreground text-xs">
              · modelo {pct(leg.model)} × casa {pct(leg.market_prob)} · {BOOK_NAMES[leg.book] ?? leg.book}
              {leg.result === "won" ? " · ganhou" : leg.result === "lost" ? " · perdeu" : ""}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Totals({ c }: { c: Combo }) {
  const boxes: [string, string, boolean][] = [
    ["Odd total", br(c.odd, 2), false],
    ["Odd justa (modelo)", c.fair_odd === null ? "–" : br(c.fair_odd, 2), false],
    ["Valor pelo modelo", `${c.value >= 0 ? "+" : "−"}${br(Math.abs(c.value) * 100, 1)}%`, c.value > 0],
  ];
  return (
    <div className="flex flex-col gap-2">
      <div className="grid grid-cols-3 gap-2 text-center">
        {boxes.map(([label, value, good]) => (
          <div key={label} className="rounded-lg border p-2">
            <div className="text-muted-foreground text-[11px]">{label}</div>
            <div className={cn("font-heading text-lg font-bold tabular-nums", good && "text-primary")}>{value}</div>
          </div>
        ))}
      </div>
      <p className="text-muted-foreground text-xs">
        Chance combinada: modelo {pct(c.model_prob)} × casa sem margem {pct(c.market_prob)}
      </p>
    </div>
  );
}

export default function Page() {
  const query = useQuery({
    queryKey: ["multiples"],
    queryFn: () => api<View>("/api/multiples"),
    refetchInterval: 120_000,
  });
  const data = query.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Layers}
        title="Múltiplas"
        summary="Múltiplas de 2 ou 3 jogos próximos que pagam acima da odd justa do modelo."
        about={ABOUT}
      />
      <Callout tone="honest" title="Valor é a opinião do modelo, não garantia">
        A margem da casa se multiplica: uns 5% por perna viram uns 15% na múltipla, e por isso a maioria das múltiplas
        perde no longo prazo. Aqui só entra a que paga acima da odd justa do modelo, mas o modelo pode estar errado (e,
        contra a Pinnacle, costuma estar). O registro e o acerto real ao longo das semanas dizem se o valor se confirma.
      </Callout>
      {query.isPending && <Skeleton className="h-72 rounded-xl" />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">Próximas (prévia)</h2>
            {data.previews.length === 0 ? (
              <EmptyState title="Nenhuma combinação agora">
                Nenhum grupo de 2 ou 3 jogos das próximas 24 horas passa nas regras: cada perna com valor pelo modelo e
                a múltipla pagando 10% ou mais acima da odd justa, com os jogos dentro de 3 horas.
              </EmptyState>
            ) : (
              <div className="grid gap-3 lg:grid-cols-3">
                {data.previews.map((c) => (
                  <article key={c.family} className="bg-card flex flex-col gap-3 rounded-xl border p-4">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm font-semibold">{c.name}</h3>
                      <span className="text-muted-foreground rounded-full border px-2 py-0.5 text-[11px]">
                        prévia · registra 70 min antes
                      </span>
                    </div>
                    <Totals c={c} />
                    <Legs legs={c.legs} />
                  </article>
                ))}
              </div>
            )}
          </section>

          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">Avaliação</h2>
            <div className="bg-card overflow-x-auto rounded-xl border">
              <table className="w-full min-w-[40rem] text-sm">
                <thead className="text-muted-foreground text-[11px]">
                  <tr className="border-b text-left">
                    <th className="px-3 py-2 font-medium">Família</th>
                    <th className="px-3 py-2 font-medium">Registradas</th>
                    <th className="px-3 py-2 font-medium">Acerto real</th>
                    <th className="px-3 py-2 font-medium">Modelo · casa</th>
                    <th className="px-3 py-2 font-medium">Odd média</th>
                    <th className="px-3 py-2 font-medium">Lucro · ROI</th>
                  </tr>
                </thead>
                <tbody>
                  {data.evaluation.map((e) => (
                    <tr key={e.family} className="border-b last:border-0">
                      <td className="px-3 py-2">{e.name}</td>
                      <td className="px-3 py-2 tabular-nums">
                        {e.settled}
                        <span className="text-muted-foreground text-xs"> de {e.entries}</span>
                      </td>
                      <td className="px-3 py-2 tabular-nums">
                        {e.hit_rate === null ? "–" : `${pct(e.hit_rate)} (${e.wins})`}
                      </td>
                      <td className="px-3 py-2 tabular-nums">
                        {e.model_prob === null ? "–" : `${pct(e.model_prob)} · ${pct(e.market_prob ?? 0)}`}
                      </td>
                      <td className="px-3 py-2 tabular-nums">{e.avg_odd === null ? "–" : br(e.avg_odd, 2)}</td>
                      <td
                        className={cn(
                          "px-3 py-2 tabular-nums",
                          (e.profit ?? 0) > 0 && "text-primary",
                          (e.profit ?? 0) < 0 && "text-destructive",
                        )}
                      >
                        {e.profit === null
                          ? "–"
                          : `${e.profit >= 0 ? "+" : ""}${br(e.profit, 2)} u · ${br((e.roi ?? 0) * 100, 1)}%`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">Registradas</h2>
            {data.entries.length === 0 ? (
              <EmptyState title="Nenhuma múltipla registrada ainda">
                Cada família registra a sua 70 minutos antes do primeiro apito das pernas.
              </EmptyState>
            ) : (
              <div className="grid gap-3 lg:grid-cols-2">
                {data.entries.map((e) => (
                  <article key={e.id} className="bg-card flex flex-col gap-3 rounded-xl border p-4">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm font-semibold">
                        {e.name} <span className="text-muted-foreground font-normal">· {time(e.first_kickoff)}</span>
                      </h3>
                      <span
                        className={cn(
                          "rounded-full border px-2 py-0.5 text-xs font-semibold",
                          e.profit !== null && e.profit > 0 && "border-primary text-primary",
                          e.profit !== null && e.profit < 0 && "border-destructive text-destructive",
                        )}
                      >
                        {e.void
                          ? "anulada"
                          : e.profit === null
                            ? "aguardando"
                            : `${e.profit > 0 ? "+" : ""}${br(e.profit, 2)} u`}
                      </span>
                    </div>
                    <Totals c={e} />
                    <Legs legs={e.legs} />
                  </article>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
