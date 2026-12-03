"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Ficha, odd, StatusBadge, when } from "@/components/entries/entry-parts";
import { TeamLogo } from "@/components/explore/parts";
import { LineDetail } from "@/components/lines/line-detail";
import { MatchPanel } from "@/components/live/match-panel";
import { MatchPlayersProps } from "@/components/players/props";
import { MatchContextPanel } from "@/components/match-context";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { MatchStakes } from "@/components/competitions/match-stakes";
import { MatchNews } from "@/components/news/match-news";
import { api } from "@/lib/api";
import type { EntriesResponse } from "@/lib/entries";
import { entryText } from "@/lib/games";
import {
  BOOK_NAMES,
  br,
  type LinesDetail,
  MARKET_INFO,
  type Pick,
  pct,
  pts,
  STATUS_LABEL as MARKET_STATUS,
} from "@/lib/lines";
import { cn } from "@/lib/utils";

type GameMarket = {
  key: string;
  name: string;
  unit: string;
  projection: number;
  league_mean: number;
  book: string | null;
  value_line: Pick | null;
  value_lines: number;
  actual: number | null;
  actual_minute: number | null;
};

type Game = {
  match_id: number;
  league: string;
  league_name: string;
  season: string;
  kickoff: string;
  status: string;
  home: { id: number | null; name: string; api_id: number | null };
  away: { id: number | null; name: string; api_id: number | null };
  home_goals: number | null;
  away_goals: number | null;
  referee: string | null;
  has_live: boolean;
  markets: GameMarket[];
  grid: GridPick[];
  entries: number;
};

type GridPick = {
  market: string;
  market_name: string;
  selection_label: string;
  odd: number;
  model: number;
  market_prob: number;
  edge: number;
  value: boolean;
  value_lines: number;
  book: string | null;
};

const TABS = [
  { key: "resumo", label: "Resumo" },
  { key: "pre", label: "Pré-jogo" },
  { key: "jogadores", label: "Jogadores" },
  { key: "aovivo", label: "Ao vivo" },
  { key: "entradas", label: "Entradas" },
  { key: "noticias", label: "Notícias e contexto" },
] as const;
type Tab = (typeof TABS)[number]["key"];

const STATUS_LABEL: Record<string, string> = {
  scheduled: "Antes do jogo",
  live: "Ao vivo",
  finished: "Encerrado",
  postponed: "Adiado",
  cancelled: "Cancelado",
};

function Summary({ game, go }: { game: Game; go: (tab: Tab, market?: string) => void }) {
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <section className="flex flex-col gap-3">
        <span className="text-muted-foreground text-[11px] font-medium tracking-wider uppercase">
          Linhas do jogo · modelo × casa sem margem
        </span>
        {game.markets.length === 0 ? (
          <EmptyState title="Sem projeção para este jogo">
            Os modelos projetam os jogos dos próximos 7 dias das ligas com histórico (e das copas com times dessas
            ligas).
          </EmptyState>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {game.markets.map((m) => {
              const v = m.value_line;
              return (
                <button
                  key={m.key}
                  type="button"
                  onClick={() => go("pre", m.key)}
                  className={cn(
                    "bg-card hover:border-primary/60 flex flex-col gap-1 rounded-xl border p-4 text-left transition-colors",
                    v?.value && "border-primary/50",
                  )}
                >
                  <span className="text-muted-foreground text-xs">{m.name}</span>
                  <div className="flex items-end justify-between gap-3">
                    <div className="flex flex-col">
                      <span className="text-muted-foreground text-[11px]">Esperado pelo modelo</span>
                      <span className="font-heading text-2xl font-bold tabular-nums">{br(m.projection)}</span>
                    </div>
                    {m.actual !== null && (
                      <div className="flex flex-col items-end">
                        <span className="text-muted-foreground text-[11px]">
                          {game.status === "finished"
                            ? "Aconteceu"
                            : `Até agora${m.actual_minute !== null ? ` (${m.actual_minute}')` : ""}`}
                        </span>
                        <span className="font-heading text-2xl font-bold tabular-nums">{m.actual}</span>
                      </div>
                    )}
                  </div>
                  <span className="text-muted-foreground text-xs">
                    {m.unit} · média da liga {br(m.league_mean)}
                  </span>
                  <span className="mt-1 text-sm">
                    {v
                      ? `${v.side === "over" ? "Mais" : "Menos"} de ${br(v.line)} a ${odd(v.odd)}: ${pct(v.model)} × ${pct(v.market_prob)}`
                      : "sem preço da casa ainda"}
                  </span>
                  <span
                    className={cn(
                      "mt-1 w-fit rounded-full border px-2 py-0.5 text-xs font-semibold",
                      v?.value ? "border-foreground/50 text-foreground" : "text-muted-foreground",
                    )}
                  >
                    {!v ? "sem preço" : v.value ? `acima da folga ${pts(v.edge)}` : "abaixo da folga"}
                    {m.book ? ` · ${BOOK_NAMES[m.book] ?? m.book}` : ""}
                  </span>
                </button>
              );
            })}
          </div>
        )}
        {game.grid.length > 0 && (
          <>
            <span className="text-muted-foreground mt-2 text-[11px] font-medium tracking-wider uppercase">
              Mercados por placar · modelo × casa sem margem
            </span>
            <ul className="bg-card divide-y rounded-xl border">
              {game.grid.map((g) => {
                const status = MARKET_INFO[g.market]?.status;
                return (
                  <li
                    key={g.market}
                    className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-0.5 px-4 py-2.5 text-sm sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1.4fr)_auto]"
                  >
                    <span className="flex flex-col">
                      <span className="font-medium">{g.market_name}</span>
                      {status && <span className="text-muted-foreground text-[11px]">{MARKET_STATUS[status]}</span>}
                    </span>
                    <span className="text-muted-foreground col-span-2 row-start-2 text-xs sm:col-span-1 sm:row-start-auto sm:text-sm">
                      <span className="text-foreground">{g.selection_label}</span> a {odd(g.odd)}: {pct(g.model)} ×{" "}
                      {pct(g.market_prob)}
                    </span>
                    <span
                      className={cn(
                        "w-fit rounded-full border px-2 py-0.5 text-xs font-semibold",
                        g.value ? "border-foreground/50 text-foreground" : "text-muted-foreground",
                      )}
                    >
                      {g.value ? `acima da folga ${pts(g.edge)}` : "abaixo da folga"}
                      {g.book ? ` · ${BOOK_NAMES[g.book] ?? g.book}` : ""}
                    </span>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>
      <aside className="flex flex-col gap-3">
        <button
          type="button"
          onClick={() => go("entradas")}
          className="bg-card hover:border-primary/60 flex flex-col gap-1 rounded-xl border p-4 text-left"
        >
          <span className="text-muted-foreground text-[11px] font-medium tracking-wider uppercase">Entradas</span>
          <span className="font-heading text-xl font-bold">
            {game.entries} {game.entries === 1 ? "entrada" : "entradas"}
          </span>
          <span className="text-muted-foreground text-xs">de estudos, apostas no papel e regras, neste jogo</span>
        </button>
        <button
          type="button"
          onClick={() => go("aovivo")}
          className="bg-card hover:border-primary/60 flex flex-col gap-1 rounded-xl border p-4 text-left"
        >
          <span className="text-muted-foreground text-[11px] font-medium tracking-wider uppercase">Ao vivo</span>
          <span className="text-sm">
            {game.has_live
              ? "Placar, pressão minuto a minuto, estatísticas, eventos, escalação e odds ao vivo."
              : game.status === "scheduled"
                ? "Começa a ser gravado no apito."
                : "Este jogo não foi acompanhado ao vivo."}
          </span>
        </button>
        <div className="bg-card flex flex-col gap-1 rounded-xl border p-4">
          <span className="text-muted-foreground text-[11px] font-medium tracking-wider uppercase">Árbitro</span>
          <span className="text-sm">{game.referee ?? "ainda não anunciado"}</span>
        </div>
      </aside>
    </div>
  );
}

function PreGame({ game, market, liveHref }: { game: Game; market: string; liveHref: string }) {
  const key = game.markets.some((m) => m.key === market) ? market : (game.markets[0]?.key ?? "cards");
  const query = useQuery({
    queryKey: ["lines", key, String(game.match_id)],
    queryFn: () => api<LinesDetail>(`/api/lines/${key}/${game.match_id}`),
    enabled: game.markets.length > 0,
  });
  if (game.markets.length === 0)
    return (
      <EmptyState title="Sem análise pré-jogo">
        Este jogo não tem projeção (fora dos próximos 7 dias ou sem histórico das ligas dos times).
      </EmptyState>
    );
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  return (
    <div className="flex flex-col gap-3">
      {game.status !== "scheduled" && (
        <p className="text-muted-foreground text-sm">
          Esta é a análise de antes do apito: projeção do modelo e preço da casa antes do jogo.
        </p>
      )}
      <LineDetail
        data={query.data}
        inGame
        liveHref={liveHref}
        marketHref={(m) => `/jogo?id=${game.match_id}&aba=pre&m=${m}`}
      />
    </div>
  );
}

function GameEntries({ matchId }: { matchId: number }) {
  const [open, setOpen] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["entries", "match", matchId],
    queryFn: () => api<EntriesResponse>(`/api/entries?match_id=${matchId}`),
    refetchInterval: 120_000,
  });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const rows = query.data.entries;
  if (rows.length === 0)
    return (
      <EmptyState title="Nenhuma entrada neste jogo">
        As entradas de estudo aparecem quando um protocolo decide o jogo, até 70 minutos antes do apito.
      </EmptyState>
    );
  return (
    <ul className="flex flex-col gap-3">
      {rows.map((e) => {
        const active = open === e.id;
        return (
          <li key={e.id} className="bg-card rounded-xl border">
            <button
              type="button"
              aria-expanded={active}
              onClick={() => setOpen(active ? null : e.id)}
              className="flex w-full flex-wrap items-center justify-between gap-3 p-4 text-left"
            >
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-primary text-sm font-semibold">{entryText(e, e.home, e.away)}</span>
                <span className="text-muted-foreground text-xs">
                  {e.study_name ?? e.origin_label}
                  {e.minute !== null ? ` · aos ${e.minute}'` : e.decided_at ? ` · ${when(e.decided_at)}` : ""}
                </span>
              </span>
              <span className="flex items-center gap-3">
                <span className="font-heading text-sm font-semibold tabular-nums">{odd(e.odd)}</span>
                <StatusBadge entry={e} />
              </span>
            </button>
            {active && (
              <div className="border-t p-4">
                <Ficha entry={e} inGame />
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function GamePage() {
  const router = useRouter();
  const params = useSearchParams();
  const id = Number(params.get("id"));
  const market = params.get("m") ?? "";
  const query = useQuery({
    queryKey: ["game", id],
    queryFn: () => api<Game>(`/api/matches/${id}`),
    enabled: Number.isFinite(id) && id > 0,
    refetchInterval: 60_000,
  });
  const game = query.data;
  const raw = params.get("aba");
  const fallback: Tab = game?.status === "live" ? "aovivo" : "resumo";
  const tab: Tab = TABS.some((t) => t.key === raw) ? (raw as Tab) : fallback;
  const go = (next: Tab, m?: string) =>
    router.replace(`/jogo?id=${id}&aba=${next}${m ? `&m=${m}` : market && next === "pre" ? `&m=${market}` : ""}`, {
      scroll: false,
    });

  if (!Number.isFinite(id) || id <= 0) return <ErrorState message="Jogo não informado." />;
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  if (!game) return null;
  const started = game.status === "live" || game.status === "finished";

  return (
    <div className="flex flex-col gap-4">
      <button
        type="button"
        onClick={() => {
          const fromHere = document.referrer.startsWith(window.location.origin) && window.history.length > 1;
          if (fromHere) router.back();
          else router.push("/");
        }}
        className="text-muted-foreground hover:text-foreground flex w-fit items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden="true" /> Voltar
      </button>

      <section className="bg-card flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-4 sm:p-5">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex shrink-0 -space-x-2">
            <TeamLogo apiId={game.home.api_id} name={game.home.name} size={40} />
            <TeamLogo apiId={game.away.api_id} name={game.away.name} size={40} />
          </div>
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="font-heading text-xl font-semibold sm:text-2xl">
              {game.home.name}
              {started && game.home_goals !== null ? (
                <span className="tabular-nums">
                  {" "}
                  {game.home_goals} × {game.away_goals}{" "}
                </span>
              ) : (
                " × "
              )}
              {game.away.name}
            </span>
            <span className="text-muted-foreground text-xs sm:text-sm">
              {game.league_name} · {when(game.kickoff)}
              {game.referee ? ` · árbitro ${game.referee}` : ""}
            </span>
          </div>
        </div>
        <span
          className={cn(
            "rounded-full border px-3 py-1 text-xs font-semibold",
            game.status === "live" ? "border-primary text-primary" : "text-muted-foreground",
          )}
        >
          {STATUS_LABEL[game.status] ?? game.status}
        </span>
      </section>

      <div className="flex gap-1 overflow-x-auto border-b" role="tablist" aria-label="Seções do jogo">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => go(t.key)}
            className={cn(
              "h-11 shrink-0 px-4 text-sm",
              tab === t.key
                ? "text-foreground font-semibold shadow-[inset_0_-2px_0_var(--primary)]"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {t.label}
            {t.key === "entradas" && game.entries > 0 ? ` (${game.entries})` : ""}
          </button>
        ))}
      </div>

      {tab === "resumo" && <Summary game={game} go={go} />}
      {tab === "pre" && <PreGame game={game} market={market} liveHref={`/jogo?id=${id}&aba=aovivo`} />}
      {tab === "aovivo" &&
        (game.has_live ? (
          <MatchPanel matchId={game.match_id} gameLink={false} showMarket />
        ) : (
          <EmptyState title={game.status === "scheduled" ? "O jogo ainda não começou" : "Sem acompanhamento ao vivo"}>
            {game.status === "scheduled"
              ? "O acompanhamento começa no apito: placar, pressão, estatísticas, eventos e odds ao vivo aparecem aqui."
              : "Este jogo não foi gravado ao vivo (fora das competições coletadas ou sem cota no dia)."}
          </EmptyState>
        ))}
      {tab === "jogadores" && <MatchPlayersProps matchId={game.match_id} />}
      {tab === "entradas" && <GameEntries matchId={game.match_id} />}
      {tab === "noticias" && (
        <div className="flex flex-col gap-3">
          <MatchStakes matchId={game.match_id} league={game.league} />
          <section className="flex flex-col gap-2">
            <h3 className="text-sm font-semibold">Quem joga</h3>
            <MatchNews matchId={game.match_id} />
          </section>
          <MatchContextPanel matchId={game.match_id} />
        </div>
      )}
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<LoadingState />}>
      <GamePage />
    </Suspense>
  );
}
