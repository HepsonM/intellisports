"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  ArrowLeftRight,
  ChevronDown,
  ChevronRight,
  Crosshair,
  Flag,
  Info,
  MonitorPlay,
  TriangleAlert,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Chips } from "@/components/patterns/chips";
import { StatusPill } from "@/components/patterns/status-pill";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";

import { Pitch, WindowsCard } from "@/components/live/match-extras";
import { PressureChart, ProbabilityChart } from "@/components/live/live-charts";
import { PlayerPopover } from "@/components/live/player-card";
import { MatchStakes } from "@/components/competitions/match-stakes";
import { MatchNews } from "@/components/news/match-news";
import { EmptyState, ErrorState } from "@/components/states";
import { Term } from "@/components/term";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import { pressurePhrase } from "@/lib/games";
import type { LiveMarket, LiveMarketRow, LivePlayer, LiveStat, MatchLive } from "@/lib/types";
import { marketLabel } from "@/lib/live-markets";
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
  appm: "APPM próprio (lances de perigo/min)",
};
const SOURCE_NAMES: Record<string, string> = { api_football: "API-Football", sportmonks: "Sportmonks" };
const STAT_ORDER = [
  "appm",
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
        const digits = s.key === "xg" || s.key === "appm" ? 2 : 0;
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
        Entre parênteses: o que cada time fez nos últimos 10 minutos (o ritmo atual pesa mais que o total). No{" "}
        <Term id="appm-proprio">APPM próprio</Term>, o ritmo por minuto do jogo e dos últimos 10 minutos.
      </p>
    </div>
  );
}

// --- Eventos -------------------------------------------------------------------------------------------------------

const EVENT_FILTERS = {
  all: "Todos",
  Goal: "Gols",
  Corner: "Escanteios",
  ShotOn: "Chutes no gol",
  Card: "Cartões",
  subst: "Substituições",
} as const;

type MatchEvent = MatchLive["events"][number];
/** Um lance da linha do tempo: evento da fonte, ou escanteio e chute no gol tirados das fotos minuto a minuto. */
type Item = {
  minute: number;
  extra: number;
  side: "home" | "away";
  kind: string;
  event?: MatchEvent;
  text?: string;
  who?: string;
  gap?: boolean; // somado de um trecho sem fotos
};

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

/** Ícone do lance: bola, cartão na cor certa, troca, escanteio, chute no gol e VAR. */
function ItemIcon({ item }: { item: Item }) {
  const base = "flex size-7 shrink-0 items-center justify-center rounded-full border bg-card";
  const e = item.event;
  if (item.kind === "Corner")
    return (
      <span className={base} aria-hidden="true">
        <Flag className={cn("size-3.5", item.side === "home" ? "text-home" : "text-away")} />
      </span>
    );
  if (item.kind === "ShotOn")
    return (
      <span className={base} aria-hidden="true">
        <Crosshair className={cn("size-3.5", item.side === "home" ? "text-home" : "text-away")} />
      </span>
    );
  if (!e) return <span className={base} aria-hidden="true" />;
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

function itemsOf(data: MatchLive): Item[] {
  const items: Item[] = data.events.map((e) => ({
    minute: e.minute,
    extra: e.extra,
    side: e.side as "home" | "away",
    kind: isCancelledGoal(e) ? "Goal" : e.type,
    event: e,
  }));
  for (const a of data.actions) {
    if (a.kind === "corner") {
      items.push({
        minute: a.minute,
        extra: 0,
        side: a.side,
        kind: "Corner",
        text: a.count > 1 ? `${a.count} escanteios` : "Escanteio",
        gap: a.after_gap,
      });
    } else if (a.kind === "shot_on") {
      items.push({
        minute: a.minute,
        extra: 0,
        side: a.side,
        kind: "ShotOn",
        text: a.count > 1 ? `${a.count} chutes no gol` : "Chute no gol",
        who: a.who.join(", ") || undefined,
        gap: a.after_gap,
      });
    }
  }
  return items.sort((x, y) => x.minute - y.minute || x.extra - y.extra);
}

/**
 * Linha do tempo: o mais recente em cima, mandante à esquerda e visitante à direita da linha central (no celular,
 * tudo de um lado só, com a cor do time). Escanteios e chutes no gol vêm das fotos (o minuto é o da foto, ~1 min de
 * atraso). Tocar no nome do jogador abre o cartão do momento dele.
 */
function EventsList({ data }: { data: MatchLive }) {
  const [filter, setFilter] = useState<keyof typeof EVENT_FILTERS>("all");
  const all = itemsOf(data);
  const items = all
    .filter((x) => filter === "all" || x.kind === filter)
    .slice()
    .reverse();
  const byName = new Map(data.players.map((p) => [`${p.side}:${p.name}`, p]));
  const counts = Object.fromEntries(
    Object.keys(EVENT_FILTERS).map((k) => [k, k === "all" ? all.length : all.filter((x) => x.kind === k).length]),
  );
  const minuteText = (x: Item) => `${x.minute}${x.extra ? `+${x.extra}` : ""}'`;
  return (
    <div className="flex flex-col gap-3">
      <Chips
        label="Filtrar lances"
        size="sm"
        options={Object.entries(EVENT_FILTERS)
          .filter(([value]) => value === "all" || counts[value] > 0)
          .map(([value, label]) => ({
            value: value as keyof typeof EVENT_FILTERS,
            label,
            count: counts[value],
          }))}
        value={filter}
        onChange={setFilter}
      />
      {items.length === 0 ? (
        <p className="text-muted-foreground text-sm">Nenhum lance ainda.</p>
      ) : (
        <ol className="relative flex flex-col gap-1 text-sm">
          <span className="bg-border absolute inset-y-0 left-[3.35rem] w-px sm:left-1/2" aria-hidden="true" />
          {items.map((x, i) => {
            const e = x.event;
            // Gol contra: a fonte põe o lance do lado do time beneficiado; o jogador é do outro time.
            const ownGoal = e?.type === "Goal" && e.detail === "Own Goal";
            const name = e?.player || x.who || "";
            const player = e
              ? byName.get(`${ownGoal ? (x.side === "home" ? "away" : "home") : x.side}:${e.player}`)
              : undefined;
            const halftime = i > 0 && items[i - 1].minute > 45 && x.minute <= 45;
            const home = x.side === "home";
            const label = e
              ? eventLabel(e)
              : `${x.text ?? ""}${x.gap ? " (somado do trecho sem fotos, não foi neste minuto)" : ""}`;
            const who = name ? (
              player ? (
                <PlayerPopover p={player} data={data} className="font-medium underline-offset-2 hover:underline">
                  {name}
                </PlayerPopover>
              ) : (
                <span className="font-medium">{name}</span>
              )
            ) : null;
            const minor = !e; // escanteio e chute no gol: linha mais discreta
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
                    minor && "text-[13px] opacity-80",
                  )}
                >
                  <span className="text-muted-foreground text-right tabular-nums sm:hidden">{minuteText(x)}</span>
                  <span className={cn("hidden text-right sm:block", !home && "invisible")}>
                    <span className="block">{who ?? label}</span>
                    {who && <span className="text-muted-foreground text-xs">{label}</span>}
                  </span>
                  <span
                    className={cn(
                      "text-muted-foreground hidden text-right tabular-nums sm:block",
                      !home && "invisible",
                    )}
                  >
                    {minuteText(x)}
                  </span>
                  <span className="relative z-10 flex justify-center">
                    <ItemIcon item={x} />
                  </span>
                  <span className={cn("text-muted-foreground hidden tabular-nums sm:block", home && "invisible")}>
                    {minuteText(x)}
                  </span>
                  <span className={cn("hidden sm:block", home && "invisible")}>
                    <span className="block">{who ?? label}</span>
                    {who && <span className="text-muted-foreground text-xs">{label}</span>}
                  </span>
                  <span className="min-w-0 sm:hidden">
                    <span className="flex items-center gap-1.5">
                      <span
                        className={cn("size-2 shrink-0 rounded-full", home ? "bg-home" : "bg-away")}
                        aria-hidden="true"
                      />
                      <span className="truncate">{who ?? label}</span>
                    </span>
                    <span className="text-muted-foreground block truncate text-xs">
                      {label} · {home ? data.home : data.away}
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

// --- Jogadores, visão principal -------------------------------------------------------------------------------------

const n = (p: LivePlayer, key: string) => Number(p.stats[key] ?? 0);
const participation = (p: LivePlayer) =>
  3 * n(p, "goals") +
  2 * n(p, "assists") +
  2 * n(p, "shots_on_target") +
  n(p, "shots_total") +
  n(p, "key_passes") +
  n(p, "tackles");
const ORDERS: { key: string; label: string; score: (p: LivePlayer) => number }[] = [
  { key: "part", label: "Participação", score: participation },
  { key: "chutes", label: "Chutes", score: (p) => 2 * n(p, "shots_on_target") + n(p, "shots_total") },
  {
    key: "cartoes",
    label: "Cartões e faltas",
    score: (p) => 10 * n(p, "redcards") + 5 * n(p, "yellowcards") + n(p, "fouls"),
  },
  { key: "nota", label: "Nota", score: (p) => n(p, "rating") },
];

/** Posição pela linha da formação de quem começou ("linha:coluna"; linha 1 é o goleiro). */
function lineOf(p: LivePlayer, lines: number): string {
  if (!p.starter) return "Entraram";
  const line = Number((p.formation_field ?? "").split(":")[0]);
  if (!line) return "Titulares";
  if (line === 1) return "Goleiro";
  if (line === lines) return "Ataque";
  if (line === 2) return "Defesa";
  return "Meio";
}
const GROUP_ORDER = ["Ataque", "Meio", "Defesa", "Goleiro", "Titulares", "Entraram"];

function Shots({ p }: { p: LivePlayer }) {
  const on = n(p, "shots_on_target");
  const off = Math.max(0, n(p, "shots_total") - on);
  if (!on && !off) return null;
  return (
    <span className="tracking-tight" title={`${on} no gol, ${off} fora`}>
      {"●".repeat(Math.min(on, 6))}
      <span className="text-muted-foreground">{"○".repeat(Math.min(off, 6))}</span>
    </span>
  );
}

function PlayerMarks({ p }: { p: LivePlayer }) {
  return (
    <span className="flex flex-wrap items-center gap-x-1.5 text-xs">
      {n(p, "goals") > 0 && <span title="gols">⚽{n(p, "goals") > 1 ? `×${n(p, "goals")}` : ""}</span>}
      {n(p, "assists") > 0 && <span title="assistências">🅰{n(p, "assists") > 1 ? `×${n(p, "assists")}` : ""}</span>}
      <Shots p={p} />
      {n(p, "yellowcards") > 0 && <span title="amarelo">🟨</span>}
      {n(p, "redcards") > 0 && <span title="vermelho">🟥</span>}
      {n(p, "saves") > 0 && <span title="defesas">🧤{n(p, "saves")}</span>}
      {n(p, "tackles") >= 3 && <span className="text-muted-foreground">{n(p, "tackles")} desarmes</span>}
    </span>
  );
}

function PlayersView({ data }: { data: MatchLive }) {
  const [order, setOrder] = useState("part");
  const [full, setFull] = useState(false);
  const score = ORDERS.find((o) => o.key === order)?.score ?? participation;
  const played = data.players.filter((p) => p.starter || n(p, "minutes_played") > 0);
  const maxPart = Math.max(1, ...played.map(participation));
  const pick = (f: (p: LivePlayer) => number, label: (p: LivePlayer) => string) => {
    const best = [...played].sort((a, b) => f(b) - f(a))[0];
    return best && f(best) > 0 ? { p: best, text: label(best) } : null;
  };
  const deciding = [
    pick(
      (p) => 3 * n(p, "goals") + n(p, "assists"),
      (p) => (n(p, "goals") ? `⚽ ${n(p, "goals")} gol(s)` : `🅰 ${n(p, "assists")} assist.`),
    ),
    pick(
      (p) => 2 * n(p, "shots_on_target") + n(p, "shots_total"),
      (p) => `${n(p, "shots_total")} chutes, ${n(p, "shots_on_target")} no gol`,
    ),
    pick(
      (p) => 2 * n(p, "redcards") + n(p, "yellowcards"),
      (p) => (n(p, "redcards") ? "🟥 expulso" : "🟨 amarelo"),
    ),
    pick(
      (p) => n(p, "tackles"),
      (p) => `${n(p, "tackles")} desarmes`,
    ),
    pick(
      (p) => (n(p, "minutes_played") >= 30 ? n(p, "rating") : 0),
      (p) => `nota ${fmt(n(p, "rating"), 1)}`,
    ),
    pick(
      (p) => n(p, "saves"),
      (p) => `🧤 ${n(p, "saves")} defesas`,
    ),
  ].filter(
    (x, i, all): x is { p: LivePlayer; text: string } =>
      !!x && all.findIndex((y) => y?.p.player_id === x.p.player_id) === i,
  );
  return (
    <div className="flex flex-col gap-4">
      {deciding.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-muted-foreground text-[11px] font-semibold tracking-wider uppercase">
            Quem está decidindo
          </h3>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
            {deciding.map(({ p, text }) => (
              <div
                key={p.player_id}
                className={cn(
                  "bg-card rounded-lg border border-l-4 p-2",
                  p.side === "home" ? "border-l-home" : "border-l-away",
                )}
              >
                <PlayerPopover
                  p={p}
                  data={data}
                  className="block truncate text-left text-sm font-semibold hover:underline"
                >
                  {p.name}
                </PlayerPopover>
                <span className="text-muted-foreground block truncate text-xs">
                  {p.side === "home" ? data.home : data.away} · {text}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-muted-foreground text-xs">Ordem:</span>
        {ORDERS.map((o) => (
          <button
            key={o.key}
            type="button"
            aria-pressed={order === o.key}
            onClick={() => setOrder(o.key)}
            className={cn(
              "h-7 rounded-full border px-2.5 text-xs",
              order === o.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
            )}
          >
            {o.label}
          </button>
        ))}
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        {(["home", "away"] as const).map((side) => {
          const mine = played.filter((p) => p.side === side);
          const lines = Math.max(0, ...mine.map((p) => Number((p.formation_field ?? "").split(":")[0]) || 0));
          const groups = GROUP_ORDER.map((g) => ({
            g,
            list: mine.filter((p) => lineOf(p, lines) === g).sort((a, b) => score(b) - score(a)),
          })).filter((x) => x.list.length);
          return (
            <section key={side} className="flex flex-col gap-2">
              <h3 className="flex items-center gap-2 text-sm font-semibold">
                <span
                  className={cn("size-2.5 rounded-full", side === "home" ? "bg-home" : "bg-away")}
                  aria-hidden="true"
                />
                {side === "home" ? data.home : data.away}
                <span className="text-muted-foreground text-xs font-normal">
                  {side === "home" ? "mandante" : "visitante"}
                </span>
              </h3>
              {groups.map(({ g, list }) => (
                <div key={g} className="flex flex-col">
                  <span className="text-muted-foreground text-[10px] font-semibold tracking-wider uppercase">{g}</span>
                  {list.map((p) => (
                    <div
                      key={p.player_id}
                      className="grid grid-cols-[1.5rem_minmax(0,1fr)_4rem_2.25rem] items-center gap-2 border-b py-1.5 last:border-0"
                    >
                      <span className="text-muted-foreground text-right text-xs tabular-nums">{p.number ?? ""}</span>
                      <span className="flex min-w-0 flex-col">
                        <PlayerPopover p={p} data={data} className="truncate text-left text-sm hover:underline">
                          {p.name}
                          {!p.starter && n(p, "minutes_played") > 0 && (
                            <span className="text-muted-foreground ml-1 text-xs">⇄ {n(p, "minutes_played")} min</span>
                          )}
                        </PlayerPopover>
                        <PlayerMarks p={p} />
                      </span>
                      <span
                        className="bg-muted h-1.5 overflow-hidden rounded-full"
                        title="participação: chutes, passes para chute e desarmes"
                      >
                        <span
                          className={cn("block h-full rounded-full", side === "home" ? "bg-home" : "bg-away")}
                          style={{ width: `${(participation(p) / maxPart) * 100}%` }}
                        />
                      </span>
                      <span className="text-right text-xs tabular-nums">
                        {p.stats.rating ? fmt(n(p, "rating"), 1) : "–"}
                      </span>
                    </div>
                  ))}
                </div>
              ))}
            </section>
          );
        })}
      </div>
      <p className="text-muted-foreground text-[11px]">
        ⚽ gol · 🅰 assistência · ● chute no gol · ○ chute fora · 🟨🟥 cartões · 🧤 defesas · barra = participação
        (chutes, passes para chute, desarmes) · número à direita = nota da fonte.
      </p>
      <button
        type="button"
        onClick={() => setFull((v) => !v)}
        className="hover:bg-muted w-fit rounded-lg border px-3 py-1.5 text-sm"
        aria-expanded={full}
      >
        {full ? "Esconder a tabela completa" : "Ver todos os números (tabela completa)"}
      </button>
      {full && (
        <div className="grid gap-4 xl:grid-cols-2">
          {(["home", "away"] as const).map((side) => (
            <PlayersTable
              key={side}
              data={data}
              players={data.players.filter((p) => p.side === side)}
              team={side === "home" ? data.home : data.away}
              columns={PLAYER_COLUMNS.filter(
                (c) =>
                  data.players.some((p) => p.stats[c.key] !== undefined) &&
                  (data.source === "api_football" || !["goals", "assists"].includes(c.key)),
              )}
            />
          ))}
        </div>
      )}
    </div>
  );
}

// --- Painel do jogo ------------------------------------------------------------------------------------------------
// Redesenho de 03/12/2026 (opção B): placar com o aviso de coleta; chance agora contra o mercado antes do jogo;
// Resumo em blocos (últimos 10 minutos, momentos-chave, este jogo nos estudos); Estatísticas, Jogadores e Escalação.

const KEY_COUNTS: { key: string; label: string }[] = [
  { key: "corners", label: "Escanteios" },
  { key: "shots_on", label: "Chutes no gol" },
  { key: "shots", label: "Chutes" },
  { key: "yellow", label: "Amarelos" },
  { key: "red", label: "Vermelhos" },
];

/** Condições das regras ativas neste jogo agora (19/12/2026). Só descreve: sem odd, sem contagem regressiva, sem aviso
 * de "quase"; quem decide a entrada é o motor das regras. */
function RulesChecklist({ d }: { d: MatchLive }) {
  const rules = d.rules ?? [];
  if (rules.length === 0) return null;
  const ordered = [...rules].sort((a, b) => b.done / b.total - a.done / a.total);
  return (
    <section className="flex flex-col gap-1" aria-label="Condições das regras">
      <h3 className="text-sm font-semibold">Condições das regras agora</h3>
      <ul className="flex flex-col gap-1">
        {ordered.map((r) => {
          const team = r.side === "home" ? d.home : r.side === "away" ? d.away : null;
          return (
            <li key={r.rule_id} className="rounded-xl border">
              <details>
                <summary className="flex cursor-pointer flex-wrap items-center gap-x-2 px-3 py-2 text-sm">
                  <b>{r.name}</b>
                  <span className="text-muted-foreground text-xs tabular-nums">
                    {r.done} de {r.total}
                    {team ? ` · olhando ${team}` : ""}
                  </span>
                  {r.fired && <span className="rounded border px-1.5 text-[10px]">✓ já disparou neste jogo</span>}
                </summary>
                <ul className="flex flex-col gap-0.5 px-3 pb-2 text-xs">
                  {r.items.map(([label, ok]) => (
                    <li key={label} className={ok ? "" : "text-muted-foreground"}>
                      {ok ? "✅" : "⬜"} {label}
                    </li>
                  ))}
                </ul>
              </details>
            </li>
          );
        })}
      </ul>
      <p className="text-muted-foreground text-[11px]">
        Descreve o estado de cada condição agora. A regra só dispara com tudo cumprido e com preço na faixa dela;
        nenhuma regra provou vantagem.
      </p>
    </section>
  );
}

/** Entradas das regras ao vivo neste jogo (19/12/2026): regra, minuto, mercado, odd, chance da casa e situação. */
function EntriesBlock({ d }: { d: MatchLive }) {
  const rows = d.alerts.filter((a) => a.odd !== null && a.odd !== undefined);
  if (rows.length === 0) return null;
  const br = (v: number) => v.toFixed(2).replace(".", ",");
  return (
    <section className="flex flex-col gap-1" aria-label="Entradas deste jogo">
      <h3 className="text-sm font-semibold">Entradas deste jogo</h3>
      <ul className="flex flex-col divide-y rounded-xl border text-sm">
        {rows.map((a) => (
          <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-2 px-3 py-2">
            <span className="min-w-0">
              <b>{a.rule}</b>{" "}
              <span className="text-muted-foreground text-xs">
                aos {a.minute}&apos; ·{" "}
                {marketLabel({ market: a.market ?? null, line: a.line ?? null, side: a.side ?? null }, d.home, d.away)}{" "}
                · odd {br(a.odd as number)}
                {a.fair ? ` · a casa dava ${Math.round(a.fair * 100)}%` : ""}
              </span>
            </span>
            <span className="text-xs tabular-nums">
              {a.status}
              {a.profit !== null && a.profit !== undefined ? ` (${a.profit > 0 ? "+" : ""}${br(a.profit)} u)` : ""}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground text-[11px]">
        Entradas simuladas de 1 unidade; nenhuma regra provou vantagem.
      </p>
    </section>
  );
}

/** Os números que mais se acompanham, lado a lado, sem abrir aba (só os que a fonte entrega). */
function KeyCounts({ d }: { d: MatchLive }) {
  const rows = KEY_COUNTS.map((k) => ({ ...k, s: d.stats.find((x) => x.key === k.key) })).filter(
    (k) => k.s && (k.key !== "red" || k.s.home_total + k.s.away_total > 0),
  );
  if (!rows.length) return null;
  return (
    <div className="flex flex-wrap justify-center gap-x-5 gap-y-1 text-sm">
      {rows.map(({ key, label, s }) => (
        <span key={key} className="flex items-baseline gap-1.5 tabular-nums">
          <b className="text-home">{fmt(s!.home_total, 0)}</b>
          <span className="text-muted-foreground text-xs">{label}</span>
          <b className="text-away">{fmt(s!.away_total, 0)}</b>
        </span>
      ))}
    </div>
  );
}

const gapText = (gaps: [number, number][]) => gaps.map(([a, b]) => `${a}' a ${b}'`).join(", ");

function Scoreboard({ d, onSource }: { d: MatchLive; onSource: (s: string) => void }) {
  const status =
    d.status === "FT" || d.status === "AET" || d.status === "PEN"
      ? "finished"
      : d.status === "HT"
        ? "halftime"
        : d.minute !== null
          ? "live"
          : "scheduled";
  const gaps = d.gaps ?? [];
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
      <KeyCounts d={d} />
      {gaps.length > 0 && (
        <p className="border-warning/40 bg-warning/10 text-warning flex items-start gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs">
          <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span>
            Sem dados de {gapText(gaps)}: a coleta parou nesse trecho. Os números totais voltaram certos, mas o que
            aconteceu ali aparece somado no minuto em que a coleta voltou, e o trecho não entra nos estudos.
          </span>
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

const EARLY_MINUTES = 8;

/** Bloco 1: a chance de cada resultado agora (modelo ao vivo v2) ao lado do mercado sem margem antes do apito. */
function ChanceBlock({ d }: { d: MatchLive }) {
  const p = d.probabilities.at(-1);
  const finished = ["FT", "AET", "PEN"].includes(d.status);
  const pre = d.prematch;
  const early = !finished && (d.minute ?? 0) < EARLY_MINUTES;
  const parts = p
    ? [
        { key: "home", label: d.home, value: p.home, pre: pre?.home, className: "bg-home" },
        { key: "draw", label: "Empate", value: p.draw, pre: pre?.draw, className: "bg-muted-foreground/40" },
        { key: "away", label: d.away, value: p.away, pre: pre?.away, className: "bg-away" },
      ]
    : [];
  return (
    <section className="bg-card flex flex-col gap-2 rounded-xl border p-4 text-sm" aria-label="Chance agora">
      {p && !finished ? (
        <>
          <p className="text-muted-foreground flex items-center gap-1 text-xs">
            Chance de cada resultado agora
            <Info
              className="size-3.5"
              aria-label="Modelo ao vivo: placar, minuto, força dos times antes do jogo e expulsões. A pressão não entra."
            >
              <title>
                Modelo ao vivo: placar, minuto, força dos times antes do jogo e expulsões. A pressão não entra.
              </title>
            </Info>
          </p>
          <div className="flex h-3 overflow-hidden rounded-full" aria-hidden="true">
            {parts.map((x) => (
              <div
                key={x.key}
                className={cn(x.className, "transition-[width] duration-500")}
                style={{ width: `${x.value * 100}%` }}
              />
            ))}
          </div>
          <div className="grid grid-cols-3 gap-2 tabular-nums">
            {parts.map((x, i) => (
              <div key={x.key} className={cn("flex flex-col", i === 1 && "items-center", i === 2 && "items-end")}>
                <span className="max-w-full truncate text-xs">{x.label}</span>
                <span className="font-heading text-lg font-semibold">{formatPct(x.value, 0)}</span>
                {x.pre !== undefined && (
                  <span className="text-muted-foreground text-[11px]">antes: {formatPct(x.pre, 0)}</span>
                )}
              </div>
            ))}
          </div>
          <p className="text-muted-foreground text-xs tabular-nums">
            Próximo gol: {d.home} {formatPct(p.next_goal_home, 0)} · {d.away} {formatPct(p.next_goal_away, 0)} · sem
            mais gols {formatPct(p.no_more_goals, 0)}
          </p>
        </>
      ) : (
        pre && (
          <p className="text-muted-foreground text-xs">
            {finished ? "Antes do jogo, o" : "O"} mercado sem margem ({pre.book}): {d.home} {formatPct(pre.home, 0)} ·
            empate {formatPct(pre.draw, 0)} · {d.away} {formatPct(pre.away, 0)}.
          </p>
        )
      )}
      {!p && !pre && <p className="text-muted-foreground text-xs">Sem odds antes do jogo: a chance não é calculada.</p>}
      {pre && p && !finished && (
        <p className="text-muted-foreground text-[11px]">
          &quot;Antes&quot;: o mercado sem margem ({pre.book}) perto do apito. A diferença vem do placar, do relógio e
          das expulsões, não é valor.
        </p>
      )}
      {!early && d.probabilities.length > 1 && (
        <details className="border-t pt-2">
          <summary className="text-muted-foreground cursor-pointer text-xs">Ver como a chance andou no jogo</summary>
          <div className="pt-2">
            <ProbabilityChart data={d} />
          </div>
        </details>
      )}
    </section>
  );
}

const LAST10_STATS: { key: string; label: string; digits?: number }[] = [
  { key: "appm", label: "APPM próprio", digits: 2 },
  { key: "shots", label: "Chutes" },
  { key: "shots_on", label: "No gol" },
  { key: "corners", label: "Escanteios" },
  { key: "xg", label: "xG", digits: 2 },
];

/** Bloco 2: os últimos 10 minutos (frase da pressão, números do trecho e o gráfico). */
function Last10Block({ d }: { d: MatchLive }) {
  const last = d.pressure.at(-1);
  const phrase = last ? pressurePhrase(d, [last.home, last.away]) : null;
  const rows = LAST10_STATS.map((s) => ({ ...s, v: d.stats.find((x) => x.key === s.key) })).filter(
    (s) => s.v && s.v.home_last10 !== null && s.v.away_last10 !== null,
  );
  const recentPossession = d.possession_recent.at(-1)?.[1] ?? null;
  const totalPossession = d.stats.find((x) => x.key === "possession" && x.home_total + x.away_total > 0);
  return (
    <section className="flex flex-col gap-2" aria-label="Últimos 10 minutos">
      <h3 className="text-sm font-semibold">Últimos 10 minutos</h3>
      {phrase ? (
        <p
          className="text-sm"
          title={last ? `Índice de pressão ${last.home.toFixed(0)} × ${last.away.toFixed(0)} (0–100, em teste)` : ""}
        >
          <b>{phrase}</b>
          <span className="text-muted-foreground text-xs">
            {" "}
            · índice de pressão em teste: descreve o jogo, não prevê gol
          </span>
        </p>
      ) : null}
      {rows.length > 0 ? (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          {rows.map((s) => (
            <div key={s.key} className="bg-card rounded-lg border px-2 py-1.5 text-center">
              <span className="text-muted-foreground block text-[11px]">
                {s.key === "xg" ? (
                  <Term id="xg">xG</Term>
                ) : s.key === "appm" ? (
                  <Term id="appm-proprio">APPM próprio</Term>
                ) : (
                  s.label
                )}
              </span>
              <span className="font-heading text-base font-semibold tabular-nums">
                <span className="text-home">{fmt(s.v!.home_last10, s.digits ?? 0)}</span>
                <span className="text-muted-foreground mx-1 text-xs">×</span>
                <span className="text-away">{fmt(s.v!.away_last10, s.digits ?? 0)}</span>
              </span>
            </div>
          ))}
          {recentPossession !== null || totalPossession ? (
            <div
              className="bg-card rounded-lg border px-2 py-1.5 text-center"
              title="Posse dos últimos ~5 minutos; embaixo, a do jogo inteiro"
            >
              <span className="text-muted-foreground block text-[11px]">Posse recente</span>
              {recentPossession !== null ? (
                <span className="font-heading text-base font-semibold tabular-nums">
                  <span className="text-home">{recentPossession.toFixed(0)}%</span>
                  <span className="text-muted-foreground mx-1 text-xs">×</span>
                  <span className="text-away">{(100 - recentPossession).toFixed(0)}%</span>
                </span>
              ) : (
                <span className="text-muted-foreground text-base">–</span>
              )}
              {totalPossession ? (
                <span className="text-muted-foreground block text-[10px] tabular-nums">
                  no jogo {totalPossession.home_total.toFixed(0)}% × {totalPossession.away_total.toFixed(0)}%
                </span>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : (
        <p className="text-muted-foreground text-xs">
          Sem dados dos últimos 10 minutos (faltam fotos nesse trecho ou o jogo ainda não chegou lá).
        </p>
      )}
      {d.pressure.length > 0 && <PressureChart data={d} />}
    </section>
  );
}

/** Lances que mudam o jogo: gols (e anulados), pênalti perdido, vermelhos e VAR. */
const isKeyMoment = (e: MatchEvent) =>
  e.type === "Goal" || e.type === "Var" || (e.type === "Card" && e.detail.includes("Red"));

/** Bloco 3: momentos-chave, com a linha do tempo completa (escanteios, chutes, cartões, trocas) ao abrir. */
function MomentsBlock({ d }: { d: MatchLive }) {
  const [all, setAll] = useState(false);
  const key = d.events.filter(isKeyMoment).slice().reverse();
  const total = itemsOf(d).length;
  return (
    <section className="flex flex-col gap-2" aria-label="Momentos-chave">
      <h3 className="text-sm font-semibold">Momentos-chave</h3>
      {!all &&
        (key.length === 0 ? (
          <p className="text-muted-foreground text-sm">Nenhum gol, expulsão ou revisão do VAR até agora.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {key.map((e, i) => {
              const own = e.type === "Goal" && e.detail === "Own Goal";
              return (
                <li key={i} className="flex items-center gap-2">
                  <span className="text-muted-foreground w-10 text-right tabular-nums">
                    {e.minute}
                    {e.extra ? `+${e.extra}` : ""}&apos;
                  </span>
                  <ItemIcon
                    item={{ minute: e.minute, extra: e.extra, side: e.side as "home" | "away", kind: e.type, event: e }}
                  />
                  <span
                    className={cn("size-2 shrink-0 rounded-full", e.side === "home" ? "bg-home" : "bg-away")}
                    aria-hidden="true"
                  />
                  <span className="min-w-0">
                    <span className="font-medium">{eventLabel(e)}</span>
                    {e.player && <span> · {e.player}</span>}
                    <span className="text-muted-foreground text-xs">
                      {" "}
                      · {e.side === "home" ? d.home : d.away}
                      {own ? " (a favor)" : ""}
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
        ))}
      {total > 0 && (
        <button
          type="button"
          onClick={() => setAll((v) => !v)}
          aria-expanded={all}
          className="text-primary w-fit text-sm hover:underline"
        >
          {all ? "Ver só os momentos-chave" : `Ver todos os lances (${total}): escanteios, chutes, cartões e trocas`}
        </button>
      )}
      {all && <EventsList data={d} />}
    </section>
  );
}

type LiveStudies = {
  studies: { key: string; name: string; applies: boolean; why: string; progress: string }[];
  counts: { journal: number; study: number; multiple: number };
  gaps: [number, number][];
  gap_note: string;
  rules_note: string;
};

/** Bloco 4: em quais estudos o jogo entra e quanto já rendeu de amostra. Nada de resultado: os estudos estão lacrados. */
function StudiesBlock({ matchId }: { matchId: number }) {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ["live-studies", matchId],
    queryFn: () => api<LiveStudies>(`/api/live/matches/${matchId}/studies`),
    enabled: open,
    refetchInterval: open ? 60_000 : false,
  });
  const s = query.data;
  return (
    <section className="bg-card rounded-xl border" aria-label="Este jogo nos estudos">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-4 py-3 text-left text-sm font-semibold"
      >
        {open ? <ChevronDown className="size-4" aria-hidden /> : <ChevronRight className="size-4" aria-hidden />}
        Este jogo nos estudos
        <span className="text-muted-foreground text-xs font-normal">só participação; resultados lacrados</span>
      </button>
      {open && (
        <div className="flex flex-col gap-3 border-t px-4 py-3 text-sm">
          {query.isPending && <Skeleton className="h-20 w-full" />}
          {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
          {s && (
            <>
              <ul className="flex flex-col gap-2">
                {s.studies.map((x) => (
                  <li key={x.key} className="flex flex-col">
                    <span className="flex items-center gap-2">
                      <span
                        className={cn("size-2 rounded-full", x.applies ? "bg-primary" : "bg-muted-foreground/40")}
                        aria-hidden="true"
                      />
                      <span className="font-medium">{x.name}</span>
                      <span className="text-muted-foreground text-xs">{x.applies ? "entra" : "não entra"}</span>
                    </span>
                    <span className="text-muted-foreground pl-4 text-xs">{x.applies ? x.progress : x.why}</span>
                  </li>
                ))}
              </ul>
              <p className="text-muted-foreground text-xs">
                Anotações neste jogo: {s.counts.journal} no Diário, {s.counts.study} de estudos (pré-jogo),{" "}
                {s.counts.multiple} em Múltiplas.{" "}
                <Link href={`/jogo?id=${matchId}`} className="text-primary hover:underline">
                  Ver na página do jogo
                </Link>
              </p>
              {s.gap_note && <p className="text-warning text-xs">⚠ {s.gap_note}</p>}
              <p className="text-muted-foreground text-xs">{s.rules_note}</p>
            </>
          )}
        </div>
      )}
    </section>
  );
}

const MATCH_TABS = [
  { value: "resumo", label: "Resumo" },
  { value: "estatisticas", label: "Estatísticas" },
  { value: "jogadores", label: "Jogadores" },
  { value: "escalacao", label: "Escalação" },
  { value: "mercado", label: "Mercado (depois do jogo)" },
] as const;

/** Um jogo ao vivo: placar e chance agora no topo; Resumo em blocos, Estatísticas, Jogadores e Escalação. */
export function MatchPanel({
  matchId,
  gameLink = true,
  showMarket = false,
}: {
  matchId: number;
  gameLink?: boolean;
  showMarket?: boolean; // odds ao vivo da casa: só depois do apito, na página do jogo (nunca na tela Ao vivo)
}) {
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
  const finished = ["FT", "AET", "PEN"].includes(d.status);
  const marketTab = showMarket && finished && Boolean(d.market);
  const early = !finished && (d.minute ?? 0) < EARLY_MINUTES;
  const available = MATCH_TABS.filter(
    (t) => (t.value !== "jogadores" || d.players.length > 0) && (t.value !== "mercado" || marketTab),
  );
  const current = available.some((t) => t.value === tab) ? tab : "resumo";
  return (
    <div className="flex flex-col gap-3">
      <Scoreboard d={d} onSource={setSource} />
      {gameLink && (
        <Link href={`/jogo?id=${matchId}`} className="text-primary w-fit text-sm hover:underline">
          Abrir o jogo completo (pré-jogo, anotações, notícias) ›
        </Link>
      )}
      <ChanceBlock d={d} />
      <Tabs value={current} onValueChange={(v) => setTab(String(v))}>
        <TabsList className="bg-rail/95 supports-[backdrop-filter]:bg-rail/80 sticky top-[5.5rem] z-10 backdrop-blur">
          {available.map((t) => (
            <TabsTab key={t.value} value={t.value}>
              {t.label}
            </TabsTab>
          ))}
        </TabsList>
        <TabsPanel value="resumo" className="flex flex-col gap-5">
          {early ? (
            <p className="text-muted-foreground text-sm">
              O jogo começou há pouco: a leitura dos últimos 10 minutos aparece a partir dos {EARLY_MINUTES} minutos.
            </p>
          ) : (
            !finished && <Last10Block d={d} />
          )}
          {finished && d.pressure.length > 0 && (
            <section className="flex flex-col gap-1">
              <h3 className="text-sm font-semibold">Pressão ao longo do jogo</h3>
              <PressureChart data={d} />
            </section>
          )}
          <RulesChecklist d={d} />
          <EntriesBlock d={d} />
          <MomentsBlock d={d} />
          <StudiesBlock matchId={matchId} />
        </TabsPanel>
        <TabsPanel value="estatisticas" className="flex flex-col gap-6">
          <StatsBars data={d} />
          {d.windows.length > 0 && <WindowsCard data={d} />}
        </TabsPanel>
        {d.players.length > 0 && (
          <TabsPanel value="jogadores">
            <PlayersView data={d} />
          </TabsPanel>
        )}
        <TabsPanel value="escalacao" className="flex flex-col gap-4">
          {hasPitch ? (
            <Pitch data={d} />
          ) : (
            <p className="text-muted-foreground text-sm">A escalação ainda não saiu na fonte.</p>
          )}
          <MatchNews matchId={matchId} />
          <MatchStakes matchId={matchId} league={d.league} />
        </TabsPanel>
        {marketTab && d.market && (
          <TabsPanel value="mercado">
            <MarketCard data={d} market={d.market} />
          </TabsPanel>
        )}
      </Tabs>
    </div>
  );
}
