"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ChevronDown, ChevronRight, Layers } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { StatusBadge } from "@/components/entries/entry-parts";
import { TeamLogo } from "@/components/explore/parts";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { ENTRY_GROUPS, entryText, FAMILIES, type Game, gameHref, kickoffTime, type TodayView } from "@/lib/games";
import type { BoardRow, LiveBoard } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Barrinha de pressão de um time, com o nome na própria barra. */
function PressureBar({ name, value, side }: { name: string; value: number; side: "home" | "away" }) {
  return (
    <div className="flex items-center gap-2 text-[11px]">
      <span className="text-muted-foreground w-24 truncate">{name}</span>
      <div className="bg-muted h-1.5 flex-1 overflow-hidden rounded-full">
        <div
          className={cn("h-full rounded-full", side === "home" ? "bg-home" : "bg-away")}
          style={{ width: `${Math.max(2, Math.min(100, value))}%` }}
        />
      </div>
      <span className="w-6 text-right tabular-nums">{Math.round(value)}</span>
    </div>
  );
}

function Score({ game }: { game: Game }) {
  if (game.status === "scheduled") {
    return <span className="text-muted-foreground text-sm tabular-nums">{kickoffTime(game.kickoff)}</span>;
  }
  return (
    <span className="font-heading text-base font-bold tabular-nums">
      {game.home_goals ?? 0} × {game.away_goals ?? 0}
    </span>
  );
}

function GameRow({ game, board, family }: { game: Game; board: BoardRow | undefined; family: string }) {
  const [open, setOpen] = useState(false);
  const shown = family ? game.entries.filter((e) => e.family === family) : game.entries;
  const pending = shown.filter((e) => e.status === "pending").length;
  const settled = shown.filter((e) => e.status === "settled");
  const won = settled.filter((e) => (e.profit ?? 0) > 0).length;
  const groups = ENTRY_GROUPS.map((g) => ({
    ...g,
    short: { journal: "Diário", multiple: "Múltipla", bank: "Banca", study: "Estudos" }[g.key] ?? g.title,
    items: shown.filter((e) => g.kinds.includes(e.kind ?? e.origin)),
  })).filter((g) => g.items.length > 0);
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex items-start gap-3">
        <div className="w-12 shrink-0 pt-0.5 text-center">
          {game.status === "live" ? (
            <span className="text-primary text-sm font-semibold tabular-nums">
              {game.period === "HT" ? "Int" : `${game.minute ?? 0}'`}
            </span>
          ) : game.status === "finished" ? (
            <span className="text-muted-foreground text-xs">Fim</span>
          ) : (
            <span className="text-sm tabular-nums">{kickoffTime(game.kickoff)}</span>
          )}
        </div>
        <Link href={gameHref(game)} className="group flex min-w-0 flex-1 flex-col gap-1">
          <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
            <TeamLogo apiId={game.home_api_id} name={game.home} size={18} />
            <span className="truncate text-sm font-medium group-hover:underline">{game.home}</span>
            <span className="text-muted-foreground text-xs">×</span>
            <TeamLogo apiId={game.away_api_id} name={game.away} size={18} />
            <span className="truncate text-sm font-medium group-hover:underline">{game.away}</span>
          </span>
          <span className="text-muted-foreground text-[11px]">
            {game.league_name}
            {game.neutral ? " · campo neutro" : ""}
          </span>
          {game.status === "live" && board?.pressure_now && (
            <span className="mt-1 flex flex-col gap-0.5">
              <PressureBar name={game.home} value={board.pressure_now[0]} side="home" />
              <PressureBar name={game.away} value={board.pressure_now[1]} side="away" />
            </span>
          )}
        </Link>
        {game.status !== "scheduled" && (
          <div className="shrink-0 pt-0.5">
            <Score game={game} />
          </div>
        )}
      </div>
      {(shown.length > 0 || game.in_multiple) && (
        <div className="ml-12 flex flex-wrap gap-1">
          {shown.length > 0 && (
            <button
              type="button"
              onClick={() => setOpen((v) => !v)}
              aria-expanded={open}
              className="hover:bg-muted flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]"
            >
              {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
              {groups.map((g) => `${g.short} ${g.items.length}`).join(" · ")}
              {settled.length ? ` · ${won}/${settled.length} certas` : pending ? " · aguardando" : ""}
            </button>
          )}
          {game.in_multiple && (
            <span className="text-muted-foreground flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]">
              <Layers className="size-3" aria-hidden="true" /> múltipla
            </span>
          )}
        </div>
      )}
      {open && (
        <div className="ml-12 flex flex-col gap-2">
          {groups.map((g) => (
            <EntryGroup key={g.key} group={g} game={game} />
          ))}
        </div>
      )}
    </li>
  );
}

type Group = (typeof ENTRY_GROUPS)[number] & { short: string; items: Game["entries"] };

/** Um grupo de anotações do jogo; o de estudos começa recolhido (são muitas linhas e não são recomendação). */
function EntryGroup({ group, game }: { group: Group; game: Game }) {
  const [open, setOpen] = useState(group.key !== "study");
  return (
    <section className="bg-muted/40 rounded-lg border">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-start gap-2 px-3 py-2 text-left"
      >
        {open ? (
          <ChevronDown className="mt-0.5 size-3.5 shrink-0" />
        ) : (
          <ChevronRight className="mt-0.5 size-3.5 shrink-0" />
        )}
        <span className="flex min-w-0 flex-col">
          <span className="text-xs font-semibold">
            {group.title} · {group.items.length}
          </span>
          <span className="text-muted-foreground text-[11px] leading-snug">{group.about}</span>
        </span>
      </button>
      {open && (
        <ul className="divide-y border-t">
          {group.items.map((e) => (
            <li key={e.id} className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
              <span className="min-w-0">
                {group.key === "study" && e.study_name && (
                  <span className="text-muted-foreground block text-[11px]">
                    {e.study_name}
                    {e.descriptive ? " · só descritiva" : ""}
                  </span>
                )}
                <span className="font-medium">{entryText(e, game.home, game.away)}</span>
                {e.moment === "live" && e.minute !== null ? (
                  <span className="text-muted-foreground"> · ao vivo {e.minute}&apos;</span>
                ) : null}
              </span>
              <StatusBadge entry={e} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Section({
  title,
  games,
  board,
  family,
}: {
  title: string;
  games: Game[];
  board: Map<number, BoardRow>;
  family: string;
}) {
  if (games.length === 0) return null;
  return (
    <section className="flex flex-col">
      <h3 className="text-muted-foreground pt-2 text-[11px] font-semibold tracking-wider uppercase">
        {title} ({games.length})
      </h3>
      <ul className="divide-y">
        {games.map((g) => (
          <GameRow key={g.match_id} game={g} board={board.get(g.match_id)} family={family} />
        ))}
      </ul>
    </section>
  );
}

/** Peça central do Início: todos os jogos do dia (dia de futebol, 06:00 às 05:59), numa lista só. */
export function TodayGames() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const family = params.get("familia") ?? "";
  const onlyEntries = params.get("com") === "1";
  const [showFinished, setShowFinished] = useState(false);
  const today = useQuery({
    queryKey: ["games", "today"],
    queryFn: () => api<TodayView>("/api/games/today"),
    refetchInterval: 60_000,
    retry: 3,
  });
  const live = useQuery({
    queryKey: ["live-board"],
    queryFn: () => api<LiveBoard>("/api/live/board"),
    refetchInterval: 30_000,
  });
  const board = new Map((live.data?.rows ?? []).map((r) => [r.match_id, r]));

  const set = (next: Record<string, string>) => {
    const q = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) {
      if (v) q.set(k, v);
      else q.delete(k);
    }
    router.replace(`${pathname}?${q.toString()}`, { scroll: false });
  };

  const games = (today.data?.games ?? []).filter((g) => {
    if (!onlyEntries) return true;
    const mine = family ? g.entries.filter((e) => e.family === family) : g.entries;
    return mine.length > 0;
  });
  const byStatus = (s: Game["status"]) => games.filter((g) => g.status === s);
  const finished = byStatus("finished");

  return (
    <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold">
          <CalendarDays className="text-primary size-4" aria-hidden="true" /> Jogos de hoje
        </h2>
        {today.data && (
          <span className="text-muted-foreground text-xs">
            {today.data.games.length} jogos · {today.data.counts.live} ao vivo
          </span>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {[{ key: "", label: "Todas" }, ...FAMILIES].map((f) => (
          <button
            key={f.key || "todas"}
            type="button"
            aria-pressed={family === f.key}
            onClick={() => set({ familia: f.key })}
            className={cn(
              "h-8 rounded-full border px-3 text-xs",
              family === f.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
            )}
          >
            {f.label}
          </button>
        ))}
        <label className="text-muted-foreground ml-auto flex cursor-pointer items-center gap-1.5 text-xs">
          <input
            type="checkbox"
            checked={onlyEntries}
            onChange={(e) => set({ com: e.target.checked ? "1" : "" })}
            className="size-3.5"
          />
          Só com entradas
        </label>
      </div>
      {today.isPending && (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-12" />
          ))}
        </div>
      )}
      {today.isError && <ErrorState message={today.error.message} onRetry={() => today.refetch()} />}
      {today.data && games.length === 0 && (
        <EmptyState title={onlyEntries ? "Nenhum jogo com entradas" : "Nenhum jogo hoje"}>
          {onlyEntries
            ? "As entradas são decididas até 70 minutos antes do apito de cada jogo com preço."
            : "Nenhuma das competições acompanhadas tem jogo neste dia (06:00 às 05:59 de Brasília)."}
        </EmptyState>
      )}
      {today.data && games.length > 0 && (
        <div className="flex flex-col">
          <Section title="● Ao vivo" games={byStatus("live")} board={board} family={family} />
          <Section title="Próximos" games={byStatus("scheduled")} board={board} family={family} />
          {finished.length > 0 && (
            <>
              <button
                type="button"
                onClick={() => setShowFinished((v) => !v)}
                className="text-muted-foreground hover:text-foreground flex items-center gap-1 pt-3 text-left text-[11px] font-semibold tracking-wider uppercase"
              >
                {showFinished ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
                Encerrados hoje ({finished.length})
              </button>
              {showFinished && <Section title="Encerrados" games={finished} board={board} family={family} />}
            </>
          )}
          {byStatus("live").length > 0 && (
            <p className="text-muted-foreground border-t pt-2 text-[11px]">
              Pressão = chances criadas nos últimos 10 minutos (chutes, escanteios, xG), de 0 a 100. Índice próprio em
              teste: descreve o jogo, não é sinal.
            </p>
          )}
        </div>
      )}
      <div className="flex justify-between border-t pt-2 text-xs">
        <Link href="/ao-vivo" className="text-primary hover:underline">
          Ver o ao vivo ›
        </Link>
        <Link href="/entradas?aba=agora" className="text-primary hover:underline">
          Ver todas as entradas ›
        </Link>
      </div>
    </section>
  );
}
