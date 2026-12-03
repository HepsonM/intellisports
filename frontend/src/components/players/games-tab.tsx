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
import { cn } from "@/lib/utils";

import { BOARD_STATS, lineShort, NOT_A_TIP, num, pct, POSITIONS, RARE_NOTE, type StatKey } from "./board-parts";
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
  injury: "out" | "doubtful" | null;
};
type League = { code: string; name: string; country: string; order: number };
type BoardMatch = {
  match_id: number;
  kickoff: string;
  status: string;
  league: League;
  home: string;
  away: string;
  home_goals: number | null;
  away_goals: number | null;
  lineup: boolean;
  players_ready: boolean;
  players: BoardPlayer[];
};
type Leader = {
  player_id: number;
  name: string;
  side: "home" | "away";
  match_id: number;
  team: string;
  opponent: string;
  league: string;
  expected: number;
  line: number;
  chance: number | null;
  confirmed: boolean | null;
};
type Board = {
  stat: string;
  label: string;
  lines: number[];
  rare: boolean;
  day: number;
  days: { offset: number; date: string; games: number }[];
  matches: BoardMatch[];
  leaders: Record<string, Leader[]>;
};

const LEADER_STATS: { key: StatKey; label: string }[] = [
  { key: "shots", label: "Chutes" },
  { key: "shots_on", label: "Chutes no gol" },
  { key: "fouls_committed", label: "Faltas cometidas" },
  { key: "fouls_drawn", label: "Faltas sofridas" },
  { key: "tackles", label: "Desarmes" },
  { key: "saves", label: "Defesas" },
];

const brTime = (iso: string) =>
  new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });

function dayLabel(offset: number, date: string) {
  if (offset === 0) return "Hoje";
  if (offset === 1) return "Amanhã";
  const d = new Date(`${date}T12:00:00-03:00`);
  return d.toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" }).replace(".", "");
}

function scoreOrTime(m: BoardMatch) {
  return m.status === "finished" || m.status === "live"
    ? `${m.home_goals ?? 0} × ${m.away_goals ?? 0}`
    : brTime(m.kickoff);
}

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-muted-foreground text-xs font-medium">
        <span className="bg-muted text-foreground mr-1.5 inline-flex size-5 items-center justify-center rounded-full text-[11px]">
          {n}
        </span>
        {title}
      </p>
      {children}
    </div>
  );
}

/** "Quem o modelo mais espera": os 3 maiores esperados por estatística no dia e na competição. Sem odd. */
function Leaders({
  leaders,
  league,
  onPick,
}: {
  leaders: Record<string, Leader[]>;
  league: string;
  onPick: (matchId: number, stat: StatKey) => void;
}) {
  const cards = LEADER_STATS.map((s) => ({
    ...s,
    top: (leaders[s.key] ?? []).filter((r) => r.league === league).slice(0, 3),
  })).filter((c) => c.top.length);
  if (!cards.length) return null;
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold">
        Quem o modelo mais espera
        <span className="text-muted-foreground font-normal"> · jogos por começar, titulares prováveis</span>
      </h3>
      <div className="flex [scrollbar-width:none] gap-2 overflow-x-auto pb-1 sm:grid sm:grid-cols-2 sm:overflow-visible xl:grid-cols-3">
        {cards.map((c) => (
          <div key={c.key} className="bg-card w-64 shrink-0 rounded-xl border p-3 sm:w-auto">
            <p className="text-muted-foreground mb-1 text-[11px] font-semibold tracking-wide uppercase">{c.label}</p>
            <ol className="flex flex-col gap-1">
              {c.top.map((r) => (
                <li key={`${r.player_id}-${r.match_id}`}>
                  <button
                    type="button"
                    onClick={() => onPick(r.match_id, c.key)}
                    className="hover:bg-muted flex w-full items-center gap-2 rounded-md px-1 py-0.5 text-left text-sm"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{r.name}</span>
                      <span className="text-muted-foreground block truncate text-[11px]">
                        <span className={r.side === "home" ? "text-home" : "text-away"}>{r.team}</span> × {r.opponent}
                        {r.confirmed ? " · ✓ titular" : ""}
                      </span>
                    </span>
                    <span className="text-right tabular-nums">
                      <span className="block font-semibold">{num(r.expected, 1)}</span>
                      {r.chance !== null && (
                        <span className="text-muted-foreground block text-[11px]">
                          {lineShort(r.line)} {pct(r.chance)}
                        </span>
                      )}
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </div>
        ))}
      </div>
      <p className="text-muted-foreground text-[11px]">
        Maior número esperado pelo modelo, não sugestão de aposta: ele ainda não provou valor contra a casa. Toque num
        nome para abrir o jogo.
      </p>
    </section>
  );
}

/** Aba Jogos: dia → competição → jogo, e só então a estatística e a tabela dos jogadores daquele jogo. */
export function GamesTab() {
  const [day, setDay] = useState<number | null>(null);
  const [stat, setStat] = useState<StatKey>("shots");
  const [league, setLeague] = useState<string | null>(null);
  const [matchId, setMatchId] = useState<number | null>(null);
  const [position, setPosition] = useState("all");
  const query = useQuery({
    queryKey: ["props", "board", stat, day],
    queryFn: () => api<Board>(`/api/explore/props/board?stat=${stat}${day === null ? "" : `&day=${day}`}`),
    staleTime: 60_000,
    refetchInterval: 120_000, // a escalação sai ~40 min antes do apito: o ✓ aparece sem recarregar
    placeholderData: (prev) => prev,
  });
  const d = query.data;
  const leagues: League[] = d
    ? [...new Map(d.matches.map((m) => [m.league.code, m.league])).values()].sort(
        (a, b) => a.order - b.order || a.name.localeCompare(b.name),
      )
    : [];
  const activeLeague = leagues.find((l) => l.code === league)?.code ?? leagues[0]?.code ?? null;
  const matches = d ? d.matches.filter((m) => m.league.code === activeLeague) : [];
  const match = matches.find((m) => m.match_id === matchId) ?? matches[0] ?? null;
  const rows: TableRow[] = match
    ? match.players
        .filter((p) => position === "all" || p.position === position)
        .map((p) => ({ ...p, team: p.side === "home" ? match.home : match.away }))
    : [];
  const select = "bg-background text-foreground h-8 rounded-lg border px-2 text-xs";
  return (
    <div className="flex flex-col gap-4">
      {query.isPending && <LoadingState rows={6} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && (
        <Step n={1} title="Dia">
          <Chips
            label="Dia"
            value={d.day}
            onChange={(v) => {
              setDay(v);
              setLeague(null);
              setMatchId(null);
            }}
            options={d.days.map((x) => ({ value: x.offset, label: dayLabel(x.offset, x.date), count: x.games }))}
          />
        </Step>
      )}
      {d && d.matches.length === 0 && (
        <EmptyState icon={CalendarDays} title="Nenhum jogo projetado neste dia">
          As projeções dos jogos das próximas 72 horas são calculadas a cada 3 horas. Na aba Explorar, o histórico
          inteiro está sempre disponível.
        </EmptyState>
      )}
      {d && activeLeague && (
        <Step n={2} title="Competição">
          <Chips
            label="Competição"
            size="sm"
            value={activeLeague}
            onChange={(v) => {
              setLeague(v);
              setMatchId(null);
            }}
            options={leagues.map((l) => ({
              value: l.code,
              label: l.name,
              count: d.matches.filter((m) => m.league.code === l.code).length,
            }))}
          />
        </Step>
      )}
      {d && activeLeague && (
        <Leaders
          leaders={d.leaders}
          league={activeLeague}
          onPick={(id, s) => {
            setMatchId(id);
            setStat(s);
          }}
        />
      )}
      {match && (
        <Step n={3} title="Jogo">
          <div className="flex [scrollbar-width:none] gap-1.5 overflow-x-auto pb-0.5" role="group" aria-label="Jogo">
            {matches.map((m) => {
              const active = m.match_id === match.match_id;
              return (
                <button
                  key={m.match_id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setMatchId(m.match_id)}
                  className={cn(
                    "flex shrink-0 flex-col items-start rounded-xl border px-3 py-1.5 text-left text-xs transition-colors",
                    active ? "border-primary bg-primary/10" : "hover:bg-muted",
                  )}
                >
                  <span className="text-muted-foreground tabular-nums">
                    {scoreOrTime(m)}
                    {m.status === "live" && <span className="text-down ml-1 font-semibold">ao vivo</span>}
                    {m.lineup ? (
                      <span className="text-up ml-1">· escalação ✓</span>
                    ) : (
                      m.status === "scheduled" && <span className="ml-1">· escalação aguardando</span>
                    )}
                  </span>
                  <span className="font-medium whitespace-nowrap">
                    {m.home} × {m.away}
                  </span>
                </button>
              );
            })}
          </div>
        </Step>
      )}
      {match && (
        <Step n={4} title="Estatística">
          <div className="flex flex-col gap-3">
            <Chips
              label="Estatística"
              size="sm"
              value={stat}
              onChange={setStat}
              options={BOARD_STATS.map((s) => ({ value: s.key, label: s.label }))}
            />
            {d?.rare && <Callout tone="warning">{RARE_NOTE}</Callout>}
            <section className="bg-card flex flex-col gap-2 rounded-xl border p-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <h3 className="flex-1 font-semibold">
                  <span className="text-home">{match.home}</span> <span className="text-muted-foreground">×</span>{" "}
                  <span className="text-away">{match.away}</span>
                  <span className="text-muted-foreground ml-2 text-sm font-normal tabular-nums">
                    {scoreOrTime(match)}
                    {match.status === "finished" ? " · encerrado" : ""}
                    {match.lineup
                      ? " · escalação confirmada ✓"
                      : match.status === "scheduled"
                        ? " · escalação aguardando"
                        : ""}
                  </span>
                </h3>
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
              {rows.length ? (
                <PlayersTable
                  key={`${match.match_id}-${stat}`}
                  rows={rows}
                  lines={d?.lines ?? []}
                  finished={match.status === "finished" && match.players_ready}
                  limit={16}
                />
              ) : (
                <p className="text-muted-foreground text-xs">Ninguém nesta posição.</p>
              )}
              {match.status === "finished" && !match.players_ready && (
                <p className="text-muted-foreground text-xs">
                  Os números por jogador deste jogo chegam em até 6 horas depois do apito.
                </p>
              )}
              <Link
                href={`/jogo?id=${match.match_id}&aba=jogadores`}
                className="text-primary w-fit text-xs hover:underline"
              >
                Abrir o jogo › (depois do apito, a comparação com a Bet365)
              </Link>
            </section>
          </div>
        </Step>
      )}
      {match && d && (
        <ChartGuide title="Como ler">
          <p>
            Escolha o dia, a competição e o jogo; depois, a estatística. <b>Esperado</b> é quanto o modelo espera do
            jogador em {d.label.toLowerCase()}, já contando a chance de não jogar; as colunas <b>1+, 2+…</b> são a
            chance de chegar a cada linha. <b>Escalação</b>: ✓ titular confirmado, ✗ a escalação saiu sem ele,
            &quot;aguardando&quot; até ela sair (~40 min antes do apito; a tela se atualiza sozinha).{" "}
            <b>Titular provável</b> é a chance de começar pelos últimos jogos do time. <b>Últimos 10</b> mostra o que
            ele fez em cada jogo anterior (barra cinza = entrou do banco). Toque no cabeçalho para ordenar por
            escalação, titular provável ou nome; depois que a escalação sai, dá para marcar &quot;Só titulares
            confirmados&quot;. Depois do jogo, <b>Fez</b> mostra o número real.
          </p>
          <p className="mt-2">{NOT_A_TIP}</p>
        </ChartGuide>
      )}
    </div>
  );
}
