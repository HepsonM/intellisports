"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarDays } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";

import { BOARD_STATS, NOT_A_TIP, POSITIONS, RARE_NOTE, type StatKey } from "./board-parts";
import { PlayersTable, type TableRow } from "./players-table";

type BoardPlayer = {
  player_id: number;
  name: string;
  position: string;
  side: "home" | "away";
  p_start: number;
  expected: number;
  lines: Record<string, number>;
  form: (number | null)[];
  form_starter: boolean[];
  confirmed: boolean | null;
  played: boolean | null;
  actual: number | null;
};
type BoardMatch = {
  match_id: number;
  kickoff: string;
  status: string;
  league: { code: string; name: string; country: string; order: number };
  home: string;
  away: string;
  home_goals: number | null;
  away_goals: number | null;
  lineup: boolean;
  players_ready: boolean;
  players: BoardPlayer[];
};
type Board = {
  stat: string;
  label: string;
  lines: number[];
  rare: boolean;
  day: number;
  days: { offset: number; date: string; games: number }[];
  matches: BoardMatch[];
};

const brTime = (iso: string) =>
  new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });

function dayLabel(offset: number, date: string) {
  if (offset === 0) return "Hoje";
  if (offset === 1) return "Amanhã";
  const d = new Date(`${date}T12:00:00-03:00`);
  return d.toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" }).replace(".", "");
}

function MatchCard({ m, lines, position, open }: { m: BoardMatch; lines: number[]; position: string; open: boolean }) {
  const rows: TableRow[] = m.players
    .filter((p) => position === "all" || p.position === position)
    .map((p) => ({ ...p, team: p.side === "home" ? m.home : m.away }));
  const score =
    m.status === "finished" || m.status === "live" ? `${m.home_goals ?? 0} × ${m.away_goals ?? 0}` : brTime(m.kickoff);
  return (
    <details open={open} className="bg-card rounded-xl border">
      <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 p-3 text-sm">
        <span className="w-14 shrink-0 font-semibold tabular-nums">{score}</span>
        <span className="min-w-0 flex-1 font-medium">
          <span className="text-home">{m.home}</span> <span className="text-muted-foreground">×</span>{" "}
          <span className="text-away">{m.away}</span>
        </span>
        {m.status === "live" && <span className="text-down text-xs font-semibold">ao vivo</span>}
        {m.status === "finished" && <span className="text-muted-foreground text-xs">encerrado</span>}
        {m.lineup && <span className="text-primary text-xs font-medium">escalação confirmada</span>}
      </summary>
      <div className="flex flex-col gap-2 border-t p-3">
        {rows.length ? (
          <PlayersTable rows={rows} lines={lines} finished={m.status === "finished" && m.players_ready} />
        ) : (
          <p className="text-muted-foreground text-xs">Ninguém nesta posição.</p>
        )}
        {m.status === "finished" && !m.players_ready && (
          <p className="text-muted-foreground text-xs">
            Os números por jogador deste jogo chegam em até 6 horas depois do apito.
          </p>
        )}
        <Link href={`/jogo?id=${m.match_id}&aba=jogadores`} className="text-primary w-fit text-xs hover:underline">
          Abrir o jogo ›
        </Link>
      </div>
    </details>
  );
}

/** Aba Jogos: os jogadores de cada jogo do dia, por campeonato e por jogo. */
export function GamesTab() {
  const [day, setDay] = useState<number | null>(null);
  const [stat, setStat] = useState<StatKey>("shots");
  const [position, setPosition] = useState("all");
  const [league, setLeague] = useState("all");
  const query = useQuery({
    queryKey: ["props", "board", stat, day],
    queryFn: () => api<Board>(`/api/explore/props/board?stat=${stat}${day === null ? "" : `&day=${day}`}`),
    staleTime: 300_000,
  });
  const d = query.data;
  const leagues = d
    ? [...new Map(d.matches.map((m) => [m.league.code, m.league])).values()].sort(
        (a, b) => a.order - b.order || a.name.localeCompare(b.name),
      )
    : [];
  const activeLeague = leagues.some((l) => l.code === league) ? league : "all";
  const matches = d ? d.matches.filter((m) => activeLeague === "all" || m.league.code === activeLeague) : [];
  const groups = leagues
    .filter((l) => activeLeague === "all" || l.code === activeLeague)
    .map((l) => ({ league: l, matches: matches.filter((m) => m.league.code === l.code) }));
  const select = "bg-background text-foreground h-8 rounded-lg border px-2 text-xs";
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-2">
        {d && (
          <Chips
            label="Dia"
            value={d.day}
            onChange={(v) => setDay(v)}
            options={d.days.map((x) => ({ value: x.offset, label: dayLabel(x.offset, x.date), count: x.games }))}
          />
        )}
        <Chips
          label="Estatística"
          size="sm"
          value={stat}
          onChange={setStat}
          options={BOARD_STATS.map((s) => ({ value: s.key, label: s.label }))}
        />
        <div className="flex flex-wrap items-center gap-2">
          {leagues.length > 1 && (
            <select
              value={activeLeague}
              onChange={(e) => setLeague(e.target.value)}
              className={select}
              aria-label="Competição"
            >
              <option value="all">Todas as competições ({d?.matches.length})</option>
              {leagues.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name} ({d?.matches.filter((m) => m.league.code === l.code).length})
                </option>
              ))}
            </select>
          )}
          <select
            value={position}
            onChange={(e) => setPosition(e.target.value)}
            className={select}
            aria-label="Posição"
          >
            {POSITIONS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.value === "all" ? "Todas as posições" : p.label}
              </option>
            ))}
          </select>
        </div>
      </div>
      {d?.rare && <Callout tone="warning">{RARE_NOTE}</Callout>}
      {query.isPending && <LoadingState rows={6} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && d.matches.length === 0 && (
        <EmptyState icon={CalendarDays} title="Nenhum jogo projetado neste dia">
          As projeções dos jogos das próximas 72 horas são calculadas a cada 3 horas. Na aba Explorar, o histórico
          inteiro está sempre disponível.
        </EmptyState>
      )}
      {groups.map((g) => (
        <section key={g.league.code} className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">
            {g.league.name}
            <span className="text-muted-foreground font-normal">
              {g.league.country ? ` · ${g.league.country}` : ""} · {g.matches.length}{" "}
              {g.matches.length === 1 ? "jogo" : "jogos"}
            </span>
          </h3>
          {g.matches.map((m) => (
            <MatchCard key={m.match_id} m={m} lines={d?.lines ?? []} position={position} open={matches.length <= 3} />
          ))}
        </section>
      ))}
      {d && d.matches.length > 0 && (
        <ChartGuide title="Como ler esta lista">
          <p>
            Toque num jogo para abrir. <b>Esperado</b> é quanto o modelo espera do jogador em {d.label.toLowerCase()},
            já contando a chance de não jogar; as colunas <b>1+, 2+…</b> são a chance de chegar a cada linha.{" "}
            <b>Titular?</b> é a chance de começar jogando pelos últimos jogos do time e vira &quot;confirmado&quot; ou
            &quot;banco ou fora&quot; quando a escalação sai (~40 min antes do apito). <b>Últimos 10</b> mostra o que
            ele fez em cada jogo anterior (barra cinza = entrou do banco). Toque no cabeçalho para ordenar por titular
            ou nome; aparecem os 12 primeiros, com &quot;ver todos&quot;. Depois do jogo, <b>Fez</b> mostra o número
            real.
          </p>
          <p className="mt-2">{NOT_A_TIP}</p>
        </ChartGuide>
      )}
    </div>
  );
}
