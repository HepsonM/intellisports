"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ChartColumnBig } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { LineDetail } from "@/components/lines/line-detail";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { br, type LinesDetail, type LinesSummary, type MarketKey, MARKETS, pct, pts } from "@/lib/lines";
import { cn } from "@/lib/utils";

const ABOUT = (
  <>
    Para cada jogo dos próximos 7 dias, um modelo por mercado estima quantos eventos saem, só com jogos anteriores.
    Cartões (amarelo vale 1, vermelho vale 2, como as casas contam): times, faltas, árbitro e confronto direto.
    Escanteios e chutes no gol: times, chutes feitos e sofridos e confronto direto. A taxa de acerto do passado aparece
    sempre ao lado do preço da casa: valor só existe quando o modelo passa do mercado sem margem por pelo menos 5
    pontos. O modelo ainda não provou valor contra a odd; é estudo, não sinal.
  </>
);

function dayLabel(iso: string) {
  return new Date(iso).toLocaleDateString("pt-BR", {
    weekday: "long",
    day: "2-digit",
    month: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

function hour(iso: string) {
  return new Date(iso).toLocaleTimeString("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

function MarketTabs({ market }: { market: MarketKey }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Mercado">
      {MARKETS.map((m) => (
        <Link
          key={m.key}
          href={`/linhas?m=${m.key}`}
          aria-current={m.key === market ? "page" : undefined}
          className={cn(
            "flex h-10 items-center rounded-lg border px-4 text-sm",
            m.key === market ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
          )}
        >
          {m.label}
        </Link>
      ))}
    </div>
  );
}

function LinesList({ market }: { market: MarketKey }) {
  const unit = MARKETS.find((m) => m.key === market)?.unit ?? "";
  const query = useQuery({
    queryKey: ["lines", market],
    queryFn: () => api<LinesSummary[]>(`/api/lines/${market}`),
    refetchInterval: 120_000,
  });
  const days = new Map<string, LinesSummary[]>();
  for (const g of query.data ?? []) {
    const key = dayLabel(g.kickoff);
    days.set(key, [...(days.get(key) ?? []), g]);
  }
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={ChartColumnBig}
        title="Linhas"
        summary="Projeção do modelo × preço da casa, por mercado."
        about={ABOUT}
      />
      <MarketTabs market={market} />
      {query.isPending && (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-16 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && query.data.length === 0 && (
        <EmptyState title="Nenhum jogo projetado">
          A projeção roda a cada 6 horas para os jogos dos próximos 7 dias das ligas com histórico de cartões.
        </EmptyState>
      )}
      {[...days.entries()].map(([day, games]) => (
        <section key={day} className="flex flex-col gap-2">
          <h2 className="text-muted-foreground text-xs font-semibold tracking-wider uppercase">{day}</h2>
          {games.map((g) => {
            const main = g.main_line;
            const best = g.value_line;
            return (
              <Link
                key={g.match_id}
                href={`/jogo?id=${g.match_id}&aba=pre&m=${market}`}
                className="bg-card hover:border-primary/60 grid grid-cols-[3rem_minmax(0,1fr)_auto] items-center gap-3 rounded-xl border p-3 transition-colors sm:grid-cols-[3rem_minmax(0,1fr)_7rem_10rem_11rem]"
              >
                <span className="text-muted-foreground text-sm tabular-nums">{hour(g.kickoff)}</span>
                <span className="flex min-w-0 flex-col">
                  <span className="flex min-w-0 items-center gap-2 font-medium">
                    <span className="truncate">
                      {g.home} × {g.away}
                    </span>
                  </span>
                  <span className="text-muted-foreground truncate text-xs">
                    {g.league_name}
                    {g.referee ? ` · ${g.referee}` : ""}
                  </span>
                </span>
                <span className="flex flex-col items-end sm:items-start">
                  <span className="font-heading text-lg font-bold tabular-nums">{br(g.projection)}</span>
                  <span className="text-muted-foreground text-[11px]">
                    {unit} · liga {br(g.league_mean)}
                  </span>
                </span>
                <span className="text-muted-foreground hidden text-xs sm:block">
                  {main
                    ? `+${br(main.line)}: modelo ${pct(main.model)} × casa ${pct(main.fair ?? 0)}`
                    : "sem preço ainda"}
                </span>
                <span
                  className={cn(
                    "hidden justify-self-end rounded-full border px-2 py-0.5 text-xs font-semibold sm:inline",
                    g.value_lines > 0 ? "border-primary text-primary" : "text-muted-foreground",
                  )}
                >
                  {!best
                    ? "sem preço"
                    : g.value_lines > 0
                      ? `valor ${best.side === "over" ? "mais" : "menos"} ${br(best.line)} ${pts(best.edge)}`
                      : "sem valor"}
                </span>
              </Link>
            );
          })}
        </section>
      ))}
    </div>
  );
}

function Detail({ id, market }: { id: string; market: MarketKey }) {
  const query = useQuery({
    queryKey: ["lines", market, id],
    queryFn: () => api<LinesDetail>(`/api/lines/${market}/${id}`),
    refetchInterval: 120_000,
  });
  return (
    <div className="flex flex-col gap-4">
      <Link
        href={`/linhas?m=${market}`}
        className="text-muted-foreground hover:text-foreground flex w-fit items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden="true" /> Todos os jogos
      </Link>
      {query.isPending && <LoadingState />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && <LineDetail data={query.data} />}
    </div>
  );
}

function LinesPage() {
  const params = useSearchParams();
  const id = params.get("id");
  const market: MarketKey = MARKETS.find((m) => m.key === params.get("m"))?.key ?? "cards";
  return id ? <Detail id={id} market={market} /> : <LinesList market={market} />;
}

export default function Page() {
  return (
    <Suspense fallback={<LoadingState />}>
      <LinesPage />
    </Suspense>
  );
}
