"use client";

import { useQuery } from "@tanstack/react-query";
import { Flame, Radio, Trophy } from "lucide-react";
import Link from "next/link";

import { TeamLogo } from "@/components/explore/parts";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { playerPhoto } from "@/lib/explore";
import { cn } from "@/lib/utils";

type Row = {
  player_id: number;
  name: string;
  side?: "home" | "away";
  team: string;
  team_api_id: number | null;
  opponent?: string;
  match_id?: number;
  goals: number;
  assists?: number;
  shots?: number;
  shots_on?: number;
  yellow?: number;
  red?: number;
  cards?: number;
  saves?: number;
  minutes: number;
  rating?: number | null;
  games?: number;
  shots_on_p90?: number;
  cards_p90?: number;
  fouls_p90?: number;
  tackles_p90?: number;
};

type Highlights = {
  live: {
    match_id: number;
    home: string;
    away: string;
    minute: number | null;
    home_goals: number | null;
    away_goals: number | null;
    players: Row[];
  }[];
  today: { goals: Row[]; shots_on: Row[]; cards: Row[]; saves: Row[]; rating: Row[] };
  leaders: {
    since: string | null;
    games: number;
    min_minutes: number;
    goals: Row[];
    shots_on_p90: Row[];
    cards_p90: Row[];
    fouls_p90: Row[];
    tackles_p90: Row[];
  };
};

function Photo({ id }: { id: number }) {
  return (
    <span
      className="bg-muted size-8 shrink-0 rounded-full bg-cover bg-top"
      style={{ backgroundImage: `url(${playerPhoto(id)})` }}
      aria-hidden="true"
    />
  );
}

/** Ícones do que o jogador fez no jogo: gols, assistências, chutes no gol, cartões. */
function Marks({ r }: { r: Row }) {
  const parts: string[] = [];
  if (r.goals) parts.push(`⚽ ${r.goals > 1 ? `×${r.goals}` : ""}`.trim());
  if (r.assists) parts.push(`🅰 ${r.assists > 1 ? `×${r.assists}` : ""}`.trim());
  if (r.shots_on) parts.push(`◎ ${r.shots_on} no gol`);
  if (r.yellow) parts.push("🟨");
  if (r.red) parts.push("🟥");
  return <span className="text-muted-foreground text-xs">{parts.join(" · ") || "–"}</span>;
}

function PlayerLine({ r, value, side }: { r: Row; value?: string; side?: "home" | "away" }) {
  return (
    <Link
      href={`/jogadores?id=${r.player_id}`}
      className="hover:bg-muted -mx-2 flex items-center gap-2 rounded-lg px-2 py-1.5"
    >
      <span
        className={cn(
          "h-6 w-1 shrink-0 rounded-full",
          side === "home" ? "bg-home" : side === "away" ? "bg-away" : "bg-muted",
        )}
        aria-hidden="true"
      />
      <Photo id={r.player_id} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{r.name}</span>
        <span className="text-muted-foreground flex items-center gap-1 truncate text-[11px]">
          <TeamLogo apiId={r.team_api_id} name={r.team} size={12} /> {r.team}
        </span>
      </span>
      {value !== undefined ? (
        <span className="font-heading shrink-0 text-sm font-bold tabular-nums">{value}</span>
      ) : (
        <Marks r={r} />
      )}
    </Link>
  );
}

function List({ title, rows, value }: { title: string; rows: Row[]; value: (r: Row) => string }) {
  return (
    <div className="bg-card flex flex-col gap-1 rounded-xl border p-3">
      <h3 className="text-muted-foreground text-[11px] font-semibold tracking-wider uppercase">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-muted-foreground py-2 text-xs">Ninguém ainda.</p>
      ) : (
        rows.slice(0, 5).map((r) => <PlayerLine key={`${r.player_id}-${r.match_id ?? ""}`} r={r} value={value(r)} />)
      )}
    </div>
  );
}

const num = (x: number | null | undefined, d = 0) =>
  x === null || x === undefined
    ? "–"
    : x.toLocaleString("pt-BR", { maximumFractionDigits: d, minimumFractionDigits: d });

/** Tela inicial de Jogadores: em campo agora, destaques de hoje e líderes da amostra (tudo do banco, sem requisição). */
export function PlayerHighlights() {
  const query = useQuery({
    queryKey: ["explore", "players", "highlights"],
    queryFn: () => api<Highlights>("/api/explore/players/highlights"),
    refetchInterval: 120_000,
  });
  if (query.isPending) return <Skeleton className="h-96 rounded-xl" />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const h = query.data;
  const since = h.leaders.since
    ? new Date(h.leaders.since).toLocaleDateString("pt-BR", {
        day: "2-digit",
        month: "2-digit",
        timeZone: "America/Sao_Paulo",
      })
    : null;
  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-3">
        <h2 className="flex items-center gap-2 font-semibold">
          <Radio className="text-primary size-4" aria-hidden="true" /> Em campo agora
        </h2>
        {h.live.length === 0 ? (
          <EmptyState title="Nenhum jogo rolando">Os destaques ao vivo aparecem quando um jogo começa.</EmptyState>
        ) : (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {h.live.map((g) => (
              <div key={g.match_id} className="bg-card flex flex-col gap-1 rounded-xl border p-3">
                <Link
                  href={`/jogo?id=${g.match_id}&aba=aovivo`}
                  className="flex justify-between gap-2 text-sm hover:underline"
                >
                  <span className="truncate font-semibold">
                    {g.home} {g.home_goals ?? 0} × {g.away_goals ?? 0} {g.away}
                  </span>
                  <span className="text-primary shrink-0 tabular-nums">{g.minute ?? 0}&apos;</span>
                </Link>
                {g.players.map((r) => (
                  <PlayerLine key={r.player_id} r={r} side={r.side} />
                ))}
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="flex items-center gap-2 font-semibold">
          <Flame className="text-primary size-4" aria-hidden="true" /> Destaques de hoje
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          <List title="Gols" rows={h.today.goals} value={(r) => num(r.goals)} />
          <List title="Chutes no gol" rows={h.today.shots_on} value={(r) => num(r.shots_on)} />
          <List title="Cartões (amarelo 1, vermelho 2)" rows={h.today.cards} value={(r) => num(r.cards)} />
          <List title="Defesas" rows={h.today.saves} value={(r) => num(r.saves)} />
          <List title="Melhores notas" rows={h.today.rating} value={(r) => num(r.rating, 1)} />
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="flex items-center gap-2 font-semibold">
          <Trophy className="text-primary size-4" aria-hidden="true" /> Líderes da amostra gravada
        </h2>
        <p className="text-muted-foreground -mt-2 text-xs">
          Só os {h.leaders.games} jogos gravados ao vivo{since ? ` desde ${since}` : ""}, jogadores com{" "}
          {h.leaders.min_minutes}+ minutos; números por 90 minutos. É uma amostra pequena, que cresce a cada rodada.
        </p>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          <List title="Gols" rows={h.leaders.goals} value={(r) => num(r.goals)} />
          <List title="Chutes no gol / 90" rows={h.leaders.shots_on_p90} value={(r) => num(r.shots_on_p90, 2)} />
          <List title="Cartões / 90" rows={h.leaders.cards_p90} value={(r) => num(r.cards_p90, 2)} />
          <List title="Faltas / 90" rows={h.leaders.fouls_p90} value={(r) => num(r.fouls_p90, 2)} />
          <List title="Desarmes / 90" rows={h.leaders.tackles_p90} value={(r) => num(r.tackles_p90, 2)} />
        </div>
      </section>
    </div>
  );
}
