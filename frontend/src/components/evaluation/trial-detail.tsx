"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ChevronLeft, Play, XCircle } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { type ChartColors, EChart } from "@/components/echart";
import { VerdictBadge } from "@/components/evaluation/verdict-badge";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { BOOKMAKER_NAMES, LEAGUE_NAMES, MARKET_NAMES } from "@/lib/football";
import type { BettingReport, BreakdownRow, ForecastSection, RunView, TrialDetail, TrialReport } from "@/lib/types";
import { cn } from "@/lib/utils";

const RUN_STATUS: Record<RunView["status"], string> = {
  running: "Rodando",
  done: "Concluída",
  error: "Erro",
  invalid: "Invalidada",
};
const BENCHMARK_LABELS: Record<string, string> = {
  pre_closing_market_avg: "Mercado no momento da decisão (média, sexta/terça)",
  closing_pinnacle: "Fechamento da Pinnacle",
};

function signed(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined) return "–";
  return `${value > 0 ? "+" : ""}${formatPct(value, digits)}`;
}

function num(value: number | null | undefined, digits = 2) {
  if (value === null || value === undefined) return "–";
  return value.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function Metric({ label, value, hint, tone }: { label: React.ReactNode; value: string; hint?: string; tone?: "down" }) {
  return (
    <div className="rounded-xl border p-3">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className={cn("font-heading text-2xl font-semibold tabular-nums", tone === "down" && "text-down")}>{value}</p>
      {hint && <p className="text-muted-foreground text-xs">{hint}</p>}
    </div>
  );
}

function BankrollChart({ points }: { points: [string, number][] }) {
  const build = useCallback(
    (c: ChartColors) => ({
      grid: { left: 56, right: 16, top: 16, bottom: 40 },
      tooltip: {
        trigger: "axis",
        backgroundColor: c.card,
        borderColor: c.border,
        textStyle: { color: c.foreground },
        valueFormatter: (v: number) => v.toLocaleString("pt-BR", { maximumFractionDigits: 0 }),
      },
      xAxis: { type: "time", axisLine: { lineStyle: { color: c.border } }, axisLabel: { color: c.muted } },
      yAxis: {
        type: "value",
        scale: true,
        splitLine: { lineStyle: { color: c.border } },
        axisLabel: { color: c.muted },
      },
      series: [
        {
          type: "line",
          name: "Banca",
          showSymbol: false,
          data: points,
          lineStyle: { color: c.primary, width: 2 },
          markLine: {
            silent: true,
            symbol: "none",
            label: { color: c.muted, formatter: "banca inicial" },
            lineStyle: { color: c.muted, type: "dashed" },
            data: [{ yAxis: 1000 }],
          },
        },
      ],
    }),
    [points],
  );
  return <EChart build={build} label="Evolução da banca fictícia ao longo do teste" />;
}

function CalibrationChart({ section }: { section: ForecastSection }) {
  const build = useCallback(
    (c: ChartColors) => ({
      grid: { left: 56, right: 16, top: 16, bottom: 48 },
      tooltip: {
        trigger: "item",
        backgroundColor: c.card,
        borderColor: c.border,
        textStyle: { color: c.foreground },
        formatter: (p: { value: [number, number, number] }) =>
          `Previsto ${formatPct(p.value[0], 1)} · aconteceu ${formatPct(p.value[1], 1)} · ${p.value[2]} casos`,
      },
      xAxis: {
        type: "value",
        min: 0,
        max: 1,
        name: "Probabilidade prevista",
        nameLocation: "middle",
        nameGap: 28,
        nameTextStyle: { color: c.muted },
        axisLabel: { color: c.muted, formatter: (v: number) => formatPct(v, 0) },
        splitLine: { lineStyle: { color: c.border } },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 1,
        axisLabel: { color: c.muted, formatter: (v: number) => formatPct(v, 0) },
        splitLine: { lineStyle: { color: c.border } },
      },
      series: [
        {
          type: "line",
          data: [
            [0, 0],
            [1, 1],
          ],
          showSymbol: false,
          silent: true,
          lineStyle: { color: c.muted, type: "dashed" },
        },
        {
          type: "scatter",
          data: section.calibration.map((b) => [b.predicted, b.observed, b.n]),
          symbolSize: (v: [number, number, number]) => Math.max(6, Math.min(22, Math.sqrt(v[2]) / 3)),
          itemStyle: { color: c.primary },
        },
      ],
    }),
    [section],
  );
  return <EChart build={build} label="Curva de calibração: probabilidade prevista contra frequência observada" />;
}

function Breakdown({ rows, label }: { rows: BreakdownRow[]; label: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-sm">
        <caption className="sr-only">{label}</caption>
        <thead className="text-muted-foreground text-xs">
          <tr className="border-b">
            <th scope="col" className="px-2 py-2 text-left">
              {label}
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              Apostas
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              Lucro
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              ROI
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              CLV (Pinnacle)
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className="border-b last:border-0">
              <th scope="row" className="px-2 py-1.5 text-left font-medium">
                {LEAGUE_NAMES[r.key] ?? MARKET_NAMES[r.key] ?? r.key}
              </th>
              <td className="px-2 py-1.5 text-right tabular-nums">{r.bets}</td>
              <td className={cn("px-2 py-1.5 text-right tabular-nums", r.profit < 0 && "text-down")}>
                {num(r.profit, 0)}
              </td>
              <td className={cn("px-2 py-1.5 text-right tabular-nums", (r.roi ?? 0) < 0 && "text-down")}>
                {signed(r.roi)}
              </td>
              <td className={cn("px-2 py-1.5 text-right tabular-nums", (r.clv_pinnacle ?? 0) < 0 && "text-down")}>
                {signed(r.clv_pinnacle, 2)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const BREAKDOWNS: { key: keyof BettingReport; label: string }[] = [
  { key: "by_season", label: "Temporada" },
  { key: "by_league", label: "Liga" },
  { key: "by_market", label: "Mercado" },
  { key: "by_odds_band", label: "Faixa de odds" },
  { key: "by_stretch", label: "Momento da temporada" },
];

function BettingSection({ betting }: { betting: BettingReport }) {
  const [tab, setTab] = useState<keyof BettingReport>("by_season");
  if (!betting.bets) {
    return (
      <EmptyState title="Nenhuma aposta">
        A regra de aposta não encontrou nenhuma oportunidade. No controle &quot;o próprio mercado&quot;, isso é o
        esperado: contra o próprio preço, o valor é sempre a margem negativa.
      </EmptyState>
    );
  }
  const rows = (betting[tab] as BreakdownRow[] | undefined) ?? [];
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Metric
          label="Apostas"
          value={betting.bets.toLocaleString("pt-BR")}
          hint={`odd média ${num(betting.average_odd)}`}
        />
        <Metric
          label={<Term id="roi">ROI</Term>}
          value={signed(betting.roi)}
          tone={(betting.roi ?? 0) < 0 ? "down" : undefined}
          hint={betting.roi_ci ? `IC 95%: ${signed(betting.roi_ci[0])} a ${signed(betting.roi_ci[1])}` : undefined}
        />
        <Metric
          label={<Term id="sharpe-deflacionado">Sharpe deflacionado</Term>}
          value={num(betting.dsr)}
          hint={`N = ${betting.trials ?? "–"} · mínimo para aprovar 0,95`}
        />
        <Metric
          label={<Term id="drawdown">Queda máxima</Term>}
          value={formatPct(betting.max_drawdown ?? 0, 0)}
          tone={(betting.max_drawdown ?? 0) > 0.15 ? "down" : undefined}
          hint={
            betting.ruined_at
              ? `banca quebrou em ${formatDateTime(betting.ruined_at)}`
              : `banca final ${num(betting.final_bankroll, 0)} de 1.000`
          }
        />
      </div>

      <div>
        <h3 className="mb-2 font-medium">
          <Term id="clv">CLV</Term> por referência de fechamento
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <caption className="sr-only">CLV contra cada referência</caption>
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b">
                <th scope="col" className="px-2 py-2 text-left">
                  Referência
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  Apostas comparáveis
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  CLV médio
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  % com CLV positivo
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  p (média &gt; 0)
                </th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(betting.clv ?? {}).map(([ref, s]) => (
                <tr key={ref} className="border-b last:border-0">
                  <th scope="row" className="px-2 py-1.5 text-left font-medium">
                    {BOOKMAKER_NAMES[ref] ?? ref}
                  </th>
                  <td className="px-2 py-1.5 text-right tabular-nums">{s.n.toLocaleString("pt-BR")}</td>
                  <td className={cn("px-2 py-1.5 text-right tabular-nums", s.mean < 0 && "text-down")}>
                    {signed(s.mean, 2)}
                  </td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{formatPct(s.positive_share, 0)}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{s.p === null ? "–" : num(s.p, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {betting.bankroll && betting.bankroll.length > 1 && (
        <div>
          <h3 className="mb-2 font-medium">
            <Term id="banca-ficticia">Banca fictícia</Term> ao longo do teste
          </h3>
          <BankrollChart points={betting.bankroll} />
          <ChartGuide>
            <p>
              A linha é o saldo depois de cada aposta liquidada, começando em 1.000 unidades. A linha tracejada é a
              banca inicial. Cada aposta segue os tetos do sistema: no máximo 1% da banca e 1/4 de Kelly.
            </p>
            <p>
              Se a banca não cobre mais nem uma aposta, ela <Term id="quebra-banca">quebrou</Term> e o teste para de
              apostar. Uma linha que cai de forma constante é o custo da margem: quem aposta sem vantagem perde devagar
              e sempre.
            </p>
          </ChartGuide>
        </div>
      )}

      <div>
        <div role="tablist" aria-label="Recorte" className="mb-2 flex flex-wrap gap-1">
          {BREAKDOWNS.map((b) => (
            <button
              key={b.key}
              type="button"
              role="tab"
              aria-selected={tab === b.key}
              onClick={() => setTab(b.key)}
              className={cn(
                "min-h-11 rounded-lg px-3 text-sm font-medium",
                tab === b.key ? "bg-accent-soft text-primary" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {b.label}
            </button>
          ))}
        </div>
        <Breakdown rows={rows} label={BREAKDOWNS.find((b) => b.key === tab)?.label ?? ""} />
      </div>
    </div>
  );
}

function ForecastSectionView({ market, section }: { market: string; section: ForecastSection }) {
  return (
    <div className="flex flex-col gap-3">
      <h3 className="font-medium">
        {MARKET_NAMES[market] ?? market} · {section.n.toLocaleString("pt-BR")} jogos
      </h3>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[620px] text-sm">
          <caption className="sr-only">Qualidade das probabilidades: modelo contra o mercado</caption>
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b">
              <th scope="col" className="px-2 py-2 text-left">
                Comparado com
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                Jogos
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                <Term id="log-loss">Log loss</Term> modelo
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                Log loss mercado
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                Diferença (IC 95%)
              </th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(section.benchmarks).map(([name, b]) => (
              <tr key={name} className="border-b last:border-0">
                <th scope="row" className="px-2 py-1.5 text-left font-medium">
                  {BENCHMARK_LABELS[name] ?? name}
                </th>
                <td className="px-2 py-1.5 text-right tabular-nums">{b.n.toLocaleString("pt-BR")}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{num(b.model_log_loss, 4)}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{num(b.log_loss, 4)}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">
                  {b.log_loss_diff
                    ? `${num(b.log_loss_diff[0], 4)} (${num(b.log_loss_diff[1], 4)} a ${num(b.log_loss_diff[2], 4)})`
                    : "–"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {section.calibration.length > 0 && (
        <>
          <CalibrationChart section={section} />
          <ChartGuide>
            <p>
              Cada ponto junta as previsões de uma faixa (ex.: tudo o que o modelo disse ter entre 40% e 50% de chance)
              e mostra quantas vezes aquilo aconteceu de fato. Bolinhas maiores têm mais casos.
            </p>
            <p>
              Sobre a linha tracejada, o modelo está <Term id="calibracao">calibrado</Term>: quando diz 40%, acontece
              40% das vezes. Abaixo da linha, ele exagera a chance; acima, subestima.
            </p>
          </ChartGuide>
        </>
      )}
      <ChartGuide title="Como ler a comparação com o mercado">
        <p>
          O log loss mede o erro das probabilidades: quanto menor, melhor. A diferença é a do modelo menos a do mercado,
          jogo a jogo. <strong>Negativa</strong> = o modelo erra menos que o mercado. Se o intervalo inclui o zero, não
          dá para dizer que um é melhor que o outro.
        </p>
        <p>
          O fechamento da Pinnacle costuma ser o mais difícil de vencer: até o apito chegam escalações e notícias que a
          odd de sexta ainda não tinha.
        </p>
      </ChartGuide>
    </div>
  );
}

const CLASS_LABELS: Record<string, string> = { home: "Casa", draw: "Empate", away: "Fora" };

function ModelWeights({ model }: { model: NonNullable<TrialReport["model"]> }) {
  const features = Object.keys(model.coefficients_1x2?.home ?? {});
  const fmt = (v: number) => v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return (
    <div className="flex flex-col gap-3 text-sm">
      {model.coefficients_1x2 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[480px]">
            <caption className="text-muted-foreground mb-1 text-left text-xs">
              1X2: peso de cada entrada em cada resultado (log-odds), no último ajuste com {model.train_1x2} jogos.
            </caption>
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b">
                <th scope="col" className="px-2 py-1 text-left">
                  Entrada
                </th>
                {Object.keys(model.coefficients_1x2).map((c) => (
                  <th key={c} scope="col" className="px-2 py-1 text-right">
                    {CLASS_LABELS[c] ?? c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {features.map((f) => (
                <tr key={f} className="border-b last:border-0">
                  <th scope="row" className="px-2 py-1 text-left font-normal">
                    {f}
                  </th>
                  {Object.entries(model.coefficients_1x2!).map(([c, row]) => (
                    <td key={c} className="px-2 py-1 text-right tabular-nums">
                      {fmt(row[f])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {model.coefficients_ou && (
        <p className="tabular-nums">
          Mais/menos 2,5:{" "}
          {Object.entries(model.coefficients_ou)
            .map(([f, v]) => `${f} ${fmt(v)}`)
            .join(" · ")}
        </p>
      )}
      <p className="text-muted-foreground text-xs">
        Pesos perto de zero nas linhas &quot;− mercado&quot; querem dizer que a discordância daquele modelo não ajudou a
        prever: o meta-modelo voltou a confiar no mercado.
      </p>
    </div>
  );
}

export function TrialDetailView() {
  const id = useSearchParams().get("id") ?? "";
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["trial", id],
    queryFn: () => api<TrialDetail>(`/api/evaluation/trials/${id}`),
    refetchInterval: (q) => (q.state.data?.latest_status === "running" ? 3000 : false),
  });
  const run = useMutation({
    mutationFn: () => api(`/api/evaluation/trials/${id}/runs`, { method: "POST" }),
    onSettled: () => {
      client.invalidateQueries({ queryKey: ["trial", id] });
      client.invalidateQueries({ queryKey: ["trials"] });
    },
  });

  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const trial = query.data;
  const report = trial.report;
  const running = trial.latest_status === "running";

  return (
    <div className="flex flex-col gap-4">
      <Link
        href="/avaliacao"
        className="text-muted-foreground hover:text-foreground flex min-h-11 items-center gap-1 text-sm"
      >
        <ChevronLeft className="size-4" aria-hidden="true" /> Todos os testes
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-heading text-2xl font-semibold">{trial.name}</h1>
          <p className="text-muted-foreground text-sm">
            {trial.leagues.map((l) => LEAGUE_NAMES[l] ?? l).join(", ")} · temporadas {trial.evaluation_seasons[0]} a{" "}
            {trial.evaluation_seasons.at(-1)} · {trial.markets.map((m) => MARKET_NAMES[m] ?? m).join(", ")}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <VerdictBadge status={trial.verdict} />
          <Button variant="outline" className="h-11" onClick={() => run.mutate()} disabled={running || run.isPending}>
            <Play aria-hidden="true" /> {running ? "Rodando..." : trial.runs.length ? "Rodar de novo" : "Rodar"}
          </Button>
        </div>
      </div>
      {run.isError && (
        <p role="alert" className="text-down text-sm">
          {run.error.message}
        </p>
      )}

      <Card>
        <CardHeader>
          <CardTitle>
            <Term id="pre-registro">Pré-registro</Term>
          </CardTitle>
          <CardDescription>
            Registrado em {formatDateTime(trial.registered_at)} · configuração {trial.config_hash.slice(0, 12)} ·{" "}
            {trial.counts_in_n ? "conta no N" : "controle: fora do N e nunca aprovado"}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-2 text-sm">
          <p>
            <strong>Hipótese:</strong> {trial.hypothesis}
          </p>
          {trial.expected_result && (
            <p>
              <strong>Resultado esperado (escrito antes de rodar):</strong> {trial.expected_result}
            </p>
          )}
        </CardContent>
      </Card>

      {running && !report && <LoadingState label="Rodando o backtest (cerca de 15 segundos)..." />}
      {!running && !report && <EmptyState title="Ainda sem resultado oficial">Use o botão Rodar.</EmptyState>}

      {report && (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Veredito contra os critérios pré-registrados</CardTitle>
              <CardDescription>
                Resultado oficial: a primeira execução concluída. Execuções invalidadas ficam no histórico abaixo.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="flex flex-col gap-2 text-sm">
                {report.verdict.checks.map((check) => (
                  <li key={check.name} className="flex items-start gap-2">
                    {check.ok ? (
                      <CheckCircle2 className="text-up mt-0.5 size-4 shrink-0" aria-label="Passou" />
                    ) : (
                      <XCircle className="text-down mt-0.5 size-4 shrink-0" aria-label="Não passou" />
                    )}
                    <span>
                      <strong>{check.name}:</strong> {check.detail}
                    </span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>

          {report.model && (
            <Card>
              <CardHeader>
                <CardTitle>O que o modelo aprendeu</CardTitle>
                <CardDescription>
                  Pesos do último ajuste ({report.model.fits} ajustes ao longo do teste).
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ModelWeights model={report.model} />
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Apostas no papel</CardTitle>
              <CardDescription>
                Odd da média do mercado no momento da decisão; tetos de risco do sistema em cada aposta.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <BettingSection betting={report.betting} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Qualidade das probabilidades</CardTitle>
              <CardDescription>
                O baseline é o próprio mercado sem a <Term id="margem">margem</Term>: um modelo só tem valor se errar
                menos que ele.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-6">
              {Object.entries(report.forecast).map(([market, section]) => (
                <ForecastSectionView key={market} market={market} section={section} />
              ))}
            </CardContent>
          </Card>
        </>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Histórico de execuções</CardTitle>
        </CardHeader>
        <CardContent>
          {trial.runs.length === 0 ? (
            <EmptyState title="Nenhuma execução ainda" />
          ) : (
            <ul className="flex flex-col gap-2 text-sm">
              {trial.runs.map((r) => (
                <li key={r.id} className="flex flex-wrap gap-x-3">
                  <span className="tabular-nums">{formatDateTime(r.started_at)}</span>
                  <span className={cn(r.status === "error" || r.status === "invalid" ? "text-down" : undefined)}>
                    {RUN_STATUS[r.status]}
                    {r.id === trial.official_run_id ? " · oficial" : ""}
                  </span>
                  {r.error_message && <span className="text-muted-foreground">{r.error_message}</span>}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
