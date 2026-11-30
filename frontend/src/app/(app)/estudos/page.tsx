"use client";

import { useQuery } from "@tanstack/react-query";
import { FlaskConical, Lock } from "lucide-react";
import Link from "next/link";

import { PathToBank } from "@/components/home/path-to-bank";
import { VerdictCard } from "@/components/home/verdict-card";
import { PageHeader } from "@/components/patterns/page-header";
import type { ProtocolProgress } from "@/components/protocols-card";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Studies = { trials_in_n: number; studies: ProtocolProgress[] };

// Estudos que geram entradas próprias (aparecem na tela Entradas, filtradas pelo estudo).
const WITH_ENTRIES = new Set([
  "line_value_cards_v1",
  "line_value_shots_on_v1",
  "line_value_team_corners_v1",
  "pressure_vs_live_odds_v1",
  "clv_early_pinnacle_v1",
  "slow_book_pinnacle_v1",
]);

const ABOUT = (
  <>
    Cada estudo é uma pergunta registrada antes, com a regra congelada (código do registro) e uma regra de parada. Todo
    estudo soma no N de tentativas, que entra no desconto estatístico: quanto mais coisas se testam, mais fácil achar um
    &quot;acerto&quot; por acaso. O resultado só aparece na regra de parada; antes disso, só o andamento.
  </>
);

export default function StudiesPage() {
  const query = useQuery({
    queryKey: ["observation", "studies"],
    queryFn: () => api<Studies>("/api/observation/studies"),
    refetchInterval: 300_000,
  });
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={FlaskConical}
        title="Estudos"
        summary="O que está em teste, com a regra congelada antes."
        about={ABOUT}
      />
      {query.isPending && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-52 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      <VerdictCard />
      {query.data && <PathToBank studies={query.data.studies} />}
      {query.data && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-muted-foreground flex items-center gap-2 text-sm">
              <Lock className="size-4" aria-hidden="true" />
              Total de cada estudo guardado até a regra de parada; cada entrada mostra o resultado em Entradas.
            </p>
            <span className="font-heading rounded-lg border px-3 py-1.5 text-sm font-semibold">
              N de tentativas: {query.data.trials_in_n}
            </span>
          </div>
          {query.data.studies.length === 0 ? (
            <EmptyState title="Nenhum estudo ainda">A observação no papel ainda não começou.</EmptyState>
          ) : (
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {query.data.studies.map((s) => {
                const pct = s.target ? Math.min(100, (s.done / s.target) * 100) : 0;
                const entriesHref =
                  s.study_key && WITH_ENTRIES.has(s.study_key)
                    ? `/entradas?origem=study&estudo=${s.study_key}&periodo=tudo`
                    : s.key === "observation"
                      ? "/entradas?origem=signal&periodo=tudo"
                      : null;
                return (
                  <article key={s.key} className="bg-card flex flex-col gap-3 rounded-xl border p-4">
                    <div className="flex items-start justify-between gap-2">
                      <h2 className="text-sm leading-snug font-semibold">{s.name}</h2>
                      <span
                        className={cn(
                          "shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                          s.ready ? "border-primary text-primary" : "text-muted-foreground",
                        )}
                      >
                        {s.ready ? "resultado pronto" : "coletando"}
                      </span>
                    </div>
                    {s.hypothesis && (
                      <p className="text-muted-foreground line-clamp-3 text-xs leading-relaxed">{s.hypothesis}</p>
                    )}
                    <div
                      className="bg-muted mt-auto h-2 overflow-hidden rounded-full"
                      role="progressbar"
                      aria-valuenow={s.done}
                      aria-valuemin={0}
                      aria-valuemax={s.target}
                      aria-label={`${s.name}: ${s.done} de ${s.target} ${s.unit}`}
                    >
                      <div className="bg-primary h-full" style={{ width: `${pct}%` }} />
                    </div>
                    <div className="text-muted-foreground flex flex-wrap justify-between gap-x-3 text-xs">
                      <span className="tabular-nums">
                        <span className="text-foreground font-semibold">{s.done}</span> de {s.target} {s.unit}
                      </span>
                      <span>
                        {s.detail}
                        {s.code ? ` · código ${s.code}` : ""}
                      </span>
                    </div>
                    <div className="flex gap-2">
                      {entriesHref && (
                        <Link
                          href={entriesHref}
                          className="hover:bg-muted flex h-9 flex-1 items-center justify-center rounded-lg border text-sm"
                        >
                          Ver entradas
                        </Link>
                      )}
                      <Link
                        href={s.href}
                        className="hover:bg-muted flex h-9 flex-1 items-center justify-center rounded-lg border text-sm"
                      >
                        Regra e registro
                      </Link>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
