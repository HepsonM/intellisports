"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

import {
  BOARD_STATS,
  FormBars,
  lineShort,
  num,
  pct,
  POS_SHORT,
  POSITIONS,
  RARE_NOTE,
  RARE_STATS,
  type StatKey,
} from "./board-parts";

type LeagueItem = { code: string; name: string; country: string; games: number };
type Row = {
  player_id: number;
  name: string;
  position: string | null;
  position_name: string;
  team: string;
  games: number;
  starts: number;
  minutes: number;
  total: number;
  per_game: number;
  per90: number | null;
  hits: number;
  measured: number;
  form: (number | null)[];
};
type Explore = {
  league: { code: string; name: string };
  label: string;
  lines: number[];
  players: Row[];
  teams: string[];
};

const PERIODS = [
  { value: "season", label: "Temporada" },
  { value: "last10", label: "Últimos 10 jogos" },
  { value: "last5", label: "Últimos 5 jogos" },
] as const;
const SORTS = [
  { value: "per90", label: "Por 90 min" },
  { value: "per_game", label: "Por jogo" },
  { value: "hit", label: "Acerto da linha" },
  { value: "name", label: "Nome" },
] as const;
type Sort = (typeof SORTS)[number]["value"];
const PAGE = 60;

const hitRate = (r: Row) => (r.measured ? r.hits / r.measured : 0);

function sorter(sort: Sort) {
  return (a: Row, b: Row) => {
    if (sort === "name") return a.name.localeCompare(b.name);
    if (sort === "hit") return hitRate(b) - hitRate(a) || b.measured - a.measured;
    if (sort === "per_game") return b.per_game - a.per_game;
    return (b.per90 ?? 0) - (a.per90 ?? 0);
  };
}

/** Aba Explorar: o histórico inteiro de uma competição numa estatística, com a taxa de acerto da linha. */
export function ExploreTab() {
  const [league, setLeague] = useState<string | null>(null);
  const [stat, setStat] = useState<StatKey>("shots");
  const [period, setPeriod] = useState<string>("last10");
  const [lineChoice, setLineChoice] = useState<number | null>(null);
  const [minMinutes, setMinMinutes] = useState(450);
  const [position, setPosition] = useState("all");
  const [team, setTeam] = useState("all");
  const [sort, setSort] = useState<Sort>("per_game");
  const [limit, setLimit] = useState(PAGE);
  const leagues = useQuery({
    queryKey: ["props", "leagues"],
    queryFn: () => api<LeagueItem[]>("/api/explore/props/leagues"),
    staleTime: 3_600_000,
  });
  const activeLeague = league ?? leagues.data?.[0]?.code ?? null;
  const statLines: Record<string, number[]> = { saves: [1.5, 2.5, 3.5, 4.5] };
  const line = lineChoice ?? statLines[stat]?.[0] ?? 0.5;
  const query = useQuery({
    queryKey: ["props", "explore", activeLeague, stat, period, line, minMinutes],
    queryFn: () =>
      api<Explore>(
        `/api/explore/props/explore?league=${activeLeague}&stat=${stat}&period=${period}&line=${line}&min_minutes=${minMinutes}`,
      ),
    enabled: activeLeague !== null,
    staleTime: 600_000,
  });
  const d = query.data;
  const activeTeam = d && d.teams.includes(team) ? team : "all";
  const rows = d
    ? d.players
        .filter((r) => position === "all" || r.position === position)
        .filter((r) => activeTeam === "all" || r.team === activeTeam)
        .sort(sorter(sort))
    : [];
  const select = "bg-background text-foreground h-8 rounded-lg border px-2 text-xs";
  return (
    <div className="flex flex-col gap-3">
      {leagues.isError && <ErrorState message={leagues.error.message} onRetry={() => leagues.refetch()} />}
      {leagues.data && activeLeague && (
        <Chips
          label="Competição"
          size="sm"
          value={activeLeague}
          onChange={(v) => {
            setLeague(v);
            setTeam("all");
            setLimit(PAGE);
          }}
          options={leagues.data.map((l) => ({ value: l.code, label: l.name }))}
        />
      )}
      <Chips
        label="Estatística"
        size="sm"
        value={stat}
        onChange={(v) => {
          setStat(v);
          setLineChoice(null);
        }}
        options={BOARD_STATS.map((s) => ({ value: s.key, label: s.label }))}
      />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Chips
          label="Período"
          size="sm"
          value={period}
          onChange={setPeriod}
          options={PERIODS.map((p) => ({ value: p.value, label: p.label }))}
        />
        {d && d.lines.length > 1 && (
          <Chips
            label="Linha"
            size="sm"
            value={line}
            onChange={setLineChoice}
            options={d.lines.map((l) => ({ value: l, label: lineShort(l) }))}
          />
        )}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Chips
          label="Posição"
          size="sm"
          value={position}
          onChange={setPosition}
          options={POSITIONS.map((p) => ({ value: p.value, label: p.label }))}
        />
        {d && d.teams.length > 0 && (
          <select value={activeTeam} onChange={(e) => setTeam(e.target.value)} className={select} aria-label="Time">
            <option value="all">Todos os times</option>
            {d.teams.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        )}
        {period === "season" && (
          <select
            value={minMinutes}
            onChange={(e) => setMinMinutes(Number(e.target.value))}
            className={select}
            aria-label="Mínimo de minutos"
          >
            {[270, 450, 900, 1350].map((m) => (
              <option key={m} value={m}>
                {m}+ minutos
              </option>
            ))}
          </select>
        )}
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value as Sort)}
          className={select}
          aria-label="Ordenar por"
        >
          {SORTS.map((s) => (
            <option key={s.value} value={s.value}>
              Ordenar: {s.label}
            </option>
          ))}
        </select>
      </div>
      {RARE_STATS.has(stat) && <Callout tone="warning">{RARE_NOTE}</Callout>}
      {(query.isPending || leagues.isPending) && <LoadingState rows={8} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && rows.length === 0 && <EmptyState title="Ninguém com esses filtros" />}
      {d && rows.length > 0 && (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full min-w-[680px] text-sm">
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b text-left">
                <th className="px-3 py-2 font-normal">Jogador</th>
                <th className="px-2 py-2 text-right font-normal">Jogos (titular)</th>
                <th className="px-2 py-2 text-right font-normal">Por jogo</th>
                <th className="px-2 py-2 text-right font-normal">Por 90 min</th>
                <th className="px-2 py-2 text-right font-normal">{lineShort(line)} (acerto)</th>
                <th className="px-3 py-2 font-normal">Últimos 10</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, limit).map((r) => (
                <tr key={r.player_id} className={cn("border-b last:border-0")}>
                  <td className="max-w-56 px-3 py-1.5">
                    <Link href={`/jogadores?id=${r.player_id}`} className="block truncate font-medium hover:underline">
                      {r.name}
                    </Link>
                    <span className="text-muted-foreground text-[11px]">
                      {r.team} · {POS_SHORT[r.position ?? ""] ?? r.position_name}
                    </span>
                  </td>
                  <td className="text-muted-foreground px-2 text-right text-xs tabular-nums">
                    {r.games} ({r.starts})
                  </td>
                  <td className="px-2 text-right tabular-nums">{num(r.per_game, 2)}</td>
                  <td className="px-2 text-right font-semibold tabular-nums">{num(r.per90, 2)}</td>
                  <td className="px-2 text-right tabular-nums">
                    {r.hits} de {r.measured} <span className="text-muted-foreground text-xs">({pct(hitRate(r))})</span>
                  </td>
                  <td className="px-3">
                    <FormBars values={r.form} line={line} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > limit && (
        <Button variant="outline" className="w-fit" onClick={() => setLimit(limit + PAGE)}>
          Mostrar mais ({rows.length - limit} restantes)
        </Button>
      )}
      {d && (
        <ChartGuide title="Como ler esta tabela">
          <p>
            <b>Por 90 min</b> compara quem joga muito com quem joga pouco; <b>por jogo</b> é o que ele costuma fazer
            numa partida. <b>Acerto</b> conta em quantos dos jogos medidos ele chegou à linha escolhida (ex.: 2+ chutes
            em 6 de 10). Amostra pequena engana: 3 de 5 pode ser sorte. Na temporada, o mínimo de minutos evita que quem
            jogou pouco apareça no topo por acaso. Ordenar só organiza a lista: não indica onde apostar.
          </p>
        </ChartGuide>
      )}
    </div>
  );
}
