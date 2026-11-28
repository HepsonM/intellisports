"use client";

import { useQuery } from "@tanstack/react-query";
import { BadgePercent } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { TeamLogo } from "@/components/explore/parts";
import { Callout } from "@/components/patterns/callout";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import {
  BOOK_NAMES,
  br,
  GROUPS,
  MARKET_INFO,
  type MarketGroup,
  pct,
  priceTime,
  pts,
  STATUS_LABEL,
  type ValuePick,
} from "@/lib/lines";
import { cn } from "@/lib/utils";

const ABOUT = (
  <>
    Junta os modelos de gols, escanteios, cartões e chutes no gol de todos os jogos da semana e compara cada lado de
    cada linha (mais e menos, handicap, resultado, dupla chance, ambos marcam) com o preço da casa sem a margem. A odd
    justa é 1 dividido pela chance do modelo: quando a casa paga mais que ela, a diferença aparece. Só ganha a etiqueta
    de valor o que passa de +5 pontos com odd entre 1,40 e 5,00. Nenhum destes modelos provou valor contra a odd ainda:
    a prova exige pré-registro e centenas de jogos novos.
    <br />
    <br />
    Cada mercado tem uma situação: &quot;no diário&quot; (o candidato vira entrada simulada do Diário pré-live),
    &quot;em estudo&quot; (já está num estudo pré-registrado, com o resultado guardado) ou &quot;em calibração&quot; (os
    candidatos caem quase todos num lado só, sinal de viés do modelo; fica fora do diário até ser corrigido).
  </>
);

function when(iso: string) {
  return new Date(iso).toLocaleString("pt-BR", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

export default function Page() {
  const [group, setGroup] = useState<MarketGroup | "all">("all");
  const [onlyValue, setOnlyValue] = useState(false);
  const query = useQuery({
    queryKey: ["lines", "value-board"],
    queryFn: () => api<ValuePick[]>("/api/lines/value/board"),
    refetchInterval: 120_000,
  });
  const rows = (query.data ?? []).filter(
    (p) => (group === "all" || MARKET_INFO[p.market]?.group === group) && (!onlyValue || p.value),
  );
  const withValue = (query.data ?? []).filter((p) => p.value).length;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={BadgePercent}
        title="Odds de valor"
        summary="Onde o modelo passa da casa, em todos os jogos da semana."
        about={ABOUT}
      />
      <Callout tone="honest" title="Estudo, não sinal">
        Diferença contra a casa não é lucro garantido: o modelo pode estar errado e a casa sabe coisas que ele não sabe
        (escalação, lesões). Por enquanto, isto serve para medir se as diferenças se confirmam nos jogos.
      </Callout>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Mercado">
          {[{ key: "all" as const, label: "Todos" }, ...GROUPS].map((m) => (
            <button
              key={m.key}
              type="button"
              aria-pressed={group === m.key}
              onClick={() => setGroup(m.key)}
              className={cn(
                "h-10 rounded-lg border px-4 text-sm",
                group === m.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
              )}
            >
              {m.label}
            </button>
          ))}
        </div>
        <label className="flex h-10 cursor-pointer items-center gap-2 rounded-lg border px-3 text-sm">
          <input
            type="checkbox"
            checked={onlyValue}
            onChange={(e) => setOnlyValue(e.target.checked)}
            className="size-4"
          />
          Só com valor ({withValue})
        </label>
      </div>

      {query.isPending && (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-16 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && rows.length === 0 && (
        <EmptyState title={query.data.length === 0 ? "Ainda sem preço da casa" : "Nada neste filtro"}>
          {query.data.length === 0
            ? "Os preços das casas dos jogos das próximas 48 horas são buscados a cada 3 horas, e de novo 1 hora antes do apito."
            : "Nenhuma entrada passa neste filtro agora."}
        </EmptyState>
      )}

      {rows.length > 0 && (
        <div className="flex flex-col gap-2">
          <div className="text-muted-foreground hidden grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_4.5rem_5rem_5.5rem_6rem_6rem] gap-3 px-3 text-[11px] lg:grid">
            <span>Jogo</span>
            <span>Entrada</span>
            <span>Modelo</span>
            <span>Odd justa</span>
            <span>Casa</span>
            <span>Diferença</span>
            <span />
          </div>
          {rows.slice(0, 150).map((p) => (
            <Link
              key={`${p.match_id}-${p.market}-${p.line}-${p.side}`}
              href={`/jogo?id=${p.match_id}&aba=pre${p.projection !== null ? `&m=${p.market}` : ""}`}
              className={cn(
                "bg-card hover:border-primary/60 grid grid-cols-2 gap-x-3 gap-y-2 rounded-xl border p-3 transition-colors lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_4.5rem_5rem_5.5rem_6rem_6rem] lg:items-center",
                p.value && "border-primary/60",
              )}
            >
              <span className="col-span-2 flex min-w-0 items-center gap-2 lg:col-span-1">
                <span className="flex shrink-0 -space-x-1.5">
                  <TeamLogo apiId={p.home_api_id} name={p.home} size={20} />
                  <TeamLogo apiId={p.away_api_id} name={p.away} size={20} />
                </span>
                <span className="flex min-w-0 flex-col">
                  <span className="truncate text-sm font-medium">
                    {p.home} × {p.away}
                  </span>
                  <span className="text-muted-foreground truncate text-xs">
                    {p.league_name} · {when(p.kickoff)}
                  </span>
                </span>
              </span>
              <span className="flex flex-col">
                <span className="text-sm font-semibold">
                  {p.selection_label} {p.unit}
                </span>
                <span className="text-muted-foreground text-xs">
                  {p.projection !== null ? `projeção ${br(p.projection)}` : p.market_name}
                  {MARKET_INFO[p.market] ? ` · ${STATUS_LABEL[MARKET_INFO[p.market].status]}` : ""}
                </span>
              </span>
              <span className="text-sm tabular-nums">
                <span className="text-muted-foreground text-[11px] lg:hidden">Modelo </span>
                {pct(p.model)}
              </span>
              <span className="text-sm tabular-nums">
                <span className="text-muted-foreground text-[11px] lg:hidden">Odd justa </span>
                {p.fair_odd === null ? "–" : br(p.fair_odd, 2)}
              </span>
              <span className="flex flex-col text-sm tabular-nums">
                <span>
                  <span className="text-muted-foreground text-[11px] lg:hidden">Casa </span>
                  {p.odd === null ? "–" : br(p.odd, 2)}
                </span>
                <span className="text-muted-foreground text-[11px]">
                  {BOOK_NAMES[p.book] ?? p.book} · {pct(p.market_prob)} · {priceTime(p.price_at)}
                </span>
              </span>
              <span
                className={cn(
                  "text-sm font-semibold tabular-nums",
                  p.value ? "text-primary" : p.edge > 0 ? "" : "text-muted-foreground",
                )}
              >
                {pts(p.edge)}
              </span>
              <span
                className={cn(
                  "w-fit rounded-full border px-2 py-0.5 text-xs font-semibold",
                  p.value ? "border-primary text-primary" : "text-muted-foreground",
                )}
              >
                {p.value ? "valor" : p.edge > 0 ? "abaixo da folga" : "sem valor"}
              </span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
