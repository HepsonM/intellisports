"use client";

import { ChevronDown, ChevronRight, TriangleAlert } from "lucide-react";
import { useState } from "react";

import { TeamLogo } from "@/components/explore/parts";
import { Chips } from "@/components/patterns/chips";
import { FilterPanel, isEmpty, passes } from "@/components/live/live-filters";
import { EmptyState } from "@/components/states";
import { pressurePhrase } from "@/lib/games";
import { type LiveSort, useLiveView } from "@/lib/stores";
import type { BoardRow, LiveBoard as LiveBoardData } from "@/lib/types";
import { cn } from "@/lib/utils";

// Redesenho de 03/12/2026 (opção B): a lista na língua da Hoje, em três blocos (Agora, Mais tarde, Encerrados hoje),
// com a chance, a frase dos últimos 10 minutos e a situação da coleta (um buraco de fotos estraga a leitura e os
// estudos). Gol ou vermelho dos últimos 5 minutos aparecem como selo discreto: sem som, sem piscar (regra 5).

const PERIODS: Record<string, string> = { HT: "Int", BT: "Int", P: "Pên", INT: "Parado", SUSP: "Suspenso" };
const pct = (x: number) => `${Math.round(x * 100)}`;

function brasiliaTime(iso: string) {
  return new Date(iso).toLocaleTimeString("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

function Chance({ row }: { row: BoardRow }) {
  if (row.status === "finished") {
    if (!row.result || row.result_prob === null) return <span className="text-muted-foreground">–</span>;
    return <span className="text-muted-foreground">o mercado dava {pct(row.result_prob)}%</span>;
  }
  const p =
    row.status === "live" && row.probs
      ? row.probs
      : row.market
        ? [row.market.home, row.market.draw, row.market.away]
        : null;
  if (!p) return <span className="text-muted-foreground">sem odds ainda</span>;
  return (
    <span
      className="tabular-nums"
      title={`${row.home} ${pct(p[0])}% · empate ${pct(p[1])}% · ${row.away} ${pct(p[2])}%${row.status === "live" ? " (modelo ao vivo)" : " (mercado sem margem)"}`}
    >
      {pct(p[0])} · {pct(p[1])} · {pct(p[2])}
    </span>
  );
}

/** Mini gráfico de pressão dos últimos 15 minutos: mandante para cima, visitante para baixo (como o CornerPro e o
 * Flashscore). Minutos mais antigos ficam mais claros. */
function Spark({ row }: { row: BoardRow }) {
  const points = row.momentum ?? [];
  if (points.length < 3) return null;
  const w = 4;
  const half = 11;
  return (
    <svg
      width={points.length * w}
      height={half * 2 + 1}
      role="img"
      aria-label={`Pressão nos últimos ${points.length} minutos: ${row.home} em cima, ${row.away} embaixo`}
      className="shrink-0"
    >
      <line x1={0} x2={points.length * w} y1={half} y2={half} className="stroke-border" strokeWidth={1} />
      {points.map(([minute, h, a], i) => {
        const opacity = 0.35 + (0.65 * (i + 1)) / points.length;
        const hh = Math.max(h > 0 ? 1 : 0, (Math.min(h, 100) / 100) * half);
        const ah = Math.max(a > 0 ? 1 : 0, (Math.min(a, 100) / 100) * half);
        return (
          <g key={minute} opacity={opacity}>
            <rect x={i * w} y={half - hh} width={w - 1} height={hh} className="fill-home" />
            <rect x={i * w} y={half + 1} width={w - 1} height={ah} className="fill-away" />
          </g>
        );
      })}
    </svg>
  );
}

function PressureNumbers({ row }: { row: BoardRow }) {
  if (!row.pressure_now) return null;
  const [h, a] = row.pressure_now;
  return (
    <span className="tabular-nums" title="Índice de pressão agora (0–100), últimos 10 minutos com mais peso nos 5">
      <span className="text-home">{h.toFixed(0)}</span> × <span className="text-away">{a.toFixed(0)}</span>
    </span>
  );
}

function Goal10({ row }: { row: BoardRow }) {
  if (!row.goal_10) return null;
  return (
    <span
      className="tabular-nums"
      title="Chance de cada time marcar nos próximos 10 minutos (modelo ao vivo, sem a pressão)"
    >
      gol em 10&apos;: <span className="text-home">{pct(row.goal_10[0])}</span> ·{" "}
      <span className="text-away">{pct(row.goal_10[1])}</span>
    </span>
  );
}

function Fired({ row }: { row: BoardRow }) {
  if (row.status !== "live" || !row.alerts_recent) return null;
  return (
    <span
      className="text-muted-foreground rounded border px-1.5 text-[10px]"
      title="Uma regra ao vivo disparou nos últimos 15 minutos"
    >
      ✓ entrada registrada
    </span>
  );
}

function Collection({ row }: { row: BoardRow }) {
  if (row.status === "scheduled") return <span className="text-muted-foreground">–</span>;
  const missing = (row.gaps ?? []).reduce((n, [a, b]) => n + b - a - 1, 0);
  if (row.stale)
    return (
      <span className="text-warning flex items-center gap-1" title="A última foto tem mais de 5 minutos">
        <TriangleAlert className="size-3.5" aria-hidden="true" /> atrasada
      </span>
    );
  if (missing > 0)
    return (
      <span
        className="text-warning flex items-center gap-1"
        title={`Sem fotos: ${(row.gaps ?? []).map(([a, b]) => `${a}' a ${b}'`).join(", ")}`}
      >
        <TriangleAlert className="size-3.5" aria-hidden="true" /> falha ({missing} min)
      </span>
    );
  return (
    <span className="text-muted-foreground flex items-center gap-1">
      <span className="bg-up size-1.5 rounded-full" aria-hidden="true" /> ok
    </span>
  );
}

function Recent({ row }: { row: BoardRow }) {
  if (!row.recent) return null;
  const team = row.recent.side === "home" ? row.home : row.away;
  return (
    <span className="text-muted-foreground rounded border px-1.5 text-[10px]">
      {row.recent.type === "goal" ? "gol" : "vermelho"} {team} {row.recent.minute}&apos;
    </span>
  );
}

function BigChance({ row }: { row: BoardRow }) {
  if (row.status !== "live" || !row.big_chance) return null;
  const c = row.big_chance;
  const team = c.side === "home" ? row.home : row.away;
  return (
    <span
      className={`rounded border px-1.5 text-[10px] ${c.side === "home" ? "text-home border-home/40" : "text-away border-away/40"}`}
      title={`Chance clara: o xG de ${team} subiu ${c.xg.toLocaleString("pt-BR")} num lance sem gol (chute de muito perigo). Só descreve o jogo: não é sinal nem garantia de gol.`}
    >
      ⚡ chance clara {team} {c.minute}&apos;
    </span>
  );
}

function Row({
  row,
  selected,
  onSelect,
  showLeague,
}: {
  row: BoardRow;
  selected: boolean;
  onSelect: (id: number) => void;
  showLeague: boolean;
}) {
  const clock =
    row.status === "live"
      ? (PERIODS[row.period ?? ""] ?? `${row.minute ?? 0}'`)
      : row.status === "finished"
        ? "Fim"
        : brasiliaTime(row.kickoff_utc);
  const phrase = row.status === "live" ? pressurePhrase(row, row.pressure_now) : null;
  const reds = (n: number) =>
    n > 0 ? (
      <span
        className="bg-down inline-block h-3 w-2 rounded-[1px]"
        title={`${n} expulsão(ões)`}
        aria-label={`${n} vermelho`}
      />
    ) : null;
  return (
    <tr
      onClick={() => onSelect(row.match_id)}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "cursor-pointer border-b align-top last:border-0",
        selected ? "bg-primary/10 shadow-[inset_3px_0_0_var(--primary)]" : "hover:bg-muted/40",
        row.status === "finished" && !selected && "opacity-75",
      )}
    >
      <td
        className={cn(
          "py-2 pr-1 pl-3 text-sm whitespace-nowrap tabular-nums",
          row.status === "live" && "text-primary font-semibold",
        )}
      >
        {clock}
      </td>
      <td className="px-2 py-2">
        <button
          type="button"
          className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-left"
          onClick={() => onSelect(row.match_id)}
        >
          <TeamLogo apiId={row.home_api_id} name={row.home} size={16} />
          <span className="font-medium">{row.home}</span>
          {reds(row.reds[0])}
          {row.status === "scheduled" ? (
            <span className="text-muted-foreground text-xs">×</span>
          ) : (
            <span className="font-heading font-bold tabular-nums">
              {row.home_goals ?? 0} × {row.away_goals ?? 0}
            </span>
          )}
          {reds(row.reds[1])}
          <TeamLogo apiId={row.away_api_id} name={row.away} size={16} />
          <span className="font-medium">{row.away}</span>
          <Recent row={row} />
          <BigChance row={row} />
          <Fired row={row} />
          <span className="@3xl:hidden">{(row.stale || (row.gaps ?? []).length > 0) && <Collection row={row} />}</span>
        </button>
        {showLeague && <span className="text-muted-foreground block text-[11px]">{row.league_name}</span>}
        <span className="text-muted-foreground block text-[11px] @md:hidden">
          <Chance row={row} />
        </span>
        {row.status === "live" && (
          <span className="text-muted-foreground mt-0.5 flex items-center gap-2 text-[11px] @2xl:hidden">
            <Spark row={row} />
            <PressureNumbers row={row} />
            {phrase && <span>{phrase}</span>}
          </span>
        )}
        {row.status === "live" && row.goal_10 && (
          <span className="text-muted-foreground block text-[11px]">
            <Goal10 row={row} />
          </span>
        )}
      </td>
      <td className="hidden px-2 py-2 text-xs @md:table-cell">
        <Chance row={row} />
      </td>
      <td className="hidden px-2 py-2 text-xs @2xl:table-cell">
        {phrase ? (
          <span className="flex items-center gap-2">
            <Spark row={row} />
            <span className="flex flex-col">
              <PressureNumbers row={row} />
              <span className="text-muted-foreground">{phrase}</span>
            </span>
          </span>
        ) : (
          <span className="text-muted-foreground">–</span>
        )}
      </td>
      <td className="hidden px-2 py-2 text-xs @3xl:table-cell">
        <Collection row={row} />
      </td>
      <td className="py-2 pr-3 pl-1 text-right">
        <ChevronRight className="text-muted-foreground inline size-4" aria-hidden="true" />
      </td>
    </tr>
  );
}

function Block({
  title,
  rows,
  selected,
  onSelect,
  showLeague,
  live = false,
  collapsible = false,
}: {
  title: string;
  rows: BoardRow[];
  selected: number | null;
  onSelect: (id: number) => void;
  showLeague: boolean;
  live?: boolean;
  collapsible?: boolean;
}) {
  const [open, setOpen] = useState(!collapsible || rows.some((r) => r.match_id === selected));
  if (rows.length === 0) return null;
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
        {title} <span className="text-muted-foreground font-normal">({rows.length})</span>
      </button>
      {open && (
        <div className="bg-card @container overflow-x-auto rounded-xl border">
          <table className="w-full text-sm">
            <thead className="text-muted-foreground text-[11px]">
              <tr className="border-b text-left">
                <th className="py-1.5 pl-3 font-normal">{live ? "Min" : title === "Mais tarde" ? "Hora" : ""}</th>
                <th className="px-2 py-1.5 font-normal">Jogo</th>
                <th className="hidden px-2 py-1.5 font-normal @md:table-cell">
                  {live ? "Chance agora (1 · X · 2)" : "Chance (1 · X · 2)"}
                </th>
                <th className="hidden px-2 py-1.5 font-normal @2xl:table-cell">Pressão (15 min · agora)</th>
                <th className="hidden px-2 py-1.5 font-normal @3xl:table-cell">Coleta</th>
                <th className="w-6" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <Row
                  key={r.match_id}
                  row={r}
                  selected={selected === r.match_id}
                  onSelect={onSelect}
                  showLeague={showLeague}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const byKickoff = (a: BoardRow, b: BoardRow) => a.kickoff_utc.localeCompare(b.kickoff_utc);
const pressureOf = (r: BoardRow) => Math.max(...(r.pressure_now ?? [-1, -1]));
const moreGoals = (r: BoardRow) => (r.next_goal ? 1 - r.next_goal[2] : -1);
const goal10 = (r: BoardRow) => (r.goal_10 ? Math.max(r.goal_10[0], r.goal_10[1]) : -1);
const SORTS: Record<LiveSort, (a: BoardRow, b: BoardRow) => number> = {
  minute: (a, b) => (b.minute ?? 0) - (a.minute ?? 0),
  // Quem perde pressão desce sozinho na próxima atualização (pedido do usuário, como no CornerPro).
  pressure: (a, b) => pressureOf(b) - pressureOf(a) || (b.minute ?? 0) - (a.minute ?? 0),
  goal: (a, b) => moreGoals(b) - moreGoals(a) || (b.minute ?? 0) - (a.minute ?? 0),
  goal10: (a, b) => goal10(b) - goal10(a) || (b.minute ?? 0) - (a.minute ?? 0),
};
const SORT_NOTES: Record<LiveSort, string> = {
  minute: "",
  pressure:
    "Em cima, quem pressiona mais agora (índice próprio dos últimos 10 minutos); quem perde pressão desce na próxima atualização. A pressão descreve o jogo: não provou prever gol.",
  goal: "Em cima, os jogos em que o modelo ao vivo dá mais chance de sair pelo menos mais um gol (placar, minuto, força dos times e expulsões; não usa a pressão).",
  goal10:
    "Em cima, o time com mais chance de marcar nos próximos 10 minutos pelo modelo ao vivo (placar, minuto, força dos times e expulsões; não usa a pressão). Mostra jogos abertos, não quem vai marcar já.",
};

/** Quadro do Ao vivo: rolando agora, começando nas próximas 3 horas e os encerrados do dia. */
export function LiveBoard({
  data,
  selected,
  onSelect,
}: {
  data: LiveBoardData;
  selected: number | null;
  onSelect: (matchId: number) => void;
}) {
  const [league, setLeague] = useState("all");
  const sort = useLiveView((s) => s.sort);
  const setSort = useLiveView((s) => s.setSort);
  const filter = useLiveView((s) => s.filter);
  const setFilter = useLiveView((s) => s.setFilter);
  const leagues = [...new Map(data.rows.map((r) => [r.league, r])).values()].sort(
    (a, b) => a.league_order - b.league_order || a.league_name.localeCompare(b.league_name),
  );
  const active = leagues.some((r) => r.league === league) ? league : "all";
  const rows = data.rows.filter((r) => active === "all" || r.league === active);
  const showLeague = active === "all" && leagues.length > 1;
  const allLive = rows.filter((r) => r.status === "live");
  const live = allLive.filter((r) => passes(r, filter)).sort(SORTS[sort]);
  const later = rows.filter((r) => r.status === "scheduled").sort(byKickoff);
  const done = rows.filter((r) => r.status === "finished").sort((a, b) => byKickoff(b, a));
  const next = later[0];

  return (
    <div className="flex flex-col gap-3">
      {leagues.length > 1 && (
        <Chips
          label="Competição"
          size="sm"
          value={active}
          onChange={setLeague}
          options={[
            { value: "all", label: "Todas", count: data.rows.length },
            ...leagues.map((r) => ({
              value: r.league,
              label: r.league_name,
              count: data.rows.filter((x) => x.league === r.league).length,
            })),
          ]}
        />
      )}
      <div className="flex flex-col gap-2">
        <Chips<LiveSort>
          label="Ordenar"
          size="sm"
          value={sort}
          onChange={setSort}
          options={[
            { value: "minute", label: "Minuto" },
            { value: "pressure", label: "Pressão agora" },
            { value: "goal10", label: "Gol em 10'" },
            { value: "goal", label: "Mais gol" },
          ]}
        />
        <FilterPanel value={filter} onChange={setFilter} />
        {SORT_NOTES[sort] && <p className="text-muted-foreground text-[11px]">{SORT_NOTES[sort]}</p>}
        {!isEmpty(filter) && allLive.length > 0 && (
          <p className="text-muted-foreground text-[11px]">
            {live.length} de {allLive.length} jogos rolando passam no filtro.
          </p>
        )}
      </div>
      {data.rows.length === 0 && (
        <EmptyState title="Nenhum jogo agora">
          Nenhum jogo das competições acompanhadas está rolando, começa nas próximas 3 horas ou acabou hoje.
        </EmptyState>
      )}
      {allLive.length > 0 && live.length === 0 && (
        <p className="text-muted-foreground text-sm">Nenhum jogo rolando passa no filtro agora.</p>
      )}
      {data.rows.length > 0 && allLive.length === 0 && (
        <p className="text-muted-foreground text-sm">
          Nenhum jogo rolando agora
          {next ? ` · próximo: ${next.home} × ${next.away} às ${brasiliaTime(next.kickoff_utc)}` : ""}.
        </p>
      )}
      <Block title="Agora" live rows={live} selected={selected} onSelect={onSelect} showLeague={showLeague} />
      <Block title="Mais tarde" rows={later} selected={selected} onSelect={onSelect} showLeague={showLeague} />
      <Block
        title="Encerrados hoje"
        collapsible
        rows={done}
        selected={selected}
        onSelect={onSelect}
        showLeague={showLeague}
      />
      <p className="text-muted-foreground text-[11px] leading-relaxed">
        Chance de cada resultado (mandante · empate · visitante, em %): antes do apito, o mercado sem a margem; com a
        bola rolando, o modelo ao vivo (placar, minuto, força dos times e expulsões). A frase vem do índice de pressão
        dos últimos 10 minutos, ainda em teste: descreve, não prevê gol. Coleta: &quot;falha&quot; quando faltam fotos
        no meio do jogo; esses trechos não entram nos estudos.
      </p>
    </div>
  );
}
