"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Layers } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Fragment, useState } from "react";

import { StatusBadge } from "@/components/entries/entry-parts";
import { TeamLogo } from "@/components/explore/parts";
import { useToday } from "@/components/home/use-today";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { ENTRY_GROUPS, entryText, type Game, gameHref, kickoffTime, pressurePhrase } from "@/lib/games";
import type { BoardRow, LiveBoard } from "@/lib/types";
import { cn } from "@/lib/utils";

// Redesenho de 03/12/2026: em vez de 4 linhas de filtros, uma ficha de competição e três blocos pela situação (Agora,
// Mais tarde, Encerrados). Cada linha mostra a chance pelo mercado sem margem (ao vivo, pelo modelo v2), a escalação,
// os desfalques e o que cada time ainda disputa. Odd de casa nunca aparece antes do apito.

const pct = (x: number) => `${Math.round(x * 100)}`;

function Chance({ game, board }: { game: Game; board: BoardRow | undefined }) {
  const m = game.insight?.market;
  if (game.status === "finished") {
    const r = game.insight?.result;
    const p = game.insight?.result_prob;
    if (!r || p === null || p === undefined) return <span className="text-muted-foreground">–</span>;
    return (
      <span className="text-muted-foreground" title="Chance que o mercado dava, antes do jogo, ao resultado que saiu">
        o mercado dava {pct(p)}%
      </span>
    );
  }
  const l = game.status === "live" ? game.insight?.live : null;
  const p = l ?? m;
  if (!p) return <span className="text-muted-foreground">sem odds ainda</span>;
  const phrase = game.status === "live" ? pressurePhrase(game, board?.pressure_now) : null;
  return (
    <span className="flex flex-col">
      <span
        className="tabular-nums"
        title={`${game.home} ${pct(p.home)}% · empate ${pct(p.draw)}% · ${game.away} ${pct(p.away)}%${l ? " (modelo ao vivo)" : " (mercado sem margem)"}`}
      >
        {pct(p.home)} · {pct(p.draw)} · {pct(p.away)}
      </span>
      {phrase && <span className="text-muted-foreground text-[11px]">{phrase}</span>}
    </span>
  );
}

function Lineup({ game }: { game: Game }) {
  if (game.lineup)
    return (
      <span className="text-up font-semibold" title={`Escalação oficial gravada às ${kickoffTime(game.lineup)}`}>
        ✓ <span className="sr-only">escalação saiu</span>
      </span>
    );
  if (game.status === "scheduled") return <span className="text-muted-foreground text-[11px]">aguardando</span>;
  return <span className="text-muted-foreground">–</span>;
}

function Absences({ game }: { game: Game }) {
  const a = game.absences;
  if (!a) return <span className="text-muted-foreground">–</span>;
  const side = (s: "home" | "away") => {
    const out = a.out[s];
    const doubt = a.doubtful[s];
    if (!out && !doubt) return <span className="text-muted-foreground">0</span>;
    return (
      <span>
        {out > 0 && <span className="text-down">{out}</span>}
        {out > 0 && doubt > 0 && "+"}
        {doubt > 0 && <span className="text-warning">{doubt}?</span>}
      </span>
    );
  };
  return (
    <Link
      href={`/jogo?id=${game.match_id}&aba=noticias`}
      className="tabular-nums hover:underline"
      title="Fora (vermelho) e dúvida (amarelo, com ?) de cada time, pela API-Football"
    >
      {side("home")} <span className="text-muted-foreground">×</span> {side("away")}
    </Link>
  );
}

const STAKE_SHORT: Record<string, string> = {
  settled: "sem objetivo",
  fight: "briga",
  relegation: "rebaixamento",
  open: "em aberto",
};

function Stakes({ game }: { game: Game }) {
  const s = game.stakes;
  if (!s) return <span className="text-muted-foreground">–</span>;
  const one = (k: "home" | "away") => (
    <span
      className={cn(
        s[k].kind === "relegation" && "text-down",
        s[k].kind === "settled" && "text-muted-foreground",
        s[k].kind === "fight" && "text-up",
      )}
      title={`${k === "home" ? game.home : game.away}: ${s[k].position ?? "?"}º, ${s[k].text}`}
    >
      {STAKE_SHORT[s[k].kind] ?? s[k].kind}
    </span>
  );
  if (s.home.kind === s.away.kind) return one("home");
  return (
    <span className="text-[11px]">
      {one("home")} <span className="text-muted-foreground">×</span> {one("away")}
    </span>
  );
}

type Group = (typeof ENTRY_GROUPS)[number] & { items: Game["entries"] };

/** Um grupo de anotações do jogo; o de estudos começa recolhido (são muitas linhas e o resultado fica lacrado). */
function EntryGroup({ group, game }: { group: Group; game: Game }) {
  const [open, setOpen] = useState(group.key !== "study");
  return (
    <section className="bg-background rounded-lg border">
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

function Records({ game, open, onToggle }: { game: Game; open: boolean; onToggle: () => void }) {
  const n = game.entries.length;
  if (n === 0 && !game.in_multiple) return <span className="text-muted-foreground">–</span>;
  const c = game.counts;
  const title = c ? `Diário ${c.journal} · Estudos ${c.study} (lacradas) · Múltiplas ${c.multiple}` : undefined;
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      title={title}
      className="hover:bg-muted inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] tabular-nums"
    >
      {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
      {n}
      {game.in_multiple && <Layers className="size-3" aria-label="em múltipla" />}
    </button>
  );
}

function GameRow({ game, board, showLeague }: { game: Game; board: BoardRow | undefined; showLeague: boolean }) {
  const [open, setOpen] = useState(false);
  const groups = ENTRY_GROUPS.map((g) => ({
    ...g,
    items: game.entries.filter((e) => g.kinds.includes(e.kind ?? e.origin)),
  })).filter((g) => g.items.length > 0);
  const finished = game.status === "finished";
  return (
    <Fragment>
      <tr className={cn("hover:bg-muted/30 border-b align-top", finished && "opacity-75")}>
        <td className="py-2 pr-1 pl-3 text-sm whitespace-nowrap tabular-nums">
          {game.status === "live" ? (
            <span className="text-primary font-semibold">{game.period === "HT" ? "Int" : `${game.minute ?? 0}'`}</span>
          ) : finished ? (
            <span className="text-muted-foreground text-xs">Fim</span>
          ) : (
            kickoffTime(game.kickoff)
          )}
        </td>
        <td className="px-2 py-2">
          <Link href={gameHref(game)} className="group flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5">
            <TeamLogo apiId={game.home_api_id} name={game.home} size={16} />
            <span className="font-medium group-hover:underline">{game.home}</span>
            {game.status === "scheduled" ? (
              <span className="text-muted-foreground text-xs">×</span>
            ) : (
              <span className="font-heading font-bold tabular-nums">
                {game.home_goals ?? 0} × {game.away_goals ?? 0}
              </span>
            )}
            <TeamLogo apiId={game.away_api_id} name={game.away} size={16} />
            <span className="font-medium group-hover:underline">{game.away}</span>
          </Link>
          {showLeague && <span className="text-muted-foreground block text-[11px]">{game.league_name}</span>}
          <span className="text-muted-foreground block text-[11px] sm:hidden">
            <Chance game={game} board={board} />
          </span>
          {game.lineup && <span className="text-up block text-[11px] md:hidden">escalação ✓</span>}
        </td>
        <td className="hidden px-2 py-2 text-xs sm:table-cell">
          <Chance game={game} board={board} />
        </td>
        <td className="hidden px-2 py-2 text-center text-xs md:table-cell">
          <Lineup game={game} />
        </td>
        <td className="hidden px-2 py-2 text-xs md:table-cell">
          <Absences game={game} />
        </td>
        <td className="hidden px-2 py-2 text-xs lg:table-cell">
          <Stakes game={game} />
        </td>
        <td className="py-2 pr-3 pl-2 text-right text-xs">
          <Records game={game} open={open} onToggle={() => setOpen((v) => !v)} />
        </td>
      </tr>
      {open && (
        <tr className="bg-muted/30 border-b">
          <td colSpan={7} className="p-3">
            <div className="flex flex-col gap-2">
              {groups.map((g) => (
                <EntryGroup key={g.key} group={g} game={game} />
              ))}
              <Link href={gameHref(game)} className="text-primary text-xs hover:underline">
                Abrir o jogo ›
              </Link>
            </div>
          </td>
        </tr>
      )}
    </Fragment>
  );
}

function Block({
  title,
  games,
  board,
  showLeague,
  collapsible = false,
  live = false,
}: {
  title: string;
  games: Game[];
  board: Map<number, BoardRow>;
  showLeague: boolean;
  collapsible?: boolean;
  live?: boolean;
}) {
  const [open, setOpen] = useState(!collapsible);
  if (games.length === 0) return null;
  return (
    <section className="flex flex-col">
      <button
        type="button"
        onClick={() => collapsible && setOpen((v) => !v)}
        aria-expanded={open}
        disabled={!collapsible}
        className="flex items-center gap-2 py-1.5 text-left text-xs font-semibold tracking-wide uppercase disabled:cursor-default"
      >
        {collapsible &&
          (open ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />)}
        {live && <span className="bg-primary size-2 rounded-full" aria-hidden="true" />}
        {title} <span className="text-muted-foreground font-normal">({games.length})</span>
      </button>
      {open && (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full text-sm">
            <thead className="text-muted-foreground text-[11px]">
              <tr className="border-b text-left">
                <th className="py-1.5 pl-3 font-normal">Hora</th>
                <th className="px-2 py-1.5 font-normal">Jogo</th>
                <th className="hidden px-2 py-1.5 font-normal sm:table-cell">
                  {live ? "Chance agora" : "Chance (1 · X · 2)"}
                </th>
                <th className="hidden px-2 py-1.5 text-center font-normal md:table-cell">Escalação</th>
                <th className="hidden px-2 py-1.5 font-normal md:table-cell">Fora</th>
                <th className="hidden px-2 py-1.5 font-normal lg:table-cell">Disputa</th>
                <th className="py-1.5 pr-3 pl-2 text-right font-normal">Registros</th>
              </tr>
            </thead>
            <tbody>
              {games.map((g) => (
                <GameRow key={g.match_id} game={g} board={board.get(g.match_id)} showLeague={showLeague} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const byKickoff = (a: Game, b: Game) => new Date(a.kickoff).getTime() - new Date(b.kickoff).getTime();

/** Peça central da Hoje: os jogos do dia (06:00 às 05:59 de Brasília) em três blocos pela situação. */
export function TodayGames() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const today = useToday();
  const live = useQuery({
    queryKey: ["live-board"],
    queryFn: () => api<LiveBoard>("/api/live/board"),
    refetchInterval: 30_000,
    enabled: (today.data?.counts.live ?? 0) > 0,
  });
  const board = new Map((live.data?.rows ?? []).map((r) => [r.match_id, r]));
  const all = today.data?.games ?? [];
  const leagues = [...new Map(all.map((g) => [g.league, g])).values()].sort(
    (a, b) => a.league_order - b.league_order || a.league_name.localeCompare(b.league_name),
  );
  const wanted = params.get("c") ?? "all";
  const league = leagues.some((g) => g.league === wanted) ? wanted : "all";
  const games = all.filter((g) => league === "all" || g.league === league);
  const showLeague = league === "all" && leagues.length > 1;

  if (today.isPending)
    return (
      <div className="flex flex-col gap-2">
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className="h-11" />
        ))}
      </div>
    );
  if (today.isError) return <ErrorState message={today.error.message} onRetry={() => today.refetch()} />;
  if (all.length === 0)
    return (
      <EmptyState title="Nenhum jogo hoje">
        Nenhuma das competições acompanhadas tem jogo neste dia (06:00 às 05:59 de Brasília).{" "}
        <Link href="/mercados" className="text-primary hover:underline">
          Ver os jogos da semana ›
        </Link>
      </EmptyState>
    );

  return (
    <div className="flex flex-col gap-3">
      {leagues.length > 1 && (
        <Chips
          label="Competição"
          size="sm"
          value={league}
          onChange={(v) => {
            const q = new URLSearchParams(params.toString());
            if (v === "all") q.delete("c");
            else q.set("c", v);
            router.replace(`${pathname}?${q.toString()}`, { scroll: false });
          }}
          options={[
            { value: "all", label: "Todas", count: all.length },
            ...leagues.map((g) => ({
              value: g.league,
              label: g.league_name,
              count: all.filter((x) => x.league === g.league).length,
            })),
          ]}
        />
      )}
      <Block
        title="Agora"
        live
        games={games.filter((g) => g.status === "live").sort((a, b) => (b.minute ?? 0) - (a.minute ?? 0))}
        board={board}
        showLeague={showLeague}
      />
      <Block
        title="Mais tarde"
        games={games.filter((g) => g.status === "scheduled").sort(byKickoff)}
        board={board}
        showLeague={showLeague}
      />
      <Block
        title="Encerrados"
        collapsible
        games={games.filter((g) => g.status === "finished").sort((a, b) => byKickoff(b, a))}
        board={board}
        showLeague={showLeague}
      />
      <p className="text-muted-foreground text-[11px] leading-relaxed">
        Chance de cada resultado (mandante · empate · visitante, em %) pelo mercado sem a margem (Pinnacle, na foto mais
        recente antes do apito); com a bola rolando, pelo modelo ao vivo. Fora: desfalques de cada time (dúvida com ?).
        Disputa: o que cada time ainda pode alcançar na tabela, calculado pelos resultados. Registros: anotações do
        Diário, dos estudos (lacradas) e das múltiplas. Cartões, escanteios e chutes esperados ficam em{" "}
        <Link href="/mercados" className="text-primary hover:underline">
          Jogos da semana
        </Link>
        . Nada disso é recomendação.
      </p>
    </div>
  );
}
