"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ChevronDown, ChevronRight, Layers, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { StatusBadge } from "@/components/entries/entry-parts";
import { TeamLogo } from "@/components/explore/parts";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { ENTRY_GROUPS, entryText, type Game, gameHref, kickoffTime, type TodayView } from "@/lib/games";
import type { BoardRow, LiveBoard } from "@/lib/types";
import { cn } from "@/lib/utils";

const pct = (x: number) => `${Math.round(x * 100)}%`;
const OPEN_WINDOW_MS = 2 * 60 * 60 * 1000; // campeonatos com jogo nas próximas 2 h abrem sozinhos

/** Uma frase sobre quem cria mais nos últimos 10 minutos (índice de pressão em teste, 0 a 100), sem números. */
export function pressurePhrase(game: Pick<Game, "home" | "away">, now: [number, number] | null | undefined) {
  if (!now) return null;
  const [h, a] = now;
  if (Math.max(h, a) < 15) return "pouca coisa acontecendo";
  const diff = Math.abs(h - a);
  const team = h > a ? game.home : game.away;
  if (diff >= 35) return `${team} domina`;
  if (diff >= 15) return `${team} cria mais`;
  return "jogo equilibrado";
}

/** A leitura do jogo em uma linha: só probabilidades (mercado sem margem; ao vivo, o modelo v2), nunca odd de casa. */
function Reading({ game, board }: { game: Game; board: BoardRow | undefined }) {
  const m = game.insight?.market;
  if (game.status === "finished") {
    const r = game.insight?.result;
    const p = game.insight?.result_prob;
    if (!m || !r || p === null || p === undefined) return null;
    const what = r === "draw" ? "o empate" : `a vitória do ${r === "home" ? game.home : game.away}`;
    return (
      <span className="text-muted-foreground text-xs">
        Antes do jogo, o mercado dava {pct(p)} para {what}.
      </span>
    );
  }
  if (game.status === "live") {
    const l = game.insight?.live;
    const phrase = pressurePhrase(game, board?.pressure_now);
    return (
      <span className="text-muted-foreground text-xs">
        {l && (
          <>
            Agora: {game.home} {pct(l.home)} · empate {pct(l.draw)} · {game.away} {pct(l.away)}
          </>
        )}
        {l && phrase ? " · " : ""}
        {phrase && <span className="text-foreground">{phrase}</span>}
        {phrase ? " (últimos 10 min)" : ""}
      </span>
    );
  }
  if (!m) return <span className="text-muted-foreground text-xs">Sem odds do mercado ainda.</span>;
  return (
    <span className="text-muted-foreground text-xs">
      Mercado: {game.home} {pct(m.home)} · empate {pct(m.draw)} · {game.away} {pct(m.away)}
    </span>
  );
}

type Group = (typeof ENTRY_GROUPS)[number] & { items: Game["entries"] };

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
              </span>
              <StatusBadge entry={e} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function GameRow({ game, board, showLeague }: { game: Game; board: BoardRow | undefined; showLeague: boolean }) {
  const [open, setOpen] = useState(false);
  const groups = ENTRY_GROUPS.map((g) => ({
    ...g,
    items: game.entries.filter((e) => g.kinds.includes(e.kind ?? e.origin)),
  })).filter((g) => g.items.length > 0);
  const count = game.entries.length;
  const finished = game.status === "finished";
  return (
    <li className={cn("flex flex-col gap-1.5 py-2.5", finished && "opacity-70")}>
      <div className="flex items-start gap-3">
        <div className="w-12 shrink-0 pt-0.5 text-center">
          {game.status === "live" ? (
            <span className="text-primary text-sm font-semibold tabular-nums">
              {game.period === "HT" ? "Int" : `${game.minute ?? 0}'`}
            </span>
          ) : finished ? (
            <span className="text-muted-foreground text-xs">Fim</span>
          ) : (
            <span className="text-sm tabular-nums">{kickoffTime(game.kickoff)}</span>
          )}
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <Link href={gameHref(game)} className="group flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
            <TeamLogo apiId={game.home_api_id} name={game.home} size={18} />
            <span className="truncate text-sm font-medium group-hover:underline">{game.home}</span>
            {game.status === "scheduled" ? (
              <span className="text-muted-foreground text-xs">×</span>
            ) : (
              <span className="font-heading text-sm font-bold tabular-nums">
                {game.home_goals ?? 0} × {game.away_goals ?? 0}
              </span>
            )}
            <TeamLogo apiId={game.away_api_id} name={game.away} size={18} />
            <span className="truncate text-sm font-medium group-hover:underline">{game.away}</span>
            {showLeague && <span className="text-muted-foreground text-[11px]">· {game.league_name}</span>}
          </Link>
          <Reading game={game} board={board} />
        </div>
        {(count > 0 || game.in_multiple) && (
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            className="hover:bg-muted flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]"
          >
            {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
            {count} anotaç{count === 1 ? "ão" : "ões"}
            {game.in_multiple && <Layers className="size-3" aria-label="em múltipla" />}
          </button>
        )}
      </div>
      {open && (
        <div className="ml-12 flex flex-col gap-2">
          {groups.map((g) => (
            <EntryGroup key={g.key} group={g} game={game} />
          ))}
          <Link href={gameHref(game)} className="text-primary text-xs hover:underline">
            Abrir o jogo ›
          </Link>
        </div>
      )}
    </li>
  );
}

const STATUS_TABS = [
  { key: "", label: "Todos" },
  { key: "live", label: "Ao vivo" },
  { key: "scheduled", label: "Por vir" },
  { key: "finished", label: "Encerrados" },
] as const;

const byKickoff = (a: Game, b: Game) => new Date(a.kickoff).getTime() - new Date(b.kickoff).getTime();
const STATUS_ORDER = { live: 0, scheduled: 1, finished: 2 } as const;

function LeagueGroup({
  name,
  games,
  board,
  defaultOpen,
}: {
  name: string;
  games: Game[];
  board: Map<number, BoardRow>;
  defaultOpen: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const n = (s: Game["status"]) => games.filter((g) => g.status === s).length;
  const parts = [
    n("live") ? `${n("live")} ao vivo` : "",
    n("scheduled") ? `${n("scheduled")} por vir` : "",
    n("finished") ? `${n("finished")} encerrado${n("finished") > 1 ? "s" : ""}` : "",
  ].filter(Boolean);
  return (
    <section className="border-b last:border-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="hover:bg-muted/40 flex w-full items-center gap-2 py-2.5 text-left"
      >
        {open ? <ChevronDown className="size-4 shrink-0" /> : <ChevronRight className="size-4 shrink-0" />}
        <span className="text-sm font-semibold">{name}</span>
        <span className="text-muted-foreground text-xs">{parts.join(" · ")}</span>
        {n("live") > 0 && <span className="bg-primary ml-1 size-2 rounded-full" aria-hidden="true" />}
      </button>
      {open && (
        <ul className="divide-y pb-2">
          {[...games]
            .sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status] || byKickoff(a, b))
            .map((g) => (
              <GameRow key={g.match_id} game={g} board={board.get(g.match_id)} showLeague={false} />
            ))}
        </ul>
      )}
    </section>
  );
}

const plain = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** Peça central da Hoje: todos os jogos do dia (06:00 às 05:59 de Brasília), por campeonato ou por horário. */
export function TodayGames() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const status = params.get("status") ?? "";
  const order = params.get("ordem") === "horario" ? "horario" : "campeonato";
  const onlyNotes = params.get("com") === "1";
  const [query, setQuery] = useState("");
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

  const all = today.data?.games ?? [];
  const needle = plain(query).trim();
  const games = all.filter(
    (g) =>
      (!status || g.status === status) &&
      (!onlyNotes || g.entries.length > 0 || g.in_multiple) &&
      (!needle || plain(`${g.home} ${g.away} ${g.league_name} ${g.league_country}`).includes(needle)),
  );
  const count = (s: string) => all.filter((g) => !s || g.status === s).length;

  const leagues = new Map<string, Game[]>();
  for (const g of games) leagues.set(g.league, [...(leagues.get(g.league) ?? []), g]);
  const soon = today.dataUpdatedAt + OPEN_WINDOW_MS; // hora da última atualização (o render fica puro)
  const groups = [...leagues.values()]
    .map((list) => ({
      key: list[0].league,
      name: `${list[0].league_name}${list[0].league_country ? ` (${list[0].league_country})` : ""}`,
      list,
      live: list.some((g) => g.status === "live"),
      soon: list.some((g) => g.status === "scheduled" && new Date(g.kickoff).getTime() <= soon),
      onlyFinished: list.every((g) => g.status === "finished"),
      order: list[0].league_order,
    }))
    .sort(
      (a, b) =>
        Number(b.live) - Number(a.live) ||
        Number(a.onlyFinished) - Number(b.onlyFinished) ||
        a.order - b.order ||
        a.name.localeCompare(b.name),
    );

  return (
    <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold">
          <CalendarDays className="text-primary size-4" aria-hidden="true" /> Jogos de hoje
        </h2>
        <div className="flex rounded-lg border p-0.5 text-xs" role="group" aria-label="Organizar">
          {(
            [
              ["campeonato", "Por campeonato"],
              ["horario", "Por horário"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={order === key}
              onClick={() => set({ ordem: key === "horario" ? "horario" : "" })}
              className={cn("rounded-md px-2.5 py-1", order === key ? "bg-muted font-semibold" : "hover:bg-muted/60")}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1.5">
          {STATUS_TABS.map((t) => (
            <button
              key={t.key || "todos"}
              type="button"
              aria-pressed={status === t.key}
              onClick={() => set({ status: t.key })}
              className={cn(
                "h-8 rounded-full border px-3 text-xs",
                status === t.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
              )}
            >
              {t.label} {today.data ? count(t.key) : ""}
            </button>
          ))}
        </div>
        <label className="relative min-w-48 flex-1">
          <Search
            className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2"
            aria-hidden="true"
          />
          <span className="sr-only">Buscar time ou campeonato</span>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Buscar time ou campeonato"
            className="bg-background h-8 w-full rounded-lg border pr-2 pl-8 text-xs"
          />
        </label>
        <label className="text-muted-foreground flex cursor-pointer items-center gap-1.5 text-xs">
          <input
            type="checkbox"
            checked={onlyNotes}
            onChange={(e) => set({ com: e.target.checked ? "1" : "" })}
            className="size-3.5"
          />
          Só com anotações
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
        <EmptyState title={all.length ? "Nenhum jogo com esse filtro" : "Nenhum jogo hoje"}>
          {all.length
            ? needle
              ? `Nenhum jogo com "${query}".`
              : 'Troque a situação ou desmarque "Só com anotações".'
            : "Nenhuma das competições acompanhadas tem jogo neste dia (06:00 às 05:59 de Brasília)."}
        </EmptyState>
      )}
      {today.data && games.length > 0 && order === "campeonato" && (
        <div className="flex flex-col">
          {groups.map((g) => (
            <LeagueGroup
              key={`${g.key}-${needle ? "q" : ""}`}
              name={g.name}
              games={g.list}
              board={board}
              defaultOpen={Boolean(needle) || g.live || g.soon || groups.length <= 3}
            />
          ))}
        </div>
      )}
      {today.data && games.length > 0 && order === "horario" && (
        <ul className="divide-y">
          {[...games].sort(byKickoff).map((g) => (
            <GameRow key={g.match_id} game={g} board={board.get(g.match_id)} showLeague />
          ))}
        </ul>
      )}
      <p className="text-muted-foreground border-t pt-2 text-[11px] leading-relaxed">
        As porcentagens são a chance de cada resultado pelo mercado sem a margem (Pinnacle, na foto mais recente antes
        do apito); com a bola rolando, pelo modelo ao vivo (placar, minuto e expulsões). &quot;Cria mais&quot; vem do
        índice de pressão dos últimos 10 minutos, ainda em teste. Nada disso é recomendação.
      </p>
    </section>
  );
}
