"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowLeftRight, Bell, MonitorPlay, Radio, Square } from "lucide-react";
import { Suspense, useEffect, useState } from "react";

import { Dialog } from "@base-ui/react/dialog";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { LiveBoard } from "@/components/live/live-board";
import { PageHeader } from "@/components/patterns/page-header";
import { Chips } from "@/components/patterns/chips";
import { Callout } from "@/components/patterns/callout";
import { StatusPill } from "@/components/patterns/status-pill";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";

import { toast } from "sonner";
import { Pitch, WindowsCard } from "@/components/live/match-extras";
import { PressureChart, ProbabilityChart } from "@/components/live/live-charts";
import { PlayerPopover } from "@/components/live/player-card";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import type {
  LiveBoard as LiveBoardData,
  LiveMarket,
  LiveMarketRow,
  LiveOverview,
  LivePlayer,
  LiveStat,
  MatchLive,
} from "@/lib/types";
import { useMediaQuery } from "@/lib/use-media-query";
import { cn } from "@/lib/utils";

const STAT_LABELS: Record<string, string> = {
  xg: "Gols esperados (xG)",
  possession: "Posse de bola (%)",
  shots: "Finalizações",
  shots_on: "Finalizações no gol",
  shots_in_box: "Finalizações na área",
  corners: "Escanteios",
  fouls: "Faltas",
  yellow: "Amarelos",
  red: "Vermelhos",
  saves: "Defesas do goleiro",
  key_passes: "Passes para finalização",
};
const SOURCE_NAMES: Record<string, string> = { api_football: "API-Football", sportmonks: "Sportmonks" };
const STAT_ORDER = [
  "xg",
  "possession",
  "shots",
  "shots_on",
  "shots_in_box",
  "key_passes",
  "corners",
  "fouls",
  "yellow",
  "red",
  "saves",
];

const fmt = (v: number | null, digits = 1) =>
  v === null ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: digits });

// --- Estatísticas ao vivo ------------------------------------------------------------------------------------------

function StatsBars({ data }: { data: MatchLive }) {
  const stats = STAT_ORDER.map((k) => data.stats.find((s) => s.key === k)).filter(Boolean) as LiveStat[];
  if (!stats.length) return <EmptyState title="Sem estatísticas ainda" />;
  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="text-muted-foreground grid grid-cols-[1fr_auto_1fr] text-xs">
        <span>{data.home}</span>
        <span>total · últimos 10 min</span>
        <span className="text-right">{data.away}</span>
      </div>
      {stats.map((s) => {
        const total = s.home_total + s.away_total;
        const share = total > 0 ? (s.home_total / total) * 100 : 50;
        const digits = s.key === "xg" ? 2 : 0;
        return (
          <div key={s.key} className="flex flex-col gap-1">
            <div className="grid grid-cols-[1fr_auto_1fr] items-baseline gap-2">
              <span className="font-semibold tabular-nums">
                {fmt(s.home_total, digits)}
                {s.home_last10 !== null && (
                  <span className="text-muted-foreground ml-1 text-xs font-normal">({fmt(s.home_last10, digits)})</span>
                )}
              </span>
              <span className="text-muted-foreground text-center text-xs">{STAT_LABELS[s.key] ?? s.key}</span>
              <span className="text-right font-semibold tabular-nums">
                {s.away_last10 !== null && (
                  <span className="text-muted-foreground mr-1 text-xs font-normal">({fmt(s.away_last10, digits)})</span>
                )}
                {fmt(s.away_total, digits)}
              </span>
            </div>
            <div className="bg-away/70 flex h-1.5 overflow-hidden rounded-full" aria-hidden="true">
              <div className="bg-home h-full" style={{ width: `${share}%` }} />
            </div>
          </div>
        );
      })}
      <p className="text-muted-foreground text-xs">
        Entre parênteses: o que cada time fez nos últimos 10 minutos (o ritmo atual pesa mais que o total).
      </p>
    </div>
  );
}

// --- Eventos -------------------------------------------------------------------------------------------------------

const EVENT_FILTERS = { all: "Todos", Goal: "Gols", Card: "Cartões", subst: "Substituições" } as const;

type MatchEvent = MatchLive["events"][number];

/** Gol anulado: o VAR da fonte ("Goal cancelled") ou um gol que a fonte tirou da lista ("Goal retracted"). */
const isCancelledGoal = (e: MatchEvent) =>
  e.type === "Var" && (e.detail === "Goal cancelled" || e.detail === "Goal retracted");

function eventLabel(e: MatchEvent) {
  if (e.type === "Goal") {
    if (e.detail === "Own Goal") return "Gol contra";
    if (e.detail === "Missed Penalty") return "Pênalti perdido";
    return e.detail === "Penalty" ? "Gol de pênalti" : "Gol";
  }
  if (e.type === "Card") return e.detail.includes("Red") ? "Cartão vermelho" : "Cartão amarelo";
  if (e.type === "subst") return "Substituição";
  if (isCancelledGoal(e))
    return e.detail === "Goal retracted" ? "Gol anulado (retirado pela fonte)" : "Gol anulado (VAR)";
  if (e.type === "Var") return `VAR${e.detail ? ` · ${e.detail}` : ""}`;
  return e.type;
}

/** Ícone do lance: bola, cartão na cor certa, troca e VAR. */
function EventIcon({ e }: { e: MatchEvent }) {
  const base = "flex size-7 shrink-0 items-center justify-center rounded-full border bg-card";
  if (e.type === "Goal")
    return (
      <span
        className={cn(
          base,
          e.detail === "Missed Penalty" && "opacity-50 grayscale",
          e.detail === "Own Goal" && "border-down",
        )}
        aria-hidden="true"
      >
        ⚽
      </span>
    );
  if (isCancelledGoal(e))
    return (
      <span className={cn(base, "relative border-dashed")} aria-hidden="true">
        <span className="opacity-40 grayscale">⚽</span>
        <span className="bg-down absolute h-0.5 w-5 rotate-45 rounded-full" />
      </span>
    );
  if (e.type === "Card")
    return (
      <span className={base} aria-hidden="true">
        <span className={cn("h-3.5 w-2.5 rounded-[2px]", e.detail.includes("Red") ? "bg-down" : "bg-warning")} />
      </span>
    );
  if (e.type === "subst")
    return (
      <span className={base} aria-hidden="true">
        <ArrowLeftRight className="text-primary size-3.5" />
      </span>
    );
  return (
    <span className={base} aria-hidden="true">
      <MonitorPlay className="text-muted-foreground size-3.5" />
    </span>
  );
}

/**
 * Linha do tempo: o mais recente em cima, mandante à esquerda e visitante à direita da linha central (no celular,
 * tudo de um lado só, com a cor do time). Tocar no nome do jogador abre o cartão do momento dele.
 */
function EventsList({ data }: { data: MatchLive }) {
  const [filter, setFilter] = useState<keyof typeof EVENT_FILTERS>("all");
  const events = data.events
    .filter((e) => filter === "all" || e.type === filter || (filter === "Goal" && isCancelledGoal(e)))
    .slice()
    .reverse();
  const byName = new Map(data.players.map((p) => [`${p.side}:${p.name}`, p]));
  const counts = Object.fromEntries(
    Object.keys(EVENT_FILTERS).map((k) => [
      k,
      k === "all"
        ? data.events.length
        : data.events.filter((e) => e.type === k || (k === "Goal" && isCancelledGoal(e))).length,
    ]),
  );
  const minuteText = (e: MatchEvent) => `${e.minute}${e.extra ? `+${e.extra}` : ""}'`;
  return (
    <div className="flex flex-col gap-3">
      <Chips
        label="Filtrar eventos"
        size="sm"
        options={Object.entries(EVENT_FILTERS).map(([value, label]) => ({
          value: value as keyof typeof EVENT_FILTERS,
          label,
          count: counts[value],
        }))}
        value={filter}
        onChange={setFilter}
      />
      {events.length === 0 ? (
        <p className="text-muted-foreground text-sm">Nenhum evento ainda.</p>
      ) : (
        <ol className="relative flex flex-col gap-1 text-sm">
          <span className="bg-border absolute inset-y-0 left-[3.35rem] w-px sm:left-1/2" aria-hidden="true" />
          {events.map((e, i) => {
            // Gol contra: a fonte põe o lance do lado do time beneficiado; o jogador é do outro time.
            const ownGoal = e.type === "Goal" && e.detail === "Own Goal";
            const player = byName.get(`${ownGoal ? (e.side === "home" ? "away" : "home") : e.side}:${e.player}`);
            const halftime = i > 0 && events[i - 1].minute > 45 && e.minute <= 45;
            const home = e.side === "home";
            const who = e.player ? (
              player ? (
                <PlayerPopover p={player} data={data} className="font-medium underline-offset-2 hover:underline">
                  {e.player}
                </PlayerPopover>
              ) : (
                <span className="font-medium">{e.player}</span>
              )
            ) : null;
            return (
              <li key={i} className="contents">
                {halftime && (
                  <div className="text-muted-foreground bg-card relative z-10 my-1 self-center rounded-full border px-3 py-0.5 text-[11px]">
                    Intervalo
                  </div>
                )}
                <div
                  className={cn(
                    "relative grid grid-cols-[2.5rem_1.75rem_1fr] items-center gap-2 py-1",
                    "sm:grid-cols-[1fr_2.5rem_1.75rem_2.5rem_1fr]",
                  )}
                >
                  <span className="text-muted-foreground text-right tabular-nums sm:hidden">{minuteText(e)}</span>
                  {/* Lado do mandante (só no sm+) */}
                  <span className={cn("hidden text-right sm:block", !home && "invisible")}>
                    <span className="block">{who}</span>
                    <span className="text-muted-foreground text-xs">{eventLabel(e)}</span>
                  </span>
                  <span
                    className={cn(
                      "text-muted-foreground hidden text-right tabular-nums sm:block",
                      !home && "invisible",
                    )}
                  >
                    {minuteText(e)}
                  </span>
                  <span className="relative z-10 flex justify-center">
                    <EventIcon e={e} />
                  </span>
                  <span className={cn("text-muted-foreground hidden tabular-nums sm:block", home && "invisible")}>
                    {minuteText(e)}
                  </span>
                  <span className={cn("hidden sm:block", home && "invisible")}>
                    <span className="block">{who}</span>
                    <span className="text-muted-foreground text-xs">{eventLabel(e)}</span>
                  </span>
                  {/* Celular: um lado só, com a cor do time */}
                  <span className="min-w-0 sm:hidden">
                    <span className="flex items-center gap-1.5">
                      <span
                        className={cn("size-2 shrink-0 rounded-full", home ? "bg-home" : "bg-away")}
                        aria-hidden="true"
                      />
                      <span className="truncate">{who ?? eventLabel(e)}</span>
                    </span>
                    <span className="text-muted-foreground block truncate text-xs">
                      {eventLabel(e)} · {home ? data.home : data.away}
                    </span>
                  </span>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

// --- Mercado ao vivo × modelo -----------------------------------------------------------------------------------------

const MARKET_TITLES: Record<string, string> = { "1x2": "Resultado", next_goal: "Próximo gol", ou: "Gols no jogo" };

function selectionName(market: LiveMarketRow, key: string, home: string, away: string) {
  if (key === "home") return home;
  if (key === "away") return away;
  if (key === "draw") return "Empate";
  if (key === "none") return "Nenhum";
  const line = (market.line ?? 0).toLocaleString("pt-BR");
  return key === "over" ? `Mais de ${line}` : `Menos de ${line}`;
}

function MarketCard({ data, market }: { data: MatchLive; market: LiveMarket }) {
  return (
    <Card className="lg:col-span-2">
      <CardHeader>
        <CardTitle>Mercado ao vivo × modelo</CardTitle>
        <CardDescription>
          Odds ao vivo da API-Football (a fonte não diz a casa; provavelmente a bet365), minuto {market.minute ?? "–"}
          {market.blocked && " · apostas travadas pela casa agora"}. Só para estudo: o modelo ao vivo usa placar, tempo,
          força pré-jogo e expulsões, sem a pressão. Diferença entre os dois não é valor: a{" "}
          <Term id="margem">margem</Term> ao vivo é alta e a pressão ainda está em teste.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-3">
        {market.rows.map((row) => (
          <div key={row.market} className="flex flex-col gap-1 text-sm">
            <p className="font-medium">
              {MARKET_TITLES[row.market]}
              {row.market === "next_goal" && row.n ? ` (${row.n}º)` : ""}
              <span className="text-muted-foreground ml-1 text-xs font-normal">
                margem {formatPct(row.overround, 1)}
              </span>
            </p>
            <table className="w-full text-xs">
              <thead className="text-muted-foreground">
                <tr>
                  <th className="py-0.5 text-left font-normal" />
                  <th className="text-right font-normal">Odd</th>
                  <th className="text-right font-normal">Mercado</th>
                  <th className="text-right font-normal">Modelo</th>
                </tr>
              </thead>
              <tbody>
                {row.selections.map((s) => (
                  <tr key={s.key} className="border-t">
                    <td className="max-w-[7rem] truncate py-1">{selectionName(row, s.key, data.home, data.away)}</td>
                    <td className="text-right tabular-nums">
                      {s.odd.toLocaleString("pt-BR", { maximumFractionDigits: 3 })}
                    </td>
                    <td className="text-right tabular-nums">{formatPct(s.fair, 0)}</td>
                    <td className="text-muted-foreground text-right tabular-nums">
                      {s.model === null ? "–" : formatPct(s.model, 0)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

// --- Jogadores ------------------------------------------------------------------------------------------

// Colunas possíveis; só aparecem as que a fonte do jogo entrega (API-Football ou Sportmonks).
const PLAYER_COLUMNS: { key: string; label: string; digits?: number }[] = [
  { key: "minutes_played", label: "Min" },
  { key: "goals", label: "Gols" },
  { key: "assists", label: "Assist." },
  { key: "shots_total", label: "Chutes" },
  { key: "shots_on_target", label: "No gol" },
  { key: "key_passes", label: "Passes p/ chute" },
  { key: "touches", label: "Toques" },
  { key: "tackles", label: "Desarmes" },
  { key: "duels_won", label: "Duelos ganhos" },
  { key: "dribbles_success", label: "Dribles" },
  { key: "fouls", label: "Faltas com." },
  { key: "fouls_drawn", label: "Faltas sofr." },
  { key: "yellowcards", label: "Amar." },
  { key: "redcards", label: "Verm." },
  { key: "saves", label: "Defesas" },
  { key: "rating", label: "Nota", digits: 1 },
];
// Contadores que, sem valor, querem dizer zero (a fonte omite zeros); minutos e nota, sem valor, ficam "–".
const ZERO_WHEN_MISSING = new Set([
  "goals",
  "assists",
  "shots_total",
  "shots_on_target",
  "key_passes",
  "tackles",
  "duels_won",
  "dribbles_success",
  "fouls",
  "fouls_drawn",
  "yellowcards",
  "redcards",
  "saves",
]);

function PlayersTable({
  players,
  team,
  columns,
  data,
}: {
  data: MatchLive;
  players: LivePlayer[];
  team: string;
  columns: typeof PLAYER_COLUMNS;
}) {
  const rows = [...players]
    .filter((p) => p.starter || (p.stats.minutes_played ?? 0) > 0)
    .sort(
      (a, b) =>
        (b.stats.shots_total ?? 0) - (a.stats.shots_total ?? 0) || (b.stats.touches ?? 0) - (a.stats.touches ?? 0),
    );
  if (!rows.length) return null;
  return (
    <div className="overflow-x-auto">
      <p className="mb-1 text-sm font-medium">{team}</p>
      <table className="w-full text-xs">
        <thead className="text-muted-foreground text-left">
          <tr>
            <th className="py-1 pr-2 font-normal">Jogador</th>
            {columns.map((c) => (
              <th key={c.key} className="px-1 py-1 text-right font-normal">
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.player_id} className="border-t">
              <td className="py-1 pr-2">
                {p.number !== null && <span className="text-muted-foreground mr-1 tabular-nums">{p.number}</span>}
                <PlayerPopover p={p} data={data} className="text-left underline-offset-2 hover:underline">
                  {p.name}
                </PlayerPopover>
                {!p.starter && <span className="text-muted-foreground ml-1">(entrou)</span>}
              </td>
              {columns.map((c) => (
                <td key={c.key} className="px-1 py-1 text-right tabular-nums">
                  {p.stats[c.key] === undefined
                    ? ZERO_WHEN_MISSING.has(c.key)
                      ? "0"
                      : "–"
                    : fmt(p.stats[c.key], c.digits ?? 0)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// --- Painel do jogo ------------------------------------------------------------------------------------------------

function Scoreboard({ d, onSource }: { d: MatchLive; onSource: (s: string) => void }) {
  const now = d.pressure.at(-1);
  const xg = d.stats.find((s) => s.key === "xg");
  const possession = d.possession_recent.at(-1)?.[1];
  const status =
    d.status === "FT" || d.status === "AET" || d.status === "PEN"
      ? "finished"
      : d.status === "HT"
        ? "halftime"
        : d.minute !== null
          ? "live"
          : "scheduled";
  const progress = d.minute !== null ? Math.min(1, d.minute / 90) : 0;
  return (
    <div className="bg-card flex flex-col gap-3 rounded-xl border p-4">
      <div className="text-muted-foreground flex flex-wrap items-center justify-between gap-2 text-xs">
        <span>
          {LEAGUE_NAMES[d.league] ?? d.league} · {formatDateTime(d.kickoff_utc)}
        </span>
        <StatusPill status={status} label={status === "live" ? `Ao vivo · ${d.minute}'` : undefined} />
      </div>
      <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3" aria-live="polite">
        <div className="flex min-w-0 items-center justify-end gap-2 text-right">
          <span className="font-heading truncate text-base font-semibold sm:text-lg">{d.home}</span>
          <span className="bg-home size-2.5 shrink-0 rounded-full" aria-hidden="true" />
        </div>
        <div className="font-heading flex items-center gap-2 text-4xl font-bold tabular-nums sm:text-5xl">
          <span key={`h${d.home_goals}`} className="flash px-1">
            {d.home_goals ?? "–"}
          </span>
          <span className="text-muted-foreground text-2xl">–</span>
          <span key={`a${d.away_goals}`} className="flash px-1">
            {d.away_goals ?? "–"}
          </span>
        </div>
        <div className="flex min-w-0 items-center gap-2">
          <span className="bg-away size-2.5 shrink-0 rounded-full" aria-hidden="true" />
          <span className="font-heading truncate text-base font-semibold sm:text-lg">{d.away}</span>
        </div>
      </div>
      <div className="bg-muted h-1.5 overflow-hidden rounded-full" aria-hidden="true">
        <div className="bg-primary h-full transition-[width] duration-700" style={{ width: `${progress * 100}%` }} />
      </div>
      <div className="grid grid-cols-3 gap-2 text-center text-sm">
        <div>
          <p className="text-muted-foreground text-[11px] uppercase">
            <Term id="pressao">Pressão</Term> agora
          </p>
          <p className="font-semibold tabular-nums">
            <span key={`ph${now?.home}`} className="text-home flash px-0.5">
              {now ? now.home.toFixed(0) : "–"}
            </span>{" "}
            ·{" "}
            <span key={`pa${now?.away}`} className="text-away flash px-0.5">
              {now ? now.away.toFixed(0) : "–"}
            </span>
          </p>
        </div>
        <div>
          <p className="text-muted-foreground text-[11px] uppercase">
            <Term id="xg">xG</Term>
          </p>
          <p className="font-semibold tabular-nums">
            {xg ? `${fmt(xg.home_total, 2)} · ${fmt(xg.away_total, 2)}` : "–"}
          </p>
        </div>
        <div>
          <p className="text-muted-foreground text-[11px] uppercase">Posse 5&apos;</p>
          <p className="font-semibold tabular-nums">
            {possession !== undefined ? `${fmt(possession, 0)}% · ${fmt(100 - possession, 0)}%` : "–"}
          </p>
        </div>
      </div>
      {now && Math.min(now.home, now.away) < 1 && Math.max(now.home, now.away) >= 20 && (
        <p className="text-muted-foreground text-center text-xs">
          Pressão 0: o time não chutou nem teve escanteio nos últimos 10 minutos. Pode ter a bola (veja a posse) sem
          criar chance: o índice mede chances, não território.
        </p>
      )}
      <div className="text-muted-foreground flex flex-wrap items-center justify-center gap-2 text-xs">
        <span>
          {SOURCE_NAMES[d.source] ?? d.source}
          {d.last_update && ` · atualizado ${formatDateTime(d.last_update)}`}
        </span>
        {d.sources.length > 1 && (
          <Chips
            size="sm"
            label="Fonte dos dados"
            value={d.source}
            onChange={onSource}
            options={d.sources.map((s) => ({ value: s, label: SOURCE_NAMES[s] ?? s }))}
          />
        )}
      </div>
    </div>
  );
}

function ProbabilityBars({ d }: { d: MatchLive }) {
  const p = d.probabilities.at(-1);
  if (!p) return null;
  const parts = [
    { label: d.home, value: p.home, className: "bg-home" },
    { label: "Empate", value: p.draw, className: "bg-muted-foreground/40" },
    { label: d.away, value: p.away, className: "bg-away" },
  ];
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <p className="text-muted-foreground text-xs">Resultado pelo modelo ao vivo (placar, tempo, força e expulsões)</p>
      <div className="flex h-3 overflow-hidden rounded-full" aria-hidden="true">
        {parts.map((x) => (
          <div
            key={x.label}
            className={cn(x.className, "transition-[width] duration-500")}
            style={{ width: `${x.value * 100}%` }}
          />
        ))}
      </div>
      <div className="flex justify-between text-xs tabular-nums">
        {parts.map((x) => (
          <span key={x.label}>
            {x.label} {formatPct(x.value, 0)}
          </span>
        ))}
      </div>
      <p className="text-muted-foreground text-xs tabular-nums">
        Próximo gol: {d.home} {formatPct(p.next_goal_home, 0)} · {d.away} {formatPct(p.next_goal_away, 0)} · nenhum{" "}
        {formatPct(p.no_more_goals, 0)}
      </p>
    </div>
  );
}

const MATCH_TABS = [
  { value: "resumo", label: "Resumo" },
  { value: "pressao", label: "Pressão" },
  { value: "estatisticas", label: "Estatísticas" },
  { value: "eventos", label: "Eventos" },
  { value: "escalacao", label: "Escalação" },
  { value: "mercado", label: "Mercado" },
  { value: "jogadores", label: "Jogadores" },
] as const;

function MatchPanel({ matchId }: { matchId: number }) {
  const [source, setSource] = useState<string | null>(null);
  const [tab, setTab] = useState<string>("resumo");
  const query = useQuery({
    queryKey: ["live-match", matchId, source],
    queryFn: () => api<MatchLive>(`/api/live/matches/${matchId}${source ? `?source=${source}` : ""}`),
    refetchInterval: 30_000,
    placeholderData: keepPreviousData, // trocar a fonte não esvazia a tela
  });
  const live = query.data;
  const title = live
    ? `${["FT", "AET", "PEN"].includes(live.status) ? "Fim" : live.status === "HT" ? "Int" : live.minute !== null ? `${live.minute}'` : ""} ${live.home_goals ?? 0}–${live.away_goals ?? 0} ${live.home} × ${live.away} · IntelliSports`.trim()
    : null;
  useEffect(() => {
    if (!title) return;
    const previous = document.title;
    document.title = title; // placar na aba do navegador
    return () => {
      document.title = previous;
    };
  }, [title]);
  if (query.isPending)
    return (
      <div className="flex flex-col gap-3">
        <Skeleton className="h-52 w-full rounded-xl" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-72 w-full rounded-xl" />
      </div>
    );
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  const hasPitch = d.players.some((p) => p.starter && p.formation_field);
  const available = MATCH_TABS.filter(
    (t) =>
      (t.value !== "escalacao" || hasPitch) &&
      (t.value !== "mercado" || d.market) &&
      (t.value !== "jogadores" || d.players.length),
  );
  const current = available.some((t) => t.value === tab) ? tab : "resumo";
  return (
    <div className="flex flex-col gap-3">
      <Scoreboard d={d} onSource={setSource} />
      {d.alerts.length > 0 && (
        <div
          role="status"
          className="border-primary/40 bg-accent-soft/40 flex flex-col gap-1 rounded-xl border p-3 text-sm"
        >
          {d.alerts.slice(0, 3).map((a) => (
            <p key={a.id} className="flex items-start gap-2">
              <Bell className="text-primary mt-0.5 size-4 shrink-0" aria-hidden="true" /> {a.message}
            </p>
          ))}
        </div>
      )}
      <Tabs value={current} onValueChange={(v) => setTab(String(v))}>
        <TabsList className="bg-rail/95 supports-[backdrop-filter]:bg-rail/80 sticky top-[5.5rem] z-10 backdrop-blur">
          {available.map((t) => (
            <TabsTab key={t.value} value={t.value}>
              {t.label}
            </TabsTab>
          ))}
        </TabsList>
        <TabsPanel value="resumo" className="flex flex-col gap-4">
          <ProbabilityBars d={d} />
          {d.windows.length > 0 && <WindowsCard data={d} />}
          {d.probabilities.length > 0 && <ProbabilityChart data={d} />}
          <Callout tone="honest">
            Descrição, não sinal: a pressão ainda está em teste (protocolos v1 e v2) e o modelo ao vivo não gera
            apostas.
          </Callout>
        </TabsPanel>
        <TabsPanel value="pressao">
          {d.pressure.length ? <PressureChart data={d} /> : <EmptyState title="Sem fotos suficientes ainda" />}
        </TabsPanel>
        <TabsPanel value="estatisticas">
          <StatsBars data={d} />
        </TabsPanel>
        <TabsPanel value="eventos">
          <EventsList data={d} />
        </TabsPanel>
        {hasPitch && (
          <TabsPanel value="escalacao">
            <Pitch data={d} />
          </TabsPanel>
        )}
        {d.market && (
          <TabsPanel value="mercado">
            <MarketCard data={d} market={d.market} />
          </TabsPanel>
        )}
        {d.players.length > 0 && (
          <TabsPanel value="jogadores" className="grid gap-4 xl:grid-cols-2">
            {(["home", "away"] as const).map((side) => (
              <PlayersTable
                key={side}
                data={d}
                players={d.players.filter((p) => p.side === side)}
                team={side === "home" ? d.home : d.away}
                columns={PLAYER_COLUMNS.filter(
                  (c) =>
                    d.players.some((p) => p.stats[c.key] !== undefined) &&
                    (d.source === "api_football" || !["goals", "assists"].includes(c.key)),
                )}
              />
            ))}
          </TabsPanel>
        )}
      </Tabs>
    </div>
  );
}

export default function LivePage() {
  // useSearchParams pede um Suspense em volta (o jogo aberto fica na URL).
  return (
    <Suspense fallback={<LoadingState />}>
      <LivePageContent />
    </Suspense>
  );
}

function LivePageContent() {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const overview = useQuery({
    queryKey: ["live-overview"],
    queryFn: () => api<LiveOverview>("/api/live"),
    refetchInterval: 30_000,
  });
  const start = useMutation({
    mutationFn: (matchId: number) => api("/api/live/tracks", { method: "POST", body: { match_id: matchId } }),
    onSuccess: () => {
      toast.success("Acompanhamento iniciado");
      client.invalidateQueries({ queryKey: ["live-overview"] });
    },
    onError: (e) => setError(e.message),
  });
  const stop = useMutation({
    mutationFn: (trackId: number) => api(`/api/live/tracks/${trackId}/stop`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["live-overview"] }),
  });
  const board = useQuery({
    queryKey: ["live-board"],
    queryFn: () => api<LiveBoardData>("/api/live/board"),
    refetchInterval: 30_000,
    placeholderData: keepPreviousData,
  });
  const router = useRouter();
  const params = useSearchParams();
  const wide = useMediaQuery("(min-width: 1280px)");
  const param = params.get("jogo");
  const chosen = param !== null && /^\d+$/.test(param) ? Number(param) : null;
  const data = overview.data;
  const apiTracks = data?.tracks.filter((t) => t.source === "api_football") ?? [];
  const current = apiTracks.find((t) => t.status === "active") ?? apiTracks[0];
  const firstLive = board.data?.rows.find((r) => r.status === "live");
  // Tela larga: lista e jogo lado a lado (sem escolha, abre o primeiro ao vivo). Celular e tablet: o jogo abre num
  // painel em tela cheia só quando escolhido.
  const shown =
    chosen ?? (wide ? ((current?.status === "active" ? current.match_id : null) ?? firstLive?.match_id ?? null) : null);
  // Plano grátis: jogos sem coleta automática ainda precisam do botão "Acompanhar" (um por vez).
  const manual = data?.matches.filter((m) => !m.auto_source) ?? [];
  const select = (matchId: number) => router.replace(`/ao-vivo?jogo=${matchId}`, { scroll: false });
  const close = () => router.replace("/ao-vivo", { scroll: false });

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Radio}
        title="Ao vivo"
        summary="Todos os jogos de 11 competições, uma foto por minuto, com xG. Clique num jogo para ver os detalhes."
        actions={
          <Link
            href="/ao-vivo/regras"
            className="hover:bg-muted inline-flex h-10 items-center gap-2 rounded-lg border px-3 text-sm font-medium"
          >
            <Bell className="size-4" aria-hidden="true" /> Regras de alerta
          </Link>
        }
        about={
          <>
            Coletado sozinho pela API-Football Pro (cerca de 1 minuto de atraso). Premier League e Bundesliga também têm
            a Sportmonks grátis, com dados por jogador. A pressão é um índice próprio, ainda em teste (protocolos v1 e
            v2): descreve o jogo, não é sinal de aposta.
          </>
        }
      />
      <div className="grid gap-4 xl:grid-cols-[minmax(380px,520px)_minmax(0,1fr)] xl:items-start">
        <Card className="xl:sticky xl:top-[6.5rem] xl:max-h-[calc(100dvh-8rem)] xl:overflow-y-auto">
          <CardHeader>
            <CardTitle>Jogos agora</CardTitle>
            <CardDescription>Atualiza sozinho a cada 30 segundos.</CardDescription>
          </CardHeader>
          <CardContent>
            {board.isPending && (
              <div className="flex flex-col gap-2">
                {Array.from({ length: 6 }).map((_, i) => (
                  <Skeleton key={i} className="h-14 w-full" />
                ))}
              </div>
            )}
            {board.isError && <ErrorState message={board.error.message} onRetry={() => board.refetch()} />}
            {board.data && <LiveBoard data={board.data} selected={shown} onSelect={select} />}
          </CardContent>
        </Card>
        {wide && (
          <section aria-label="Jogo escolhido" className="min-w-0">
            {shown !== null ? (
              <MatchPanel key={shown} matchId={shown} />
            ) : (
              <EmptyState icon={Radio} title="Nenhum jogo escolhido">
                Escolha um jogo na lista para ver placar, pressão, estatísticas, eventos e escalação.
              </EmptyState>
            )}
          </section>
        )}
      </div>
      {!wide && (
        <Dialog.Root open={shown !== null} onOpenChange={(open) => !open && close()}>
          <Dialog.Portal>
            <Dialog.Popup className="bg-background fixed inset-0 z-50 overflow-y-auto transition-[opacity,translate] data-[ending-style]:translate-y-4 data-[ending-style]:opacity-0 data-[starting-style]:translate-y-4 data-[starting-style]:opacity-0">
              <div className="bg-rail/95 sticky top-0 z-20 flex h-14 items-center gap-2 border-b px-3 backdrop-blur">
                <Dialog.Close
                  aria-label="Voltar para a lista de jogos"
                  className="hover:bg-muted inline-flex size-10 items-center justify-center rounded-full"
                >
                  <ArrowLeft className="size-5" aria-hidden="true" />
                </Dialog.Close>
                <Dialog.Title className="text-sm font-medium">Jogo</Dialog.Title>
              </div>
              <div className="mx-auto max-w-3xl p-3 pb-10">
                {shown !== null && <MatchPanel key={shown} matchId={shown} />}
              </div>
            </Dialog.Popup>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      {(manual.length > 0 || current?.status === "active") && (
        <Card>
          <CardHeader>
            <CardTitle>Acompanhar um jogo (plano grátis)</CardTitle>
            <CardDescription>
              {data?.quota_remaining !== null && data?.quota_remaining !== undefined
                ? `Requisições restantes hoje na API-Football: ${data.quota_remaining} (zera às 21:00 de Brasília). Um jogo inteiro gasta ~60.`
                : "O saldo de requisições aparece depois da primeira coleta."}{" "}
              Status e placar da lista vêm do calendário; atualize-o no Painel se faltar algum jogo.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {overview.isPending && <LoadingState />}
            {overview.isError && <ErrorState message={overview.error.message} onRetry={() => overview.refetch()} />}
            {error && (
              <p role="alert" className="text-down text-sm">
                {error}
              </p>
            )}
            {data && data.matches.length === 0 && (
              <EmptyState title="Nenhum jogo das 5 ligas em andamento agora">
                Dá para acompanhar a partir de 15 minutos antes do apito.
              </EmptyState>
            )}
            {data && data.matches.length > 0 && (
              <ul className="divide-y">
                {manual.map((m) => (
                  <li key={m.match_id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                    <span>
                      <span className="text-muted-foreground mr-2 text-xs">{LEAGUE_NAMES[m.league]}</span>
                      <strong>{m.home}</strong> {m.home_goals ?? ""} × {m.away_goals ?? ""} <strong>{m.away}</strong>
                      <span className="text-muted-foreground ml-2 text-xs">
                        {m.status === "live" ? "ao vivo" : `começa ${formatDateTime(m.kickoff_utc)}`}
                      </span>
                    </span>
                    {m.auto_source ? (
                      <Button
                        variant={shown === m.match_id ? "default" : "outline"}
                        className="h-11"
                        onClick={() => select(m.match_id)}
                      >
                        Ver (automático)
                      </Button>
                    ) : m.tracked ? (
                      <Button variant="ghost" className="h-11" onClick={() => select(m.match_id)}>
                        Acompanhando · ver
                      </Button>
                    ) : (
                      <Button
                        variant="outline"
                        className="h-11"
                        disabled={start.isPending}
                        onClick={() => {
                          setError(null);
                          start.mutate(m.match_id);
                        }}
                      >
                        Acompanhar
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {current && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-3 text-sm">
                <span>
                  {current.status === "active" ? "Acompanhando" : "Último acompanhamento"}:{" "}
                  <strong>
                    {current.home} × {current.away}
                  </strong>{" "}
                  · {current.polls} foto(s)
                  {current.last_polled_at ? ` · última ${formatDateTime(current.last_polled_at)}` : ""}
                  {current.status === "finished" && " · terminou"}
                  {current.error_message && <span className="text-down block text-xs">{current.error_message}</span>}
                </span>
                {current.status === "active" && (
                  <Button
                    variant="outline"
                    className="h-11"
                    onClick={() => stop.mutate(current.id)}
                    disabled={stop.isPending}
                  >
                    <Square aria-hidden="true" /> Parar
                  </Button>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
