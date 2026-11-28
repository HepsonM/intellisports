"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Medal, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Callout } from "@/components/patterns/callout";
import { PageHeader } from "@/components/patterns/page-header";
import { ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { br, pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

type Strategy = {
  key: string;
  position: number;
  label: string;
  kind: string;
  kind_label: string;
  family: string | null;
  family_label: string;
  href: string;
  note: string | null;
  entries: number;
  wins: number;
  losses: number;
  hit_rate: number | null;
  implied: number | null;
  avg_odd: number | null;
  profit_units: number;
  bankroll: number;
  roi: number | null;
  roi_ci: [number, number] | null;
  max_drawdown: number;
  clv: number | null;
  clv_entries: number;
  confidence: "empty" | "small" | "luck" | "positive" | "negative";
  confidence_label: string;
};

type Season = { id: number; started_at: string; note: string | null };

type Ranking = {
  season: Season & { ended_at: string | null; current: boolean };
  all_time: boolean;
  seasons: Season[];
  initial: number;
  stake: number;
  strategies: Strategy[];
};

const ABOUT = (
  <>
    Cada estratégia tem a sua banca de R$ 1.000 fictícios e aposta R$ 10 (1% da banca inicial) em cada entrada. O saldo
    é a soma das entradas já liquidadas desde o início da temporada: estudos, o Diário de cada família de mercado e as
    Múltiplas de cada família. &quot;Zerar&quot; abre uma temporada nova; a anterior não é apagada.
    <br />
    <br />
    Com tantas estratégias disputando, alguma sempre lidera por sorte no começo. Por isso cada uma traz a margem de erro
    do retorno e um rótulo de confiança. Liderar o ranking não gera sinal: só um estudo que passa no critério registrado
    leva entradas para a banca principal.
  </>
);

const CONFIDENCE_CLASS: Record<Strategy["confidence"], string> = {
  empty: "text-muted-foreground",
  small: "text-muted-foreground",
  luck: "text-muted-foreground",
  positive: "border-primary text-primary",
  negative: "border-destructive text-destructive",
};

const money = (x: number) => x.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const signedPct = (x: number) => `${x >= 0 ? "+" : "−"}${br(Math.abs(x) * 100, 1)}%`;

function when(iso: string) {
  return new Date(iso).toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

export default function Page() {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  // "atual", o id de uma temporada anterior, ou "tudo" (histórico completo, todas as temporadas somadas).
  const [view, setView] = useState<string>("atual");
  const path =
    view === "tudo"
      ? "/api/strategies?all_time=true"
      : view === "atual"
        ? "/api/strategies"
        : `/api/strategies?season=${view}`;
  const query = useQuery({
    queryKey: ["strategies", view],
    queryFn: () => api<Ranking>(path),
    refetchInterval: 120_000,
  });
  const reset = useMutation({
    mutationFn: () => api<Ranking>("/api/strategies/season", { method: "POST", body: {} }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["strategies"] });
      setView("atual");
      setConfirming(false);
    },
  });
  const data = query.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Medal}
        title="Ranking das estratégias"
        summary="Uma banca fictícia para cada estratégia: qual está ganhando, e com quanta confiança."
        about={ABOUT}
      />
      <Callout tone="honest" title="Liderar não é provar">
        Com poucas entradas, o primeiro lugar quase sempre é sorte. Olhe a margem de erro e a confiança: só conta o que
        continua positivo depois de muitas entradas, e de preferência com CLV positivo.
      </Callout>
      {query.isPending && <Skeleton className="h-96 rounded-xl" />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Temporada">
            {[
              { key: "atual", label: "Temporada atual" },
              ...data.seasons
                .slice(0, -1)
                .map((x) => ({ key: String(x.id), label: `Temporada ${x.id} (${when(x.started_at).slice(0, 5)})` })),
              { key: "tudo", label: "Histórico completo" },
            ].map((o) => (
              <button
                key={o.key}
                type="button"
                aria-pressed={view === o.key}
                onClick={() => setView(o.key)}
                className={cn(
                  "h-9 rounded-lg border px-3 text-sm",
                  view === o.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
                )}
              >
                {o.label}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-muted-foreground text-sm">
              {data.all_time
                ? "Histórico completo: todas as temporadas somadas"
                : `Temporada ${data.season.id} · desde ${when(data.season.started_at)}${data.season.ended_at ? ` até ${when(data.season.ended_at)}` : ""}`}{" "}
              · aposta fixa de {money(data.stake)} por entrada · zerar não apaga nenhuma entrada (green ou red)
            </p>
            {!data.season.current || data.all_time ? null : confirming ? (
              <div className="flex items-center gap-2 text-sm">
                <span>Começar uma temporada nova? A atual fica guardada.</span>
                <button
                  type="button"
                  onClick={() => reset.mutate()}
                  disabled={reset.isPending}
                  className="border-primary text-primary h-9 rounded-lg border px-3 font-semibold"
                >
                  Sim, zerar
                </button>
                <button type="button" onClick={() => setConfirming(false)} className="h-9 rounded-lg border px-3">
                  Cancelar
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirming(true)}
                className="hover:bg-muted flex h-9 items-center gap-2 rounded-lg border px-3 text-sm"
              >
                <RotateCcw className="size-4" aria-hidden="true" /> Zerar (nova temporada)
              </button>
            )}
          </div>
          <div className="flex flex-col gap-2">
            {data.strategies.map((s) => (
              <article key={s.key} className="bg-card flex flex-col gap-2 rounded-xl border p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-start gap-3">
                    <span className="font-heading text-muted-foreground w-6 text-lg font-bold tabular-nums">
                      {s.position}
                    </span>
                    <div className="flex flex-col">
                      <span className="font-semibold">{s.label}</span>
                      <span className="text-muted-foreground text-xs">
                        {s.kind_label} · {s.family_label}
                      </span>
                    </div>
                  </div>
                  <div className="flex flex-col items-end">
                    <span
                      className={cn(
                        "font-heading text-xl font-bold tabular-nums",
                        s.bankroll > data.initial && "text-primary",
                        s.bankroll < data.initial && "text-destructive",
                      )}
                    >
                      {money(s.bankroll)}
                    </span>
                    <span className="text-muted-foreground text-xs tabular-nums">
                      {s.profit_units >= 0 ? "+" : ""}
                      {br(s.profit_units, 2)} unidades
                    </span>
                  </div>
                </div>
                <div className="text-muted-foreground grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-5">
                  <span>
                    <span className="text-foreground font-medium tabular-nums">{s.entries}</span> entradas
                    {s.entries ? ` (${s.wins} certas)` : ""}
                  </span>
                  <span>
                    Retorno{" "}
                    <span className="text-foreground font-medium tabular-nums">
                      {s.roi === null ? "–" : signedPct(s.roi)}
                    </span>
                    {s.roi_ci ? ` (${signedPct(s.roi_ci[0])} a ${signedPct(s.roi_ci[1])})` : ""}
                  </span>
                  <span>
                    Acerto{" "}
                    <span className="text-foreground font-medium tabular-nums">
                      {s.hit_rate === null ? "–" : pct(s.hit_rate)}
                    </span>
                    {s.implied !== null ? ` · casa dava ${pct(s.implied)}` : ""}
                  </span>
                  <span>
                    CLV{" "}
                    <span className="text-foreground font-medium tabular-nums">
                      {s.clv === null ? "–" : signedPct(s.clv)}
                    </span>
                  </span>
                  <span>
                    Maior queda <span className="text-foreground font-medium tabular-nums">{pct(s.max_drawdown)}</span>
                  </span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className={cn("rounded-full border px-2 py-0.5 text-xs", CONFIDENCE_CLASS[s.confidence])}>
                    {s.confidence_label}
                  </span>
                  <Link href={s.href} className="text-primary text-xs hover:underline">
                    Ver as entradas ›
                  </Link>
                </div>
                {s.note && <p className="text-muted-foreground text-xs">⚠ {s.note}</p>}
              </article>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
