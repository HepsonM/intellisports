"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Radio, Square } from "lucide-react";
import { useState } from "react";

import { LiveBoard } from "@/components/live/live-board";
import { PageHeader } from "@/components/patterns/page-header";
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

function MatchPanel({ matchId }: { matchId: number }) {
  const [source, setSource] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["live-match", matchId, source],
    queryFn: () => api<MatchLive>(`/api/live/matches/${matchId}${source ? `?source=${source}` : ""}`),
    refetchInterval: 30_000,
    placeholderData: keepPreviousData, // trocar a fonte não esvazia a tela
  });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  const p = d.probabilities.at(-1);
  const now = d.pressure.at(-1);
  const xg = d.stats.find((s) => s.key === "xg");
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardContent className="flex flex-col items-center gap-1 py-4 text-center">
          <p className="text-muted-foreground text-xs">
            {LEAGUE_NAMES[d.league] ?? d.league} · {formatDateTime(d.kickoff_utc)}
          </p>
          <p className="font-heading text-2xl font-semibold">
            {d.home} <span className="tabular-nums">{d.home_goals ?? "–"}</span> ×{" "}
            <span className="tabular-nums">{d.away_goals ?? "–"}</span> {d.away}
          </p>
          <p className="text-sm">
            {d.minute !== null ? (
              <span className="text-primary font-semibold">
                {d.status === "FT" ? "Encerrado" : d.status === "HT" ? "Intervalo" : `${d.minute}'`}
              </span>
            ) : (
              "Aguardando a primeira foto do coletor"
            )}
            {d.last_update && (
              <span className="text-muted-foreground"> · atualizado {formatDateTime(d.last_update)}</span>
            )}
          </p>
          <p className="text-muted-foreground text-xs">
            Fonte: {SOURCE_NAMES[d.source] ?? d.source}. {d.delay_note}
          </p>
          {d.sources.length > 1 && (
            <div className="mt-1 flex gap-2" role="group" aria-label="Fonte dos dados">
              {d.sources.map((s) => (
                <Button
                  key={s}
                  variant={s === d.source ? "default" : "outline"}
                  className="h-9"
                  onClick={() => setSource(s)}
                >
                  {SOURCE_NAMES[s] ?? s}
                </Button>
              ))}
            </div>
          )}
          {(now || xg) && (
            <p className="mt-1 text-sm tabular-nums">
              {now && (
                <>
                  Pressão agora: <strong className="text-home">{now.home.toFixed(0)}</strong> ·{" "}
                  <strong className="text-away">{now.away.toFixed(0)}</strong>
                </>
              )}
              {xg && (
                <>
                  {" "}
                  · <Term id="xg">xG</Term> {fmt(xg.home_total, 2)} · {fmt(xg.away_total, 2)}
                  {xg.home_last10 !== null && ` (últimos 10': ${fmt(xg.home_last10, 2)} · ${fmt(xg.away_last10, 2)})`}
                </>
              )}
              {d.possession_recent.length > 0 && (
                <>
                  {" "}
                  · posse nos últimos 5&apos;: {fmt(d.possession_recent[d.possession_recent.length - 1][1], 0)}% ·{" "}
                  {fmt(100 - d.possession_recent[d.possession_recent.length - 1][1], 0)}%
                </>
              )}
            </p>
          )}
          {now && Math.min(now.home, now.away) < 1 && Math.max(now.home, now.away) >= 20 && (
            <p className="text-muted-foreground mt-1 text-xs">
              Pressão 0 quer dizer que o time não chutou nem teve escanteio nos últimos 10 minutos. Ele pode ter a bola
              (veja a posse) sem criar chance: o índice mede chances, não território.
            </p>
          )}
        </CardContent>
      </Card>
      {d.alerts.length > 0 && (
        <div
          role="status"
          className="border-primary bg-accent-soft/40 flex flex-col gap-1 rounded-xl border p-3 text-sm"
        >
          {d.alerts.slice(0, 3).map((a) => (
            <p key={a.id} className="flex items-start gap-2">
              <Bell className="text-primary mt-0.5 size-4 shrink-0" aria-hidden="true" /> {a.message}
            </p>
          ))}
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Gráfico de pressão</CardTitle>
          </CardHeader>
          <CardContent>
            {d.pressure.length ? <PressureChart data={d} /> : <EmptyState title="Sem fotos suficientes ainda" />}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Probabilidades ao vivo</CardTitle>
            {p && (
              <CardDescription>
                Agora: {d.home} {formatPct(p.home)} · empate {formatPct(p.draw)} · {d.away} {formatPct(p.away)} ·
                próximo gol: {d.home} {formatPct(p.next_goal_home)}, {d.away} {formatPct(p.next_goal_away)}, nenhum{" "}
                {formatPct(p.no_more_goals)}
              </CardDescription>
            )}
          </CardHeader>
          <CardContent>
            {d.probabilities.length ? <ProbabilityChart data={d} /> : <EmptyState title="Sem fotos ainda" />}
          </CardContent>
        </Card>
        {d.windows.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Resumo por período</CardTitle>
            </CardHeader>
            <CardContent>
              <WindowsCard data={d} />
            </CardContent>
          </Card>
        )}
        {d.market && <MarketCard data={d} market={d.market} />}
        <Card>
          <CardHeader>
            <CardTitle>Estatísticas</CardTitle>
          </CardHeader>
          <CardContent>
            <StatsBars data={d} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Eventos</CardTitle>
          </CardHeader>
          <CardContent>
            <EventsList data={d} />
          </CardContent>
        </Card>
      </div>
      {d.players.some((p) => p.starter && p.formation_field) && (
        <Card>
          <CardHeader>
            <CardTitle>Escalação em campo</CardTitle>
            <CardDescription>
              Titulares na posição informada pela fonte. Passe o mouse num jogador para ver os números dele no jogo.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Pitch data={d} />
          </CardContent>
        </Card>
      )}
      {d.players.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Jogadores</CardTitle>
            <CardDescription>
              Números de cada jogador no jogo até agora ({SOURCE_NAMES[d.source] ?? d.source}), ordenados por chutes.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 xl:grid-cols-2">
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
          </CardContent>
        </Card>
      )}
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
  const [selected, setSelected] = useState<number | null>(null);
  const data = overview.data;
  const apiTracks = data?.tracks.filter((t) => t.source === "api_football") ?? [];
  const current = apiTracks.find((t) => t.status === "active") ?? apiTracks[0];
  const firstLive = board.data?.rows.find((r) => r.status === "live");
  const shown = selected ?? (current?.status === "active" ? current.match_id : null) ?? firstLive?.match_id ?? null;
  // Plano grátis: jogos sem coleta automática ainda precisam do botão "Acompanhar" (um por vez).
  const manual = data?.matches.filter((m) => !m.auto_source) ?? [];
  const select = (matchId: number) => {
    setSelected(matchId);
    document.getElementById("painel-jogo")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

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
      <Card>
        <CardHeader>
          <CardTitle>Jogos agora</CardTitle>
          <CardDescription>Atualiza sozinho a cada 30 segundos.</CardDescription>
        </CardHeader>
        <CardContent>
          {board.isPending && <LoadingState />}
          {board.isError && <ErrorState message={board.error.message} onRetry={() => board.refetch()} />}
          {board.data && <LiveBoard data={board.data} selected={shown} onSelect={select} />}
        </CardContent>
      </Card>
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
                        onClick={() => setSelected(m.match_id)}
                      >
                        Ver (automático)
                      </Button>
                    ) : m.tracked ? (
                      <Button variant="ghost" className="h-11" onClick={() => setSelected(m.match_id)}>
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
      <div id="painel-jogo" className="scroll-mt-4">
        {shown !== null && <MatchPanel key={shown} matchId={shown} />}
      </div>
      <RulesCard />
    </div>
  );
}
