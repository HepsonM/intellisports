"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NotebookPen, Rewind } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useMemo, useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { type ChartColors, EChart } from "@/components/echart";
import { AlertsNow } from "@/components/live/alerts-now";
import { LabCard } from "@/components/live/lab-card";
import { Chips } from "@/components/patterns/chips";
import { PageHeader } from "@/components/patterns/page-header";
import { MetricCard } from "@/components/patterns/metric-card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { toast } from "sonner";
import { SampleBadge } from "@/components/patterns/sample-badge";
import { StatusPill } from "@/components/patterns/status-pill";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { DATE_PRESETS } from "@/lib/entries";
import { LEAGUE_NAMES } from "@/lib/football";
import { marketLabel } from "@/lib/live-markets";
import type { AlertRuleConfig, AlertRuleView } from "@/lib/types";
import { usePrefs } from "@/lib/stores";
import { cn } from "@/lib/utils";

type Entry = {
  id: number;
  at: string;
  rule_id: number;
  rule: string;
  match_id: number;
  league: string;
  home: string;
  away: string;
  minute: number;
  score: string;
  side: "home" | "away" | null;
  market: AlertRuleConfig["target"] | null;
  line: number | null;
  odd: number | null;
  fair: number | null;
  status: string;
  profit: number | null;
  decided_minute: number | null;
  decided_at: string | null;
  decided_text: string | null;
};

type Journal = {
  entries: Entry[];
  cumulative: Record<string, { at: string; profit: number }[]>;
  rules: AlertRuleView[];
};

type ReplayResult = {
  summary: {
    games: number;
    alerts: number;
    with_odds: number;
    settled: number;
    wins: number;
    hit_rate: number | null;
    profit: number;
    roi: number | null;
    avg_odd: number | null;
    market_prob: number | null;
  };
  entries: {
    match_id: number;
    minute: number;
    score: string;
    side: string | null;
    line: number | null;
    odd: number | null;
    fair: number | null;
    profit: number | null;
  }[];
  new_trial: boolean;
  trials_in_n: number;
};

const num = (v: number, digits = 2) =>
  v.toLocaleString("pt-BR", { maximumFractionDigits: digits, minimumFractionDigits: digits });

function CumulativeChart({ data, selected }: { data: Journal; selected: number | null }) {
  const names = useMemo(() => new Map(data.rules.map((r) => [String(r.id), r.name.replace("Modelo · ", "")])), [data]);
  const build = useCallback(
    (c: ChartColors) => ({
      grid: { left: 48, right: 16, top: 40, bottom: 32 },
      legend: { top: 0, type: "scroll", textStyle: { color: c.muted } },
      tooltip: { trigger: "axis", backgroundColor: c.card, borderColor: c.border, textStyle: { color: c.foreground } },
      xAxis: { type: "time", axisLabel: { color: c.muted }, splitLine: { show: false } },
      yAxis: {
        type: "value",
        name: "unidades",
        nameTextStyle: { color: c.muted },
        axisLabel: { color: c.muted },
        splitLine: { lineStyle: { color: c.border } },
      },
      series: Object.entries(data.cumulative).map(([id, points]) => {
        const faded = selected !== null && String(selected) !== id;
        return {
          name: names.get(id) ?? `Regra ${id}`,
          type: "line",
          step: "end",
          showSymbol: points.length < 40,
          z: faded ? 1 : 3,
          lineStyle: { width: !faded && selected !== null ? 3 : 1.5, opacity: faded ? 0.15 : 1 },
          itemStyle: { opacity: faded ? 0.15 : 1 },
          data: points.map((p) => [p.at, p.profit]),
        };
      }),
    }),
    [data, names, selected],
  );
  if (!Object.keys(data.cumulative).length)
    return (
      <EmptyState title="Nenhuma entrada decidida ainda">
        O gráfico aparece quando as primeiras entradas forem liquidadas.
      </EmptyState>
    );
  return (
    <div className="flex flex-col gap-2">
      <EChart build={build} height={280} label="Lucro acumulado de cada regra, em unidades" />
      <ChartGuide>
        <p>
          Cada linha é uma regra: soma o resultado de 1 unidade por entrada, à odd ao vivo do minuto do disparo. Subir é
          lucro; descer, prejuízo. Com poucas entradas, a linha anda por sorte: compare sempre com a quantidade de
          entradas da regra.
        </p>
        <p>
          A referência honesta é o mercado: uma regra só vale algo se ganhar mais vezes do que a chance que a odd dava
          (sem a <Term id="margem">margem</Term>), por muitas entradas.
        </p>
      </ChartGuide>
    </div>
  );
}

function RuleSummary({
  rules,
  selected,
  onSelect,
}: {
  rules: AlertRuleView[];
  selected: number | null;
  onSelect: (id: number | null) => void;
}) {
  const roi = (r: AlertRuleView) => (r.settled ? formatPct(r.profit / r.settled, 1) : "–");
  const tone = (r: AlertRuleView) => (r.profit > 0 ? "text-up" : r.profit < 0 ? "text-down" : "");
  return (
    <div className="flex flex-col gap-2">
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-sm">
          <thead className="text-muted-foreground text-left text-[11px] uppercase">
            <tr>
              <th className="py-1 pr-2 font-medium">Regra</th>
              <th className="px-2 text-right font-medium">Entradas</th>
              <th className="px-2 text-right font-medium">Decididas</th>
              <th className="px-2 text-right font-medium">Acerto × mercado</th>
              <th className="px-2 text-right font-medium">Odd média</th>
              <th className="px-2 text-right font-medium">Lucro</th>
              <th className="px-2 text-right font-medium">ROI</th>
            </tr>
          </thead>
          <tbody>
            {rules.map((r) => (
              <tr
                key={r.id}
                onClick={() => onSelect(selected === r.id ? null : r.id)}
                aria-selected={selected === r.id}
                className={cn(
                  "hover:bg-muted/50 cursor-pointer border-t",
                  selected === r.id && "bg-muted",
                  !r.active && "opacity-60",
                )}
              >
                <td className="py-2 pr-2">
                  {r.name.replace(/^(Modelo|Catálogo) · /, "")}
                  {!r.active && <span className="text-muted-foreground"> (desligada)</span>}
                </td>
                <td className="px-2 text-right tabular-nums">{r.alerts}</td>
                <td className="px-2 text-right">
                  <SampleBadge n={r.settled} min={100} />
                </td>
                <td className="px-2 text-right tabular-nums">
                  {r.settled ? formatPct(r.wins / r.settled, 0) : "–"} ×{" "}
                  {r.market_prob !== null ? formatPct(r.market_prob, 0) : "–"}
                </td>
                <td className="px-2 text-right tabular-nums">{r.avg_odd !== null ? num(r.avg_odd) : "–"}</td>
                <td className={cn("px-2 text-right tabular-nums", tone(r))}>{r.settled ? num(r.profit) : "–"}</td>
                <td className="px-2 text-right tabular-nums">{roi(r)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="flex flex-col gap-2 md:hidden">
        {rules.map((r) => (
          <li key={r.id}>
            <button
              type="button"
              onClick={() => onSelect(selected === r.id ? null : r.id)}
              aria-pressed={selected === r.id}
              className={cn(
                "flex w-full flex-col gap-1 rounded-xl border p-3 text-left text-sm",
                selected === r.id && "border-primary bg-muted",
                !r.active && "opacity-60",
              )}
            >
              <span className="flex items-start justify-between gap-2">
                <span className="font-medium">{r.name.replace(/^(Modelo|Catálogo) · /, "")}</span>
                <SampleBadge n={r.settled} min={100} />
              </span>
              <span className="text-muted-foreground text-xs tabular-nums">
                {r.alerts} entradas · acerto {r.settled ? formatPct(r.wins / r.settled, 0) : "–"} × mercado{" "}
                {r.market_prob !== null ? formatPct(r.market_prob, 0) : "–"} ·{" "}
                <span className={tone(r)}>ROI {roi(r)}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground text-xs">
        Toque numa regra para destacá-la no gráfico e filtrar as entradas. Com menos de 100 entradas decididas, acerto e
        ROI são ruído; &quot;mercado&quot; é a chance média que a odd indicava sem a margem.
      </p>
    </div>
  );
}

const PERIODS = [
  { days: 7, label: "7 dias" },
  { days: 14, label: "14 dias" },
  { days: 30, label: "30 dias" },
  { days: 365, label: "Tudo" },
];

const REPLAY_FIELDS: { key: keyof AlertRuleConfig; label: string; step?: number }[] = [
  { key: "minute_from", label: "Do minuto" },
  { key: "minute_to", label: "Até o minuto" },
  { key: "pressure_min", label: "Pressão acima de" },
  { key: "pressure_minutes", label: "Por minutos" },
  { key: "min_shots_on_10", label: "Chutes no gol (10')" },
  { key: "min_xg_10", label: "xG (10')", step: 0.05 },
  { key: "min_corners_10", label: "Escanteios (10')" },
  { key: "min_possession_5", label: "Posse 5' (%)" },
];

function ReplayCard({ rules: all }: { rules: AlertRuleView[] }) {
  const rules = all.filter((r) => r.config.kind !== "prelive"); // o replay é minuto a minuto: só regras ao vivo
  const client = useQueryClient();
  const [base, setBase] = useState<number | null>(rules[0]?.id ?? null);
  const baseRule = rules.find((r) => r.id === base);
  const [config, setConfig] = useState<AlertRuleConfig | null>(baseRule ? { ...baseRule.config } : null);
  const [days, setDays] = useState(30);
  const run = useMutation({
    mutationFn: () => {
      const until = new Date();
      const since = new Date(until.getTime() - days * 86_400_000);
      return api<ReplayResult>("/api/live/replay", {
        method: "POST",
        body: { config, since: since.toISOString(), until: until.toISOString() },
      });
    },
    onSuccess: (r) => {
      toast(r.new_trial ? "Replay concluído · variação nova" : "Replay concluído · variação já testada", {
        description: r.new_trial ? `Somou 1 no N: agora ${r.trials_in_n}.` : `O N não mudou: ${r.trials_in_n}.`,
      });
      client.invalidateQueries({ queryKey: ["journal"] });
    },
    onError: (e) => toast.error("Replay não rodou", { description: e.message }),
  });
  if (!config)
    return <EmptyState title="Registre uma regra primeiro">O replay parte de uma regra existente.</EmptyState>;
  const r = run.data?.summary;
  return (
    <div className="flex flex-col gap-4 text-sm">
      <p className="text-muted-foreground">
        O replay reprocessa a regra, minuto a minuto, nos jogos já gravados, usando só o que se sabia em cada minuto (e
        a odd ao vivo daquele momento). <strong>Cada variação nova soma 1 no </strong>
        <Term id="n-tentativas">N de tentativas</Term>: ajustar números até o passado dar lucro é a forma mais comum de
        se enganar. Use para explorar; quem decide é a validação em jogos novos.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          Partir da regra
          <select
            value={base ?? ""}
            onChange={(e) => {
              const id = Number(e.target.value);
              setBase(id);
              const found = rules.find((x) => x.id === id);
              if (found) setConfig({ ...found.config });
            }}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {rules.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </select>
        </label>
        <div className="flex gap-1" role="group" aria-label="Período">
          {PERIODS.map((p) => (
            <button
              key={p.days}
              type="button"
              onClick={() => setDays(p.days)}
              className={cn(
                "h-9 rounded-full border px-3 text-xs",
                days === p.days ? "bg-primary text-primary-foreground border-primary" : "hover:bg-muted",
              )}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {REPLAY_FIELDS.map((f) => (
          <label key={f.key} className="flex flex-col gap-1 text-xs">
            {f.label}
            <input
              type="number"
              step={f.step ?? 1}
              value={config[f.key] as number}
              onChange={(e) => setConfig({ ...config, [f.key]: Number(e.target.value) })}
              className="bg-background min-h-10 rounded-lg border px-2 tabular-nums"
            />
          </label>
        ))}
      </div>
      <div>
        <Button className="h-11" onClick={() => run.mutate()} disabled={run.isPending}>
          <Rewind aria-hidden="true" /> Rodar o replay
        </Button>
      </div>
      {run.isError && <p className="text-down">{run.error.message}</p>}
      {r && run.data && (
        <div className="flex flex-col gap-2 rounded-xl border p-3">
          <p className="text-muted-foreground text-xs">
            {run.data.new_trial
              ? "Variação nova: somou 1 no N"
              : "Variação já testada (ou igual a uma regra): o N não mudou"}{" "}
            · N agora: {run.data.trials_in_n}
          </p>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <p>
              <span className="text-muted-foreground block text-xs">Jogos</span>
              {r.games}
            </p>
            <p>
              <span className="text-muted-foreground block text-xs">Disparos (com odd)</span>
              {r.alerts} ({r.with_odds})
            </p>
            <p>
              <span className="text-muted-foreground block text-xs">Acerto × mercado</span>
              {r.hit_rate !== null ? formatPct(r.hit_rate, 0) : "–"} ×{" "}
              {r.market_prob !== null ? formatPct(r.market_prob, 0) : "–"}
            </p>
            <p>
              <span className="text-muted-foreground block text-xs">ROI ({r.settled} decididas)</span>
              <span className={cn(r.profit > 0 ? "text-up" : r.profit < 0 ? "text-down" : "")}>
                {r.roi !== null ? formatPct(r.roi, 1) : "–"}
              </span>
            </p>
          </div>
          {r.games === 0 && (
            <p className="text-muted-foreground text-xs">
              Ainda não há jogos encerrados gravados no período. O replay melhora a cada dia de coleta.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

type PreliveBacktest = {
  rule_id: number;
  rule: string;
  target: string;
  runs: number;
  official: {
    games_evaluated: number;
    bets: number;
    hit_rate: number | null;
    market_prob: number | null;
    avg_odd: number | null;
    roi: number | null;
    roi_ci: [number, number] | null;
    clv: Record<string, { n: number; mean: number; p: number | null }>;
    clv_reference: string;
    seasons: { season: string; bets: number; roi: number }[];
    seasons_positive: number;
    checks: { bets: boolean; clv: boolean; seasons: boolean };
    verdict: "approved" | "rejected" | "insufficient";
    run_at: string;
  } | null;
};

function PreliveBacktestCard() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["prelive-backtests"],
    queryFn: () => api<PreliveBacktest[]>("/api/live/prelive/backtests"),
  });
  const run = useMutation({
    mutationFn: (ruleId: number) => api(`/api/live/prelive/backtests/${ruleId}`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Backtest concluído", { description: "O resultado oficial ficou gravado." });
      client.invalidateQueries({ queryKey: ["prelive-backtests"] });
    },
    onError: (e) => toast.error("Backtest não rodou", { description: e.message }),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Backtest das regras pré-live (10 temporadas)</CardTitle>
        <CardDescription>
          Cada regra pré-live testada nos jogos históricos das 4 ligas europeias (desde 2016/17): frequências só com
          jogos anteriores, decisão com a odd de sexta ou terça (média das casas) e <Term id="clv">CLV</Term> contra o
          fechamento. Aprovação: 300+ apostas, CLV &gt; 0 com p &lt; 0,05 e ROI positivo em 60%+ das temporadas. O
          resultado oficial é a primeira execução; rodar de novo não o troca.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {query.isPending && <LoadingState />}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {query.data?.length === 0 && <EmptyState title="Nenhuma regra pré-live registrada" />}
        {query.data?.map((b) => {
          const r = b.official;
          const clv = r ? r.clv[r.clv_reference] : undefined;
          return (
            <div key={b.rule_id} className="flex flex-col gap-1 rounded-xl border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium">{b.rule.replace("Modelo · ", "")}</p>
                {r ? (
                  <StatusPill status={r.verdict} />
                ) : (
                  <Button
                    variant="outline"
                    className="h-9"
                    onClick={() => run.mutate(b.rule_id)}
                    disabled={run.isPending}
                  >
                    Rodar backtest
                  </Button>
                )}
              </div>
              {r && (
                <>
                  <p className="tabular-nums">
                    {r.bets} apostas em {r.games_evaluated.toLocaleString("pt-BR")} jogos · acerto{" "}
                    {r.hit_rate !== null ? formatPct(r.hit_rate, 0) : "–"} × mercado{" "}
                    {r.market_prob !== null ? formatPct(r.market_prob, 0) : "–"} ·{" "}
                    <span className={cn((r.roi ?? 0) > 0 ? "text-up" : "text-down")}>
                      ROI {r.roi !== null ? formatPct(r.roi, 1) : "–"}
                    </span>
                    {r.roi_ci && (
                      <span className="text-muted-foreground">
                        {" "}
                        (IC {formatPct(r.roi_ci[0], 1)} a {formatPct(r.roi_ci[1], 1)})
                      </span>
                    )}
                  </p>
                  <p className="text-muted-foreground text-xs tabular-nums">
                    CLV {r.clv_reference === "pinnacle" ? "Pinnacle" : "média"}:{" "}
                    {clv ? `${formatPct(clv.mean, 1)}${clv.p !== null ? ` (p ${clv.p.toFixed(3)})` : ""}` : "–"} ·
                    temporadas com lucro: {formatPct(r.seasons_positive, 0)} ·{" "}
                    {[
                      r.checks.bets ? "✓ 300+ apostas" : "✗ menos de 300 apostas",
                      r.checks.clv ? "✓ CLV" : "✗ CLV",
                      r.checks.seasons ? "✓ temporadas" : "✗ temporadas",
                    ].join(" · ")}
                  </p>
                </>
              )}
            </div>
          );
        })}
        <p className="text-muted-foreground text-xs">
          CLV negativo quer dizer que a odd de sexta era pior que o fechamento: o mercado andou contra a regra antes do
          jogo. Acerto parecido com o &quot;mercado dava&quot; quer dizer que a regra não sabe nada que a odd já não
          soubesse.
        </p>
      </CardContent>
    </Card>
  );
}

function dayLabel(iso: string) {
  const d = new Date(iso);
  return d.toLocaleDateString("pt-BR", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

function EntryCard({ e, money }: { e: Entry; money: (u: number) => string }) {
  return (
    <div className="flex flex-col gap-1 rounded-xl border p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <span className="font-medium">{e.rule.replace(/^(Modelo|Catálogo) · /, "")}</span>
        <StatusPill status={e.status} />
      </div>
      <span>
        {e.home} × {e.away}{" "}
        <span className="text-muted-foreground text-xs">· {LEAGUE_NAMES[e.league] ?? e.league}</span>
      </span>
      <span className="text-muted-foreground text-xs">
        {e.minute > 0 ? `${e.minute}' · ${e.score}` : "antes do apito"} · {marketLabel(e, e.home, e.away)}
      </span>
      <span className="flex items-center justify-between text-xs tabular-nums">
        <span>
          odd {e.odd !== null ? num(e.odd) : "–"} · mercado {e.fair !== null ? formatPct(e.fair, 0) : "–"}
        </span>
        <span className={cn("font-semibold", (e.profit ?? 0) > 0 ? "text-up" : (e.profit ?? 0) < 0 ? "text-down" : "")}>
          {e.profit !== null ? money(e.profit) : "–"}
        </span>
      </span>
      {e.decided_text && <span className="text-muted-foreground text-xs">{e.decided_text}</span>}
    </div>
  );
}

const TABS = [
  { value: "entradas", label: "Entradas" },
  { value: "regras", label: "Por regra" },
  { value: "laboratorio", label: "Laboratório" },
  { value: "replay", label: "Replay" },
] as const;

export default function JournalPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <JournalContent />
    </Suspense>
  );
}

function JournalContent() {
  const router = useRouter();
  const params = useSearchParams();
  const tabParam = params.get("aba");
  const tab = TABS.some((t) => t.value === tabParam) ? (tabParam as string) : "entradas";
  const setTab = (value: string) => router.replace(`/diario?aba=${value}`, { scroll: false });
  const stake = usePrefs((s) => s.entryStake);
  const setStake = usePrefs((s) => s.setEntryStake);
  const money = (units: number) =>
    stake ? (units * stake).toLocaleString("pt-BR", { style: "currency", currency: "BRL" }) : `${num(units)} u`;
  const regraParam = Number(params.get("regra"));
  const [ruleId, setRuleId] = useState<number | null>(
    Number.isFinite(regraParam) && regraParam > 0 ? regraParam : null,
  );
  const [status, setStatus] = useState<string>("all");
  // Período pelo dia do alerta em Brasília ("" = sem limite).
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const dayOf = (iso: string) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/Sao_Paulo" });
  const inPeriod = (iso: string) => {
    const d = dayOf(iso);
    return (!from || d >= from) && (!to || d <= to);
  };
  const preset = DATE_PRESETS.find((p) => {
    const r = p.range();
    return r ? r[0] === from && r[1] === to : !from && !to;
  })?.key;
  const query = useQuery({
    queryKey: ["journal"],
    queryFn: () => api<Journal>("/api/live/journal"),
    refetchInterval: 60_000,
    placeholderData: keepPreviousData,
  });
  const data = query.data;
  // Escopo (pedido do usuário, 19/12/2026): a conta começa do zero com as regras ativas; as desligadas ficam no
  // arquivo, consultáveis à parte. Nada é apagado.
  const [scope, setScope] = useState<"active" | "archive" | "all">("active");
  const activeIds = new Set((data?.rules ?? []).filter((r) => r.active).map((r) => r.id));
  const inScope = (id: number) => scope === "all" || (scope === "active") === activeIds.has(id);
  const scopedRules = (data?.rules ?? []).filter((r) => inScope(r.id));
  const byRule = (data?.entries ?? []).filter(
    (e) => (ruleId === null ? inScope(e.rule_id) : e.rule_id === ruleId) && inPeriod(e.at),
  );
  const rows = byRule.filter((e) => status === "all" || e.status === status);
  const decided = byRule.filter((e) => e.profit !== null);
  const wins = decided.filter((e) => (e.profit ?? 0) > 0).length;
  const fairs = decided.filter((e) => e.fair !== null).map((e) => e.fair as number);
  const profit = decided.reduce((acc, e) => acc + (e.profit ?? 0), 0);
  const days = new Map<string, Entry[]>();
  for (const e of rows) {
    const key = dayLabel(e.at);
    days.set(key, [...(days.get(key) ?? []), e]);
  }
  const selectedRule = data?.rules.find((r) => r.id === ruleId);

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={NotebookPen}
        title="Regras ao vivo (arquivo)"
        summary="Cada alerta disparado vira uma entrada simulada de 1 unidade, à odd do momento. Não é aposta."
        about={
          <>
            A odd é a ao vivo da API-Football (provável bet365, só para estudo) ou, nas regras pré-live, a média das
            casas antes do jogo. A entrada não passa pelo Agente de Risco nem mexe na banca: serve para medir cada regra
            contra o mercado. Com poucas entradas, acerto e lucro são ruído.
          </>
        }
      />
      {query.isPending && (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {(
              [
                ["active", "Regras ativas"],
                ["archive", "Arquivo (desligadas)"],
                ["all", "Todas"],
              ] as const
            ).map(([value, label]) => (
              <Button
                key={value}
                variant={scope === value ? "default" : "outline"}
                className="h-8"
                onClick={() => {
                  setScope(value);
                  setRuleId(null);
                }}
              >
                {label}
              </Button>
            ))}
            <span className="text-muted-foreground">
              {scope === "active"
                ? "A conta começa do zero com as regras ligadas hoje."
                : scope === "archive"
                  ? "Regras desligadas: o histórico delas fica guardado aqui."
                  : "Todas as regras, ligadas e desligadas."}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            <MetricCard label={selectedRule ? "Entradas da regra" : "Entradas"} value={String(byRule.length)} />
            <MetricCard label="Decididas" value={String(decided.length)}>
              <SampleBadge n={decided.length} min={100} className="mt-1 self-start" />
            </MetricCard>
            <MetricCard
              label="Acerto × mercado dava"
              value={
                decided.length
                  ? `${formatPct(wins / decided.length, 0)} × ${fairs.length ? formatPct(fairs.reduce((a, b) => a + b, 0) / fairs.length, 0) : "–"}`
                  : "–"
              }
              hint="Valor só existe se o acerto passar o mercado por muito tempo"
            />
            <MetricCard
              label={stake ? "Lucro (R$)" : "Lucro (unidades)"}
              value={decided.length ? money(profit) : "–"}
              tone={profit > 0 ? "up" : profit < 0 ? "down" : "neutral"}
            />
          </div>
          {selectedRule && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-muted-foreground">Filtrando pela regra:</span>
              <strong>{selectedRule.name.replace(/^(Modelo|Catálogo) · /, "")}</strong>
              <Button variant="ghost" className="h-8" onClick={() => setRuleId(null)}>
                Limpar
              </Button>
            </div>
          )}
          <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
            <TabsList>
              {TABS.map((t) => (
                <TabsTab key={t.value} value={t.value}>
                  {t.label}
                </TabsTab>
              ))}
            </TabsList>
            <TabsPanel value="entradas" className="flex flex-col gap-3">
              <AlertsNow />
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={ruleId ?? "all"}
                  onChange={(e) => setRuleId(e.target.value === "all" ? null : Number(e.target.value))}
                  className="bg-background min-h-10 rounded-lg border px-3 text-sm"
                  aria-label="Regra"
                >
                  <option value="all">Todas as regras</option>
                  {scopedRules.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </select>
                <label className="flex items-center gap-2 text-sm">
                  Valor por entrada
                  <select
                    value={stake ?? ""}
                    onChange={(e) => setStake(e.target.value === "" ? null : Number(e.target.value))}
                    className="bg-background min-h-10 rounded-lg border px-3 text-sm"
                  >
                    <option value="">em unidades</option>
                    {[1, 5, 10, 20, 50, 100].map((v) => (
                      <option key={v} value={v}>
                        R$ {v}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Período">
                {DATE_PRESETS.map((p) => (
                  <button
                    key={p.key}
                    type="button"
                    aria-pressed={preset === p.key}
                    onClick={() => {
                      const r = p.range();
                      setFrom(r ? r[0] : "");
                      setTo(r ? r[1] : "");
                    }}
                    className={
                      "h-8 rounded-lg border px-3 text-sm " +
                      (preset === p.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted")
                    }
                  >
                    {p.label}
                  </button>
                ))}
                <label className="flex h-8 items-center gap-2 rounded-lg border px-2 text-sm">
                  <span className="text-muted-foreground">de</span>
                  <input
                    type="date"
                    value={from}
                    onChange={(e) => setFrom(e.target.value)}
                    className="bg-transparent text-sm"
                    aria-label="Data inicial"
                  />
                </label>
                <label className="flex h-8 items-center gap-2 rounded-lg border px-2 text-sm">
                  <span className="text-muted-foreground">até</span>
                  <input
                    type="date"
                    value={to}
                    onChange={(e) => setTo(e.target.value)}
                    className="bg-transparent text-sm"
                    aria-label="Data final"
                  />
                </label>
              </div>
              <Chips
                label="Resultado"
                size="sm"
                value={status}
                onChange={setStatus}
                options={[
                  { value: "all", label: "Todos", count: byRule.length },
                  ...["pendente", "ganhou", "perdeu", "meio ganho", "meia perda", "devolvida", "sem odd"]
                    .map((st) => ({
                      value: st,
                      label: st[0].toUpperCase() + st.slice(1),
                      count: byRule.filter((e) => e.status === st).length,
                    }))
                    .filter((o) => o.count > 0),
                ]}
              />
              {rows.length === 0 ? (
                <EmptyState icon={NotebookPen} title="Nenhuma entrada aqui">
                  As entradas aparecem quando as regras dispararem nos jogos.
                </EmptyState>
              ) : (
                [...days.entries()].map(([day, list]) => (
                  <section key={day} className="flex flex-col gap-2">
                    <h3 className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
                      {day} · {list.length}
                    </h3>
                    <div className="flex flex-col gap-2 md:hidden">
                      {list.map((e) => (
                        <EntryCard key={e.id} e={e} money={money} />
                      ))}
                    </div>
                    <div className="hidden overflow-x-auto rounded-xl border md:block">
                      <table className="w-full text-sm">
                        <thead className="text-muted-foreground bg-muted/40 text-left text-[11px] uppercase">
                          <tr>
                            <th className="px-2 py-1.5 font-medium">Alerta</th>
                            <th className="px-2 font-medium">Jogo</th>
                            <th className="px-2 font-medium">Regra</th>
                            <th className="px-2 font-medium">Entrada</th>
                            <th className="px-2 text-right font-medium">Odd</th>
                            <th className="px-2 text-right font-medium">Mercado</th>
                            <th className="px-2 font-medium">Resultado</th>
                            <th className="px-2 font-medium">Decidida</th>
                            <th className="px-2 text-right font-medium">Lucro</th>
                          </tr>
                        </thead>
                        <tbody>
                          {list.map((e) => (
                            <tr key={e.id} className="border-t align-top">
                              <td className="px-2 py-2 text-xs whitespace-nowrap">
                                {new Date(e.at).toLocaleTimeString("pt-BR", {
                                  hour: "2-digit",
                                  minute: "2-digit",
                                  timeZone: "America/Sao_Paulo",
                                })}
                                <span className="text-muted-foreground block">
                                  {e.minute > 0 ? `${e.minute}' · ${e.score}` : "antes do apito"}
                                </span>
                              </td>
                              <td className="px-2 py-2">
                                {e.home} × {e.away}
                                <span className="text-muted-foreground block text-xs">
                                  {LEAGUE_NAMES[e.league] ?? e.league}
                                </span>
                              </td>
                              <td className="px-2 py-2 text-xs">{e.rule.replace(/^(Modelo|Catálogo) · /, "")}</td>
                              <td className="px-2 py-2 text-xs">{marketLabel(e, e.home, e.away)}</td>
                              <td className="px-2 py-2 text-right tabular-nums">{e.odd !== null ? num(e.odd) : "–"}</td>
                              <td className="px-2 py-2 text-right tabular-nums">
                                {e.fair !== null ? formatPct(e.fair, 0) : "–"}
                              </td>
                              <td className="px-2 py-2">
                                <StatusPill status={e.status} />
                              </td>
                              <td className="px-2 py-2 text-xs">
                                {e.decided_text ?? <span className="text-muted-foreground">aguardando o jogo</span>}
                                {e.decided_at && (
                                  <span className="text-muted-foreground block">
                                    {formatDateTime(e.decided_at)}
                                    {e.decided_minute !== null && e.minute > 0 && e.decided_minute >= e.minute
                                      ? ` · ${e.decided_minute - e.minute} min depois`
                                      : ""}
                                  </span>
                                )}
                              </td>
                              <td
                                className={cn(
                                  "px-2 py-2 text-right font-medium tabular-nums",
                                  (e.profit ?? 0) > 0 ? "text-up" : (e.profit ?? 0) < 0 ? "text-down" : "",
                                )}
                              >
                                {e.profit !== null ? money(e.profit) : "–"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                ))
              )}
            </TabsPanel>
            <TabsPanel value="regras" className="flex flex-col gap-4">
              <RuleSummary rules={scopedRules} selected={ruleId} onSelect={setRuleId} />
              <CumulativeChart data={data} selected={ruleId} />
            </TabsPanel>
            <TabsPanel value="laboratorio" className="flex flex-col gap-4">
              <LabCard />
              <PreliveBacktestCard />
            </TabsPanel>
            <TabsPanel value="replay">
              <ReplayCard rules={data.rules} />
            </TabsPanel>
          </Tabs>
        </>
      )}
    </div>
  );
}
