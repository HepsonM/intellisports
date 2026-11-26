"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NotebookPen, Rewind } from "lucide-react";
import { useCallback, useMemo, useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { type ChartColors, EChart } from "@/components/echart";
import { LabCard } from "@/components/live/lab-card";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import type { AlertRuleConfig, AlertRuleView } from "@/lib/types";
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

const MARKETS: Record<string, string> = {
  next_goal_side: "Próximo gol",
  over_main: "Mais gols",
  next_corner_side: "Próximo escanteio",
  corners_over_main: "Mais escanteios",
  cards_over_main: "Mais cartões",
  pre_over25: "Pré-jogo: mais de 2,5",
  pre_under25: "Pré-jogo: menos de 2,5",
  pre_home: "Pré-jogo: vitória",
  pre_away: "Pré-jogo: vitória",
};
const STATUS_TONE: Record<string, string> = {
  ganhou: "text-up",
  "meio ganho": "text-up",
  perdeu: "text-down",
  "meia perda": "text-down",
};
const num = (v: number, digits = 2) =>
  v.toLocaleString("pt-BR", { maximumFractionDigits: digits, minimumFractionDigits: digits });

function marketLabel(
  e: { market: string | null; line: number | null; side: string | null },
  home: string,
  away: string,
) {
  if (!e.market) return "–";
  const who = e.side === "home" ? home : e.side === "away" ? away : "";
  if (e.market === "pre_over25" || e.market === "pre_under25") return MARKETS[e.market];
  if (e.market === "over_main" || e.market === "corners_over_main" || e.market === "cards_over_main")
    return `${MARKETS[e.market]} (+${(e.line ?? 0).toLocaleString("pt-BR")})`;
  return `${MARKETS[e.market]}: ${who}`;
}

function CumulativeChart({ data }: { data: Journal }) {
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
      series: Object.entries(data.cumulative).map(([id, points]) => ({
        name: names.get(id) ?? `Regra ${id}`,
        type: "line",
        step: "end",
        showSymbol: points.length < 40,
        data: points.map((p) => [p.at, p.profit]),
      })),
    }),
    [data, names],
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

function RuleSummary({ rules }: { rules: AlertRuleView[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-muted-foreground text-left text-xs">
          <tr>
            <th className="py-1 pr-2 font-normal">Regra</th>
            <th className="px-2 text-right font-normal">Entradas</th>
            <th className="px-2 text-right font-normal">Decididas</th>
            <th className="px-2 text-right font-normal">Acerto</th>
            <th className="px-2 text-right font-normal">Mercado dava</th>
            <th className="px-2 text-right font-normal">Odd média</th>
            <th className="px-2 text-right font-normal">Lucro</th>
            <th className="px-2 text-right font-normal">ROI</th>
          </tr>
        </thead>
        <tbody>
          {rules.map((r) => (
            <tr key={r.id} className="border-t">
              <td className="py-1.5 pr-2">
                {r.name}
                {!r.active && <span className="text-muted-foreground"> (desligada)</span>}
              </td>
              <td className="px-2 text-right tabular-nums">{r.alerts}</td>
              <td className="px-2 text-right tabular-nums">{r.settled}</td>
              <td className="px-2 text-right tabular-nums">{r.settled ? formatPct(r.wins / r.settled, 0) : "–"}</td>
              <td className="px-2 text-right tabular-nums">
                {r.market_prob !== null ? formatPct(r.market_prob, 0) : "–"}
              </td>
              <td className="px-2 text-right tabular-nums">{r.avg_odd !== null ? num(r.avg_odd) : "–"}</td>
              <td
                className={cn(
                  "px-2 text-right tabular-nums",
                  r.profit > 0 ? "text-up" : r.profit < 0 ? "text-down" : "",
                )}
              >
                {r.settled ? num(r.profit) : "–"}
              </td>
              <td className="px-2 text-right tabular-nums">{r.settled ? formatPct(r.profit / r.settled, 1) : "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-muted-foreground mt-2 text-xs">
        Com menos de 100 entradas decididas, acerto e ROI são ruído. &quot;Mercado dava&quot; é a chance média que a odd
        indicava sem a margem: para a regra ter valor, o acerto precisa ficar acima dela por muito tempo.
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
    onSuccess: () => client.invalidateQueries({ queryKey: ["journal"] }),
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

export default function JournalPage() {
  const [ruleId, setRuleId] = useState<number | "all">("all");
  const [status, setStatus] = useState<string>("all");
  const query = useQuery({
    queryKey: ["journal"],
    queryFn: () => api<Journal>("/api/live/journal"),
    refetchInterval: 60_000,
  });
  const data = query.data;
  const rows = (data?.entries ?? []).filter(
    (e) => (ruleId === "all" || e.rule_id === ruleId) && (status === "all" || e.status === status),
  );
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-heading flex items-center gap-2 text-2xl font-semibold">
          <NotebookPen className="text-primary size-5" aria-hidden="true" /> Diário de entradas
        </h1>
        <p className="text-muted-foreground">
          Cada alerta disparado vira uma entrada simulada de 1 unidade, à odd ao vivo daquele minuto (odds da
          API-Football, provável bet365, só para estudo). Não é aposta: não passa pelo Agente de Risco nem mexe na
          banca. Serve para medir cada regra contra o mercado.
        </p>
      </div>
      {query.isPending && <LoadingState />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Resultado por regra</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <RuleSummary rules={data.rules} />
              <CumulativeChart data={data} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Entradas</CardTitle>
              <CardDescription>
                As mais recentes primeiro. Pendente: o jogo ainda não decidiu a entrada.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <div className="flex flex-wrap gap-2">
                <select
                  value={ruleId}
                  onChange={(e) => setRuleId(e.target.value === "all" ? "all" : Number(e.target.value))}
                  className="bg-background min-h-11 rounded-lg border px-3 text-sm"
                  aria-label="Regra"
                >
                  <option value="all">Todas as regras</option>
                  {data.rules.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </select>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value)}
                  className="bg-background min-h-11 rounded-lg border px-3 text-sm"
                  aria-label="Resultado"
                >
                  {["all", "pendente", "ganhou", "meio ganho", "devolvida", "meia perda", "perdeu", "sem odd"].map(
                    (s) => (
                      <option key={s} value={s}>
                        {s === "all" ? "Todos os resultados" : s}
                      </option>
                    ),
                  )}
                </select>
              </div>
              {rows.length === 0 ? (
                <EmptyState title="Nenhuma entrada ainda">
                  As entradas aparecem quando as regras dispararem nos jogos ao vivo.
                </EmptyState>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="text-muted-foreground text-left text-xs">
                      <tr>
                        <th className="py-1 pr-2 font-normal">Quando</th>
                        <th className="px-2 font-normal">Jogo</th>
                        <th className="px-2 font-normal">Regra</th>
                        <th className="px-2 font-normal">Entrada</th>
                        <th className="px-2 text-right font-normal">Odd</th>
                        <th className="px-2 text-right font-normal">Mercado dava</th>
                        <th className="px-2 font-normal">Resultado</th>
                        <th className="px-2 text-right font-normal">Lucro</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((e) => (
                        <tr key={e.id} className="border-t align-top">
                          <td className="py-1.5 pr-2 text-xs whitespace-nowrap">
                            {formatDateTime(e.at)}
                            <span className="text-muted-foreground block">
                              {e.minute}&apos; · {e.score}
                            </span>
                          </td>
                          <td className="px-2">
                            {e.home} × {e.away}
                            <span className="text-muted-foreground block text-xs">
                              {LEAGUE_NAMES[e.league] ?? e.league}
                            </span>
                          </td>
                          <td className="px-2 text-xs">{e.rule.replace("Modelo · ", "")}</td>
                          <td className="px-2 text-xs">{marketLabel(e, e.home, e.away)}</td>
                          <td className="px-2 text-right tabular-nums">{e.odd !== null ? num(e.odd) : "–"}</td>
                          <td className="px-2 text-right tabular-nums">
                            {e.fair !== null ? formatPct(e.fair, 0) : "–"}
                          </td>
                          <td className={cn("px-2 text-xs", STATUS_TONE[e.status])}>{e.status}</td>
                          <td
                            className={cn(
                              "px-2 text-right tabular-nums",
                              (e.profit ?? 0) > 0 ? "text-up" : (e.profit ?? 0) < 0 ? "text-down" : "",
                            )}
                          >
                            {e.profit !== null ? num(e.profit) : "–"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
          <LabCard />
          <Card>
            <CardHeader>
              <CardTitle>Replay: testar uma variação nos jogos gravados</CardTitle>
            </CardHeader>
            <CardContent>
              <ReplayCard rules={data.rules} />
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
