"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bell, Radio, Square } from "lucide-react";
import { Suspense, useState } from "react";

import { Dialog } from "@base-ui/react/dialog";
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
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import type {
  AlertRuleConfig,
  AlertRules,
  LiveBoard as LiveBoardData,
  LiveMarket,
  LiveMarketRow,
  LiveOverview,
  LivePlayer,
  LiveStat,
  MatchLive,
  PreliveRuleConfig,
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

function EventsList({ data }: { data: MatchLive }) {
  const [filter, setFilter] = useState<keyof typeof EVENT_FILTERS>("all");
  const events = data.events
    .filter((e) => filter === "all" || e.type === filter)
    .slice()
    .reverse();
  const label = (e: MatchLive["events"][number]) => {
    if (e.type === "Goal")
      return e.detail === "Own Goal" ? "Gol contra" : e.detail === "Missed Penalty" ? "Pênalti perdido" : "Gol";
    if (e.type === "Card") return e.detail.includes("Red") ? "Cartão vermelho" : "Cartão amarelo";
    if (e.type === "subst") return "Substituição";
    if (e.type === "Var") return "VAR";
    return e.type;
  };
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-1" role="tablist" aria-label="Filtrar eventos">
        {Object.entries(EVENT_FILTERS).map(([id, name]) => (
          <Button
            key={id}
            role="tab"
            aria-selected={filter === id}
            variant={filter === id ? "default" : "outline"}
            className="h-11"
            onClick={() => setFilter(id as keyof typeof EVENT_FILTERS)}
          >
            {name}
          </Button>
        ))}
      </div>
      {events.length === 0 ? (
        <p className="text-muted-foreground text-sm">Nenhum evento ainda.</p>
      ) : (
        <ul className="divide-y text-sm">
          {events.map((e, i) => (
            <li key={i} className={cn("flex gap-3 py-1.5", e.side === "away" && "flex-row-reverse text-right")}>
              <span className="text-muted-foreground w-10 shrink-0 tabular-nums">
                {e.minute}
                {e.extra ? `+${e.extra}` : ""}&apos;
              </span>
              <span>
                <strong>{label(e)}</strong> · {e.side === "home" ? data.home : data.away}
                {e.player ? ` · ${e.player}` : ""}
              </span>
            </li>
          ))}
        </ul>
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
}: {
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
                {p.name}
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

// --- Regras de alerta ----------------------------------------------------------------------------------------------

const SCORE_STATES: Record<AlertRuleConfig["score_state"], string> = {
  any: "Qualquer placar",
  level: "Empate",
  home_ahead: "Mandante vencendo",
  away_ahead: "Visitante vencendo",
  not_level: "Alguém vencendo",
};
const PRESSURE_SIDES: Record<AlertRuleConfig["pressure_side"], string> = {
  either: "Qualquer time",
  home: "Mandante",
  away: "Visitante",
  losing: "Quem está perdendo",
  none: "Sem condição de pressão",
};
const TARGETS: Record<AlertRuleConfig["target"], string> = {
  next_goal_side: "Próximo gol do time em foco",
  over_main: "Mais gols na linha principal",
  next_corner_side: "Próximo escanteio do time em foco",
  corners_over_main: "Mais escanteios na linha asiática",
  cards_over_main: "Mais cartões na linha",
  goals_limit_ft: "Over limite: mais um gol até o fim",
  goals_limit_ht: "Over limite HT: mais um gol até o intervalo",
  corners_limit_ft: "Escanteio limite: mais um até o fim",
  corners_limit_ht: "Escanteio limite HT: mais um até o intervalo",
  corners_asian_next: "Cantos asiáticos: total + 1 até o fim",
  corner_race: "Corrida aos N escanteios (time em foco)",
  pre_over25: "Mais de 2,5 gols (pré-jogo)",
  pre_under25: "Menos de 2,5 gols (pré-jogo)",
  pre_home: "Vitória do mandante (pré-jogo)",
  pre_away: "Vitória do visitante (pré-jogo)",
};

function preliveSummary(c: Partial<PreliveRuleConfig>) {
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  const parts = ["antes do apito"];
  if (c.min_over25) parts.push(`+2,5 em ${pct(c.min_over25)}+`);
  if (c.max_over25 !== undefined && c.max_over25 < 1) parts.push(`+2,5 em até ${pct(c.max_over25)}`);
  if (c.min_over15) parts.push(`+1,5 em ${pct(c.min_over15)}+`);
  if (c.min_btts) parts.push(`ambos marcam em ${pct(c.min_btts)}+`);
  if (c.min_home_win) parts.push(`mandante vence em casa ${pct(c.min_home_win)}+`);
  if (c.min_away_win) parts.push(`visitante vence fora ${pct(c.min_away_win)}+`);
  if (c.min_edge !== null && c.min_edge !== undefined) parts.push(`frequência ${pct(c.min_edge)} acima do mercado`);
  if (c.odd_min && c.odd_min > 1.01) parts.push(`odd ≥ ${c.odd_min}`);
  if (c.odd_max && c.odd_max < 100) parts.push(`odd ≤ ${c.odd_max}`);
  return parts.join(" · ");
}

const PRELIVE_TARGETS = ["pre_over25", "pre_under25", "pre_home", "pre_away"] as const;

function PreliveRuleForm({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [c, setC] = useState<PreliveRuleConfig>({
    kind: "prelive",
    leagues: [],
    target: "pre_over25",
    min_games: 16,
    min_over25: 0.7,
    max_over25: 1,
    min_over15: 0,
    min_btts: 0,
    min_home_win: 0,
    min_away_win: 0,
    min_edge: null,
    odd_min: 1.5,
    odd_max: 2.5,
  });
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => api("/api/live/rules", { method: "POST", body: { name, hypothesis, config: c } }),
    onSuccess: () => {
      toast.success("Regra registrada", { description: `${name} · soma 1 no N de tentativas.` });
      onDone();
    },
    onError: (e) => setError(e.message),
  });
  const set = <K extends keyof PreliveRuleConfig>(key: K, value: PreliveRuleConfig[K]) => setC({ ...c, [key]: value });
  const pctField = (
    key: "min_over25" | "max_over25" | "min_over15" | "min_btts" | "min_home_win" | "min_away_win",
    label: string,
    help: string,
  ) => <NumberField label={label} value={Math.round(c[key] * 100)} onChange={(v) => set(key, v / 100)} help={help} />;
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        create.mutate();
      }}
    >
      <p className="text-muted-foreground text-sm">
        Regra pré-live: avaliada uma vez por jogo, cerca de 1 hora antes do apito, quando as odds pré-jogo são gravadas.
        As frequências vêm dos últimos 10 jogos em casa do mandante e 10 fora do visitante (a tabela de Frequências).
        Também é <Term id="pre-registro">pré-registro</Term> e soma 1 no <Term id="n-tentativas">N</Term>.
      </p>
      <label className="flex flex-col gap-1 text-sm">
        Nome
        <input
          required
          minLength={3}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="bg-background min-h-11 rounded-lg border px-3"
          placeholder="Ex.: Mais de 2,5 entre times de muitos gols"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Hipótese
        <textarea
          required
          minLength={10}
          value={hypothesis}
          onChange={(e) => setHypothesis(e.target.value)}
          className="bg-background min-h-16 rounded-lg border px-3 py-2"
          placeholder="Ex.: Quando os dois times têm muitos gols nos últimos jogos, o mercado subestima o mais de 2,5."
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm">
          Mercado
          <select
            value={c.target}
            onChange={(e) => set("target", e.target.value as PreliveRuleConfig["target"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {PRELIVE_TARGETS.map((t) => (
              <option key={t} value={t}>
                {TARGETS[t]}
              </option>
            ))}
          </select>
        </label>
        <NumberField
          label="Mín. jogos na amostra (8–20)"
          value={c.min_games}
          onChange={(v) => set("min_games", v)}
          help="Somando os dois times. Menos jogos: frequência mais incerta."
        />
        {pctField("min_over25", "Mín. % de jogos com +2,5", "0 = não exige.")}
        {pctField("max_over25", "Máx. % de jogos com +2,5", "100 = não exige. Use para regras de menos gols.")}
        {pctField("min_over15", "Mín. % de jogos com +1,5", "0 = não exige.")}
        {pctField("min_btts", "Mín. % de ambos marcam", "0 = não exige.")}
        {pctField("min_home_win", "Mín. % de vitórias do mandante em casa", "0 = não exige.")}
        {pctField("min_away_win", "Mín. % de vitórias do visitante fora", "0 = não exige.")}
        <label className="flex flex-col gap-1 text-sm">
          Vantagem mínima sobre o mercado (pontos %)
          <input
            type="number"
            value={c.min_edge === null ? "" : Math.round(c.min_edge * 100)}
            placeholder="sem exigência"
            onChange={(e) => set("min_edge", e.target.value === "" ? null : Number(e.target.value) / 100)}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">
            Frequência do mercado escolhido menos a chance do mercado sem a <Term id="margem">margem</Term>.
          </span>
        </label>
        <NumberField
          label="Odd mínima"
          value={c.odd_min}
          onChange={(v) => set("odd_min", v)}
          help="Odd média das casas."
        />
        <NumberField
          label="Odd máxima"
          value={c.odd_max}
          onChange={(v) => set("odd_max", v)}
          help="Odd média das casas."
        />
      </div>
      {error && (
        <p role="alert" className="text-down text-sm">
          {error}
        </p>
      )}
      <div>
        <Button type="submit" className="h-11" disabled={create.isPending}>
          Registrar regra pré-live
        </Button>
      </div>
    </form>
  );
}
const RED_CARDS: Record<AlertRuleConfig["red_card"], string> = {
  any: "Tanto faz",
  opponent_down: "Adversário com um a menos",
  no_red: "Ninguém expulso",
};

function NumberField({
  label,
  value,
  onChange,
  help,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  help: string;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      {label}
      <input
        type="number"
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
      />
      <span className="text-muted-foreground text-xs">{help}</span>
    </label>
  );
}

function RuleForm({ defaults, onDone }: { defaults: AlertRuleConfig; onDone: () => void }) {
  const [name, setName] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [c, setC] = useState<AlertRuleConfig>({ ...defaults, minute_from: 60, minute_to: 80, score_state: "level" });
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => api("/api/live/rules", { method: "POST", body: { name, hypothesis, config: c } }),
    onSuccess: () => {
      toast.success("Regra registrada", { description: `${name} · soma 1 no N de tentativas.` });
      onDone();
    },
    onError: (e) => setError(e.message),
  });
  const set = <K extends keyof AlertRuleConfig>(key: K, value: AlertRuleConfig[K]) => setC({ ...c, [key]: value });
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        create.mutate();
      }}
    >
      <p className="text-muted-foreground text-sm">
        Registrar uma regra é um <Term id="pre-registro">pré-registro</Term>: ela soma no{" "}
        <Term id="n-tentativas">N de tentativas</Term> (regra 7) e não pode ser editada, só desligada. Escreva antes o
        que espera que ela capture.
      </p>
      <label className="flex flex-col gap-1 text-sm">
        Nome
        <input
          required
          minLength={3}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="bg-background min-h-11 rounded-lg border px-3"
          placeholder="Ex.: Pressão do mandante no empate"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Hipótese
        <textarea
          required
          minLength={10}
          value={hypothesis}
          onChange={(e) => setHypothesis(e.target.value)}
          className="bg-background min-h-16 rounded-lg border px-3 py-2"
          placeholder="Ex.: Pressão sustentada no empate, com finalizações e escanteios, antecede gol nos 15 minutos seguintes."
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <NumberField
          label="Do minuto"
          value={c.minute_from}
          onChange={(v) => set("minute_from", v)}
          help="Começo da faixa de minutos."
        />
        <NumberField
          label="Até o minuto"
          value={c.minute_to}
          onChange={(v) => set("minute_to", v)}
          help="Fim da faixa (95 = fim do jogo)."
        />
        <label className="flex flex-col gap-1 text-sm">
          Placar
          <select
            value={c.score_state}
            onChange={(e) => set("score_state", e.target.value as AlertRuleConfig["score_state"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(SCORE_STATES).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Pressão de
          <select
            value={c.pressure_side}
            onChange={(e) => set("pressure_side", e.target.value as AlertRuleConfig["pressure_side"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(PRESSURE_SIDES).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <NumberField
          label="Pressão acima de (0–100)"
          value={c.pressure_min}
          onChange={(v) => set("pressure_min", v)}
          help="Maior: menos alertas, só pressão forte. Menor: mais alertas, mais falsos."
        />
        <NumberField
          label="Por quantos minutos seguidos"
          value={c.pressure_minutes}
          onChange={(v) => set("pressure_minutes", v)}
          help="Maior: só pressão em bloco. Menor: reage a lances isolados."
        />
        <NumberField
          label="Mín. finalizações no gol (10 min)"
          value={c.min_shots_on_10}
          onChange={(v) => set("min_shots_on_10", v)}
          help="Do time pressionando. Exigir sinais juntos reduz alarmes falsos."
        />
        <NumberField
          label="Mín. escanteios (10 min)"
          value={c.min_corners_10}
          onChange={(v) => set("min_corners_10", v)}
          help="Do time pressionando, nos últimos 10 minutos."
        />
        <NumberField
          label="Mín. chutes (10 min)"
          value={c.min_shots_10}
          onChange={(v) => set("min_shots_10", v)}
          help="Todos os chutes do time em foco, inclusive para fora e bloqueados."
        />
        <NumberField
          label="Mín. xG (10 min)"
          value={c.min_xg_10}
          onChange={(v) => set("min_xg_10", v)}
          help="Qualidade das chances do time em foco. 0,3 já é uma chance clara."
        />
        <NumberField
          label="Mín. posse nos últimos 5 min (%)"
          value={c.min_possession_5}
          onChange={(v) => set("min_possession_5", v)}
          help="Território: o time em foco com a bola. 0 = não exige."
        />
        <NumberField
          label="Mín. escanteios no jogo"
          value={c.min_total_corners}
          onChange={(v) => set("min_total_corners", v)}
          help="Escanteios já batidos, somando os dois times. 0 = não exige."
        />
        <label className="flex flex-col gap-1 text-sm">
          Máx. escanteios no jogo
          <input
            type="number"
            value={c.max_total_corners ?? ""}
            placeholder="sem limite"
            onChange={(e) => set("max_total_corners", e.target.value === "" ? null : Number(e.target.value))}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">Útil na corrida: perto do número, a corrida está viva.</span>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Máx. diferença de gols
          <input
            type="number"
            value={c.max_goal_diff ?? ""}
            placeholder="sem limite"
            onChange={(e) => set("max_goal_diff", e.target.value === "" ? null : Number(e.target.value))}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">1 = empate ou um gol de diferença (jogo ainda aberto).</span>
        </label>
        {c.target === "corner_race" && (
          <NumberField
            label="Corrida a quantos escanteios"
            value={c.race_n}
            onChange={(v) => set("race_n", v)}
            help="3, 5, 7 ou 9 são os mais comuns. O time em foco precisa chegar primeiro."
          />
        )}
        <NumberField
          label="Mín. faltas no jogo (10 min)"
          value={c.min_fouls_10}
          onChange={(v) => set("min_fouls_10", v)}
          help="Somando os dois times. Jogo pegado costuma ter 5+ faltas em 10 minutos."
        />
        <NumberField
          label="Mín. cartões já mostrados"
          value={c.min_cards}
          onChange={(v) => set("min_cards", v)}
          help="Amarelos + vermelhos dos dois times até agora. 0 = não exige."
        />
        <label className="flex flex-col gap-1 text-sm">
          Máx. cartões já mostrados
          <input
            type="number"
            value={c.max_cards ?? ""}
            placeholder="sem limite"
            onChange={(e) => set("max_cards", e.target.value === "" ? null : Number(e.target.value))}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">Vazio = sem limite.</span>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Cartão vermelho
          <select
            value={c.red_card}
            onChange={(e) => set("red_card", e.target.value as AlertRuleConfig["red_card"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(RED_CARDS).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
          <span className="text-muted-foreground text-xs">Em relação ao time em foco.</span>
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={c.require_strong_pressure}
            onChange={(e) => set("require_strong_pressure", e.target.checked)}
            className="size-5"
          />
          Exigir Forte Pressão do time em foco
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Mercado para medir a regra
          <select
            value={c.target}
            onChange={(e) => set("target", e.target.value as AlertRuleConfig["target"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(TARGETS).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
          <span className="text-muted-foreground text-xs">
            No disparo, o sistema grava a odd ao vivo desse mercado e depois mostra o que a regra teria rendido.
          </span>
        </label>
        <NumberField
          label="Silêncio entre alertas (min)"
          value={c.cooldown_minutes}
          onChange={(v) => set("cooldown_minutes", v)}
          help="Depois de avisar, espera este tempo antes de avisar de novo no mesmo jogo."
        />
      </div>
      {error && (
        <p role="alert" className="text-down text-sm">
          {error}
        </p>
      )}
      <div>
        <Button type="submit" className="h-11" disabled={create.isPending}>
          Registrar regra
        </Button>
      </div>
    </form>
  );
}

function RulesCard() {
  const client = useQueryClient();
  const [creating, setCreating] = useState<"live" | "prelive" | null>(null);
  const query = useQuery({ queryKey: ["alert-rules"], queryFn: () => api<AlertRules>("/api/live/rules") });
  const toggle = useMutation({
    mutationFn: (id: number) =>
      api<{ active: boolean; name: string }>(`/api/live/rules/${id}/toggle`, { method: "POST" }),
    onSuccess: (r) => {
      toast.success(r.active ? "Regra ligada" : "Regra desligada", { description: r.name });
      client.invalidateQueries({ queryKey: ["alert-rules"] });
    },
  });
  const defaults = useMutation({
    mutationFn: () => api<unknown[]>("/api/live/rules/defaults", { method: "POST" }),
    onSuccess: (made) => {
      toast.success(`${made.length} regra(s)-modelo registrada(s)`, {
        description: "Cada uma soma 1 no N de tentativas.",
      });
      client.invalidateQueries({ queryKey: ["alert-rules"] });
    },
  });
  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else {
    const d = query.data;
    body = (
      <div className="flex flex-col gap-4">
        {d.rules.length === 0 ? (
          <EmptyState title="Nenhuma regra ainda">
            Crie a primeira, ou registre as regras-modelo (leituras comuns de analistas, ainda não testadas).
          </EmptyState>
        ) : (
          <ul className="flex flex-col gap-2">
            {d.rules.map((r) => (
              <li key={r.id} className="flex flex-wrap items-start justify-between gap-2 rounded-xl border p-3 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {r.name} {!r.active && <span className="text-muted-foreground">(desligada)</span>}
                  </p>
                  <p className="text-muted-foreground text-xs">
                    {r.config.kind === "prelive"
                      ? preliveSummary(r.config as unknown as Partial<PreliveRuleConfig>)
                      : `${r.config.minute_from}'–${r.config.minute_to}' · ${SCORE_STATES[r.config.score_state]} · ${
                          r.config.pressure_side === "none"
                            ? "sem pressão"
                            : `pressão de ${PRESSURE_SIDES[r.config.pressure_side].toLowerCase()} ≥ ${r.config.pressure_min} por ${r.config.pressure_minutes} min`
                        }`}
                  </p>
                  <p className="text-muted-foreground text-xs">
                    {r.alerts} alerta(s).{" "}
                    {r.config.kind === "prelive"
                      ? ""
                      : r.evaluated > 0
                        ? `Gol nos ${d.follow_up_minutes} min seguintes em ${r.goal_after} de ${r.evaluated} (${formatPct(r.goal_after / r.evaluated, 0)}).`
                        : "Sem jogos encerrados com alerta ainda."}
                  </p>
                  <p className="text-xs">
                    <span className="text-muted-foreground">Mercado: {TARGETS[r.target]}.</span>{" "}
                    {r.settled > 0 ? (
                      <>
                        Acertou {fmt(r.wins, 1)} de {r.settled} ({formatPct(r.wins / r.settled, 0)}
                        {r.market_prob !== null && `; o mercado dava ${formatPct(r.market_prob, 0)}`}) · odd média{" "}
                        {r.avg_odd?.toLocaleString("pt-BR", { maximumFractionDigits: 2 })} ·{" "}
                        <strong className={r.profit >= 0 ? "text-up" : "text-down"}>
                          ROI {formatPct(r.profit / r.settled, 1)}
                        </strong>{" "}
                        <span className="text-muted-foreground">
                          (1 unidade por alerta, à odd do disparo). Com menos de 100 alertas, é ruído.
                        </span>
                      </>
                    ) : (
                      <span className="text-muted-foreground">
                        {r.with_odds > 0
                          ? `${r.with_odds} alerta(s) com odd gravada, esperando o resultado.`
                          : "Nenhum alerta com odd ao vivo ainda."}
                      </span>
                    )}
                  </p>
                </div>
                <Button
                  variant="outline"
                  className="h-11"
                  onClick={() => toggle.mutate(r.id)}
                  disabled={toggle.isPending}
                >
                  {r.active ? "Desligar" : "Ligar"}
                </Button>
              </li>
            ))}
          </ul>
        )}
        {d.defaults_missing > 0 && (
          <div className="flex flex-col items-start gap-1 rounded-xl border p-3 text-sm">
            <p>
              <strong>Regras-modelo:</strong> {d.defaults_missing} ainda não registrada(s) (gols, escanteios, cartões e
              pré-live), a partir de leituras comuns de analistas. Nenhuma foi testada: cada uma soma 1 no N, e o
              resultado contra o mercado ao vivo é que vai dizer se vale algo.
            </p>
            <Button variant="outline" className="h-11" onClick={() => defaults.mutate()} disabled={defaults.isPending}>
              Registrar as regras-modelo
            </Button>
          </div>
        )}
        {creating === "live" ? (
          <RuleForm
            defaults={d.defaults}
            onDone={() => {
              setCreating(null);
              client.invalidateQueries({ queryKey: ["alert-rules"] });
            }}
          />
        ) : creating === "prelive" ? (
          <PreliveRuleForm
            onDone={() => {
              setCreating(null);
              client.invalidateQueries({ queryKey: ["alert-rules"] });
            }}
          />
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" className="h-11" onClick={() => setCreating("live")}>
              Nova regra ao vivo
            </Button>
            <Button variant="outline" className="h-11" onClick={() => setCreating("prelive")}>
              Nova regra pré-live
            </Button>
          </div>
        )}
      </div>
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bell className="text-primary size-4" aria-hidden="true" /> Regras de alerta
        </CardTitle>
        <CardDescription>
          {query.data ? `N de tentativas: ${query.data.trials_in_n} (testes do Avaliador + regras). ` : ""}O alerta é um
          aviso para olhar o jogo: não registra aposta.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}

// --- Página --------------------------------------------------------------------------------------------------------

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
      <RulesCard />
    </div>
  );
}
