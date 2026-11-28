"use client";

import { useQuery } from "@tanstack/react-query";
import { ListChecks } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { Ficha, odd, StatusBadge, when } from "@/components/entries/entry-parts";
import { TeamLogo } from "@/components/explore/parts";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { DATE_PRESETS, type EntriesResponse, ORIGIN_OPTIONS, STATUS_OPTIONS, todayBrasilia } from "@/lib/entries";
import { br, pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

const ABOUT = (
  <>
    Todas as entradas num lugar só, venham de onde vierem: estudos pré-registrados, apostas no papel aprovadas pelo
    Agente de Risco, palpites manuais e as regras de alerta antigas (desligadas em 27/11). Cada uma tem a mesma ficha:
    decisão, preço, por quê, fechamento e resultado. Nos estudos, cada entrada mostra o resultado assim que o jogo
    termina, mas o total do estudo (lucro, acerto, p) só aparece na regra de parada (decisão de 28/11/2026, anotada no
    registro de cada estudo).
  </>
);

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "h-9 shrink-0 rounded-lg border px-3 text-sm",
        active ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
      )}
    >
      {children}
    </button>
  );
}

function EntriesPage() {
  const router = useRouter();
  const params = useSearchParams();
  const origin = params.get("origem") ?? "";
  const status = params.get("situacao") ?? "";
  const study = params.get("estudo") ?? "";
  const from = params.get("de") ?? todayBrasilia(-6);
  const to = params.get("ate") ?? todayBrasilia();
  const all = params.get("periodo") === "tudo";
  const [market, setMarket] = useState("");
  const [selected, setSelected] = useState<string | null>(null);

  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === "") next.delete(k);
      else next.set(k, v);
    }
    router.replace(`/entradas?${next.toString()}`, { scroll: false });
  };

  const query = useQuery({
    queryKey: ["entries", origin, status, study, all ? "tudo" : from, all ? "" : to],
    queryFn: () => {
      const q = new URLSearchParams();
      if (origin) q.set("origin", origin);
      if (status) q.set("status", status);
      if (study) q.set("study", study);
      if (!all) {
        q.set("date_from", from);
        q.set("date_to", to);
      }
      return api<EntriesResponse>(`/api/entries?${q.toString()}`);
    },
    refetchInterval: 120_000,
  });
  const markets = useMemo(() => {
    const seen = new Map<string, string>();
    for (const e of query.data?.entries ?? []) if (e.market) seen.set(e.market, e.market_label);
    return [...seen.entries()];
  }, [query.data]);
  const rows = (query.data?.entries ?? []).filter((e) => !market || e.market === market);
  const current = rows.find((e) => e.id === selected) ?? null;
  const preset = all
    ? "tudo"
    : DATE_PRESETS.find((p) => {
        const r = p.range();
        return r && r[0] === from && r[1] === to;
      })?.key;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={ListChecks}
        title="Entradas"
        summary="Tudo o que foi feito, de qualquer origem, num lugar só."
        about={ABOUT}
      />

      {query.data && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {(["study", "signal", "manual", "rule"] as const).map((k) => {
            const s = query.data.summary[k];
            return (
              <div key={k} className="bg-card flex flex-col gap-0.5 rounded-xl border p-3">
                <span className="text-muted-foreground text-[11px] font-medium tracking-wider uppercase">
                  {s.label}
                </span>
                <span
                  className={cn(
                    "font-heading text-xl font-bold tabular-nums",
                    s.profit !== null && s.profit < 0 && "text-down",
                    s.profit !== null && s.profit > 0 && "text-up",
                  )}
                >
                  {s.profit !== null ? `${s.profit > 0 ? "+" : ""}${br(s.profit, 2)} u` : `${s.entries} entradas`}
                </span>
                <span className="text-muted-foreground text-xs">
                  {s.hidden > 0
                    ? `${s.entries} entradas · total guardado até a regra de parada`
                    : s.profit !== null
                      ? `${s.settled} liquidadas · acerto ${pct(s.hit_rate ?? 0)}`
                      : "nenhuma no período"}
                </span>
              </div>
            );
          })}
        </div>
      )}

      <div className="flex flex-col gap-2">
        {study && (
          <button
            type="button"
            onClick={() => set({ estudo: null })}
            className="border-primary bg-primary/10 flex h-9 w-fit items-center gap-2 rounded-lg border px-3 text-sm"
          >
            Só o estudo: {rows[0]?.study_name ?? study} <span aria-hidden="true">✕</span>
            <span className="sr-only">(tirar o filtro)</span>
          </button>
        )}
        <div className="flex gap-2 overflow-x-auto pb-1" role="group" aria-label="Origem">
          {ORIGIN_OPTIONS.map((o) => (
            <Chip key={o.key} active={origin === o.key} onClick={() => set({ origem: o.key })}>
              {o.label}
            </Chip>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-2 overflow-x-auto pb-1" role="group" aria-label="Período">
            {DATE_PRESETS.map((p) => (
              <Chip
                key={p.key}
                active={preset === p.key}
                onClick={() => {
                  const r = p.range();
                  set(r ? { de: r[0], ate: r[1], periodo: null } : { de: null, ate: null, periodo: "tudo" });
                }}
              >
                {p.label}
              </Chip>
            ))}
          </div>
          <label className="flex h-9 items-center gap-2 rounded-lg border px-2 text-sm">
            <span className="text-muted-foreground">de</span>
            <input
              type="date"
              value={all ? "" : from}
              onChange={(e) => set({ de: e.target.value, periodo: null })}
              className="bg-transparent text-sm"
              aria-label="Data inicial"
            />
          </label>
          <label className="flex h-9 items-center gap-2 rounded-lg border px-2 text-sm">
            <span className="text-muted-foreground">até</span>
            <input
              type="date"
              value={all ? "" : to}
              onChange={(e) => set({ ate: e.target.value, periodo: null })}
              className="bg-transparent text-sm"
              aria-label="Data final"
            />
          </label>
          <label className="flex h-9 items-center gap-2 rounded-lg border px-2 text-sm">
            <span className="text-muted-foreground">Situação</span>
            <select
              value={status}
              onChange={(e) => set({ situacao: e.target.value })}
              className="bg-card text-sm"
              aria-label="Situação"
            >
              {STATUS_OPTIONS.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex h-9 items-center gap-2 rounded-lg border px-2 text-sm">
            <span className="text-muted-foreground">Mercado</span>
            <select
              value={market}
              onChange={(e) => setMarket(e.target.value)}
              className="bg-card max-w-[12rem] text-sm"
              aria-label="Mercado"
            >
              <option value="">Todos</option>
              {markets.map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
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
        <EmptyState title="Nenhuma entrada neste recorte">
          Troque o período ou a origem. As entradas de estudo aparecem quando o protocolo decide um jogo, até 70 minutos
          antes do apito.
        </EmptyState>
      )}

      {rows.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
          <div className="bg-card overflow-hidden rounded-2xl border">
            <div className="text-muted-foreground hidden grid-cols-[minmax(0,2fr)_minmax(0,1.1fr)_minmax(0,1.1fr)_4rem_minmax(0,0.9fr)_8.5rem] gap-3 border-b px-4 py-2 text-[11px] lg:grid">
              <span>Jogo</span>
              <span>Origem</span>
              <span>Entrada</span>
              <span>Odd</span>
              <span>Modelo × casa</span>
              <span>Situação</span>
            </div>
            <ul>
              {rows.map((e) => {
                const active = e.id === selected;
                return (
                  <li key={e.id} className="border-b last:border-b-0">
                    <button
                      type="button"
                      onClick={() => setSelected(active ? null : e.id)}
                      aria-expanded={active}
                      className={cn(
                        "grid w-full grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1 px-4 py-3 text-left lg:grid-cols-[minmax(0,2fr)_minmax(0,1.1fr)_minmax(0,1.1fr)_4rem_minmax(0,0.9fr)_8.5rem] lg:items-center",
                        active ? "bg-primary/10 shadow-[inset_3px_0_0_var(--primary)]" : "hover:bg-muted/50",
                      )}
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <span className="flex shrink-0 -space-x-1.5">
                          <TeamLogo apiId={e.home_api_id} name={e.home} size={18} />
                          <TeamLogo apiId={e.away_api_id} name={e.away} size={18} />
                        </span>
                        <span className="flex min-w-0 flex-col">
                          <span className="truncate text-sm font-semibold">
                            {e.home} × {e.away}
                          </span>
                          <span className="text-muted-foreground truncate text-xs">
                            {e.league_name} · {when(e.kickoff)}
                            {e.minute !== null ? ` · ${e.minute}'` : ""}
                          </span>
                        </span>
                      </span>
                      <span className="font-heading text-right text-sm font-semibold tabular-nums lg:order-none lg:hidden">
                        {odd(e.odd)}
                      </span>
                      <span className="text-muted-foreground line-clamp-2 text-xs lg:text-sm lg:text-inherit">
                        {e.study_name ?? e.origin_label}
                      </span>
                      <span className="text-primary col-span-2 truncate text-sm font-semibold lg:col-span-1 lg:font-normal lg:text-inherit">
                        {e.selection_label}
                        <span className="text-muted-foreground lg:hidden"> · {e.market_label}</span>
                      </span>
                      <span className="font-heading hidden text-sm font-semibold tabular-nums lg:block">
                        {odd(e.odd)}
                      </span>
                      <span className="text-muted-foreground hidden text-sm lg:block">
                        {e.model_prob !== null && e.market_prob !== null
                          ? `${pct(e.model_prob)} × ${pct(e.market_prob)}`
                          : e.market_prob !== null
                            ? `– × ${pct(e.market_prob)}`
                            : "–"}
                      </span>
                      <span className="col-span-2 lg:col-span-1">
                        <StatusBadge entry={e} />
                      </span>
                    </button>
                    {active && (
                      <div className="border-t p-4 lg:hidden">
                        <Ficha entry={e} onClose={() => setSelected(null)} />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
          <aside className="bg-card hidden h-fit rounded-2xl border p-4 lg:sticky lg:top-4 lg:block">
            {current ? (
              <Ficha entry={current} />
            ) : (
              <p className="text-muted-foreground text-sm">Clique numa entrada para ver a ficha completa.</p>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<LoadingState />}>
      <EntriesPage />
    </Suspense>
  );
}
