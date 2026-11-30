"use client";

import Link from "next/link";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GraduationCap, ShieldAlert, ShieldCheck, Wallet } from "lucide-react";
import { Suspense, useCallback, useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { CheckList } from "@/components/betting/check-list";
import { ChartGuide } from "@/components/chart-guide";
import { ProfessorText } from "@/components/claude/professor-text";
import { LLM_USAGE_KEY } from "@/components/claude/usage-card";
import { type ChartColors, EChart } from "@/components/echart";
import { BANKROLL_KEY, useBankroll } from "@/components/kill-switch";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { api, formatBrl, formatDateTime, formatOdd, formatPct } from "@/lib/api";
import { BOOKMAKER_NAMES, LEAGUE_NAMES, MARKET_NAMES, selectionLabel } from "@/lib/football";
import type { Bankroll, PaperBet, ProfessorNote, RiskEvent, RiskLimits } from "@/lib/types";
import { MetricCard } from "@/components/patterns/metric-card";
import { useUrlTab } from "@/lib/use-url-tab";
import { cn } from "@/lib/utils";

function signedPct(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined) return "–";
  return `${value > 0 ? "+" : ""}${formatPct(value, digits)}`;
}

function RiskCard({ bankroll }: { bankroll: Bankroll }) {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const review = useMutation({
    mutationFn: () => api<Bankroll>("/api/betting/bankroll/review", { method: "POST" }),
    onSuccess: (data) => client.setQueryData(BANKROLL_KEY, data),
    onError: (e) => setError(e.message),
  });
  const reviewReady = bankroll.can_review;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {bankroll.can_bet ? (
            <ShieldCheck className="text-up size-4" aria-hidden="true" />
          ) : (
            <ShieldAlert className="text-down size-4" aria-hidden="true" />
          )}
          Agente de Risco
        </CardTitle>
        <CardDescription>
          {bankroll.can_bet
            ? "Liberado: cada aposta ainda passa pelas regras abaixo e pelas da própria aposta (odd, jogo, mercado)."
            : "Bloqueado: nenhuma aposta nova enquanto houver um item vermelho."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <CheckList checks={bankroll.checks} />
        {bankroll.drawdown_paused_at && (
          <div className="rounded-xl border p-3 text-sm">
            <p>
              A <Term id="drawdown">queda</Term> desde o pico atingiu o limite. A pausa existe para olhar o que deu
              errado com a cabeça fria, não para &quot;recuperar&quot;. A revisão fica disponível {bankroll.review_days}{" "}
              dias depois da pausa e recomeça a medição da queda a partir do saldo atual.
            </p>
            <Button
              variant="outline"
              className="mt-2 h-11"
              disabled={!reviewReady || review.isPending}
              onClick={() => review.mutate()}
            >
              {reviewReady
                ? "Revisei e quero retomar"
                : `Revisão disponível em ${formatDateTime(bankroll.review_available_at!)}`}
            </Button>
            {error && (
              <p role="alert" className="text-down mt-2">
                {error}
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function BalanceChart({ bankroll }: { bankroll: Bankroll }) {
  const points = bankroll.curve.map((p) => [p.at, p.balance] as [string, number]);
  const build = useCallback(
    (c: ChartColors) => ({
      grid: { left: 64, right: 16, top: 16, bottom: 40 },
      tooltip: {
        trigger: "axis",
        backgroundColor: c.card,
        borderColor: c.border,
        textStyle: { color: c.foreground },
        valueFormatter: (v: number) => formatBrl(v),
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
          step: "end",
          showSymbol: points.length < 40,
          data: points,
          lineStyle: { color: c.primary, width: 2 },
          itemStyle: { color: c.primary },
          markLine: {
            silent: true,
            symbol: "none",
            label: { color: c.muted, formatter: "banca inicial" },
            lineStyle: { color: c.muted, type: "dashed" },
            data: [{ yAxis: bankroll.initial }],
          },
        },
      ],
    }),
    [points, bankroll.initial],
  );
  return <EChart build={build} label="Evolução da banca fictícia a cada aposta liquidada" />;
}

const OUTCOME_TONE: Record<string, string> = {
  ganhou: "text-up",
  "meio ganho": "text-up",
  perdeu: "text-down",
  "meia perda": "text-down",
};

function useBetExplain(betId: PaperBet["id"]) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const explain = useMutation({
    mutationFn: () => api<ProfessorNote>(`/api/professor/bets/${betId}`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: LLM_USAGE_KEY }),
    onError: (e) => setError(e.message),
  });
  const toggle = () => {
    setError(null);
    if (!open && !explain.data) explain.mutate();
    setOpen((v) => !v);
  };
  const panel = (
    <>
      {explain.isPending && <LoadingState label="O Professor está escrevendo..." />}
      {error && (
        <p role="alert" className="text-down text-sm">
          {error}
        </p>
      )}
      {explain.data && <ProfessorText note={explain.data} />}
    </>
  );
  return { open, toggle, pending: explain.isPending, panel };
}

function ExplainButton({ x }: { x: ReturnType<typeof useBetExplain> }) {
  return (
    <Button
      variant="ghost"
      className="text-primary h-11"
      aria-expanded={x.open}
      disabled={x.pending}
      onClick={x.toggle}
    >
      <GraduationCap aria-hidden="true" /> {x.open ? "Fechar" : "Explicar"}
    </Button>
  );
}

function BetResult({ bet: b }: { bet: PaperBet }) {
  return b.status === "open" ? (
    <span className="text-muted-foreground">Aberta</span>
  ) : (
    <>
      {b.outcome}
      {b.home_goals !== null && (
        <span className="text-muted-foreground block text-xs">
          placar {b.home_goals}–{b.away_goals}
        </span>
      )}
    </>
  );
}

function clvTitle(b: PaperBet) {
  return Object.entries(b.clv)
    .map(([ref, v]) => `${BOOKMAKER_NAMES[ref] ?? ref}: ${signedPct(v, 2)}`)
    .join(" · ");
}

/** No celular, cada aposta vira um cartão (a tabela de 8 colunas não cabe). */
function BetCard({ bet: b }: { bet: PaperBet }) {
  const x = useBetExplain(b.id);
  return (
    <li className="flex flex-col gap-2 rounded-xl border p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-medium">
            {b.home} × {b.away}
          </p>
          <p className="text-muted-foreground text-xs">
            {LEAGUE_NAMES[b.league] ?? b.league} · {formatDateTime(b.kickoff_utc)}
          </p>
        </div>
        <span className={cn("shrink-0 text-right", b.outcome && OUTCOME_TONE[b.outcome])}>
          <BetResult bet={b} />
        </span>
      </div>
      <p>
        {selectionLabel(b.market, b.line, b.selection, b.home, b.away)}{" "}
        <span className="text-muted-foreground text-xs">· {MARKET_NAMES[b.market] ?? b.market}</span>
      </p>
      <dl className="grid grid-cols-4 gap-2 text-xs">
        {[
          ["Odd", formatOdd(b.odd), ""],
          ["Valor", formatBrl(b.stake), ""],
          ["Lucro", b.profit === null ? "–" : formatBrl(b.profit), (b.profit ?? 0) < 0 ? "text-down" : ""],
          [
            "CLV",
            b.clv.pinnacle !== undefined ? signedPct(b.clv.pinnacle, 2) : "–",
            (b.clv.pinnacle ?? 0) < 0 ? "text-down" : "",
          ],
        ].map(([label, value, tone]) => (
          <div key={label}>
            <dt className="text-muted-foreground">{label}</dt>
            <dd className={cn("font-medium tabular-nums", tone)}>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="-mx-2 -mb-1">
        <ExplainButton x={x} />
      </div>
      {x.open && x.panel}
    </li>
  );
}

function BetRow({ bet: b }: { bet: PaperBet }) {
  const x = useBetExplain(b.id);
  const open = x.open;
  return (
    <>
      <tr className={cn(!open && "border-b")}>
        <th scope="row" className="px-2 py-2 text-left font-medium">
          {b.home} × {b.away}
          <div className="text-muted-foreground text-xs font-normal">
            {LEAGUE_NAMES[b.league] ?? b.league} · {formatDateTime(b.kickoff_utc)} ·{" "}
            {b.origin === "signal" ? "sinal aprovado" : "palpite manual"}
          </div>
        </th>
        <td className="px-2 py-2">
          {selectionLabel(b.market, b.line, b.selection, b.home, b.away)}
          <div className="text-muted-foreground text-xs">{MARKET_NAMES[b.market] ?? b.market}</div>
        </td>
        <td className="px-2 py-2 text-right tabular-nums">{formatOdd(b.odd)}</td>
        <td className="px-2 py-2 text-right tabular-nums">{formatBrl(b.stake)}</td>
        <td className={cn("px-2 py-2", b.outcome && OUTCOME_TONE[b.outcome])}>
          <BetResult bet={b} />
        </td>
        <td className={cn("px-2 py-2 text-right tabular-nums", (b.profit ?? 0) < 0 && "text-down")}>
          {b.profit === null ? "–" : formatBrl(b.profit)}
        </td>
        <td
          className={cn("px-2 py-2 text-right tabular-nums", (b.clv.pinnacle ?? 0) < 0 && "text-down")}
          title={clvTitle(b)}
        >
          {b.clv.pinnacle !== undefined ? signedPct(b.clv.pinnacle, 2) : "–"}
        </td>
        <td className="px-2 py-2 text-right">
          <ExplainButton x={x} />
        </td>
      </tr>
      {open && (
        <tr className="border-b">
          <td colSpan={8} className="px-2 pb-3">
            {x.panel}
          </td>
        </tr>
      )}
    </>
  );
}

function BetsTable({ bets }: { bets: PaperBet[] }) {
  return (
    <>
      <ul className="flex flex-col gap-2 md:hidden">
        {bets.map((b) => (
          <BetCard key={b.id} bet={b} />
        ))}
      </ul>
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full min-w-[820px] text-sm">
          <caption className="sr-only">Apostas no papel</caption>
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b">
              <th scope="col" className="px-2 py-2 text-left">
                Jogo
              </th>
              <th scope="col" className="px-2 py-2 text-left">
                Aposta
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                Odd
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                Valor
              </th>
              <th scope="col" className="px-2 py-2 text-left">
                Resultado
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                Lucro
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                <Term id="clv">CLV</Term> (Pinnacle)
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                <span className="sr-only">Professor</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {bets.map((b) => (
              <BetRow key={b.id} bet={b} />
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

type LimitField = {
  key: keyof RiskLimits;
  label: React.ReactNode;
  kind: "pct" | "odd";
  effect: string;
};

const LIMIT_FIELDS: LimitField[] = [
  {
    key: "stake_fraction",
    label: "Aposta máxima por jogo",
    kind: "pct",
    effect: "Menor: cada erro custa menos e a banca demora mais para quebrar; os ganhos também crescem devagar.",
  },
  {
    key: "kelly_fraction",
    label: <Term id="kelly-fracionado">Fração de Kelly</Term>,
    kind: "pct",
    effect: "Menor: apostas menores quando o modelo vê valor; protege contra o modelo estar otimista demais.",
  },
  {
    key: "daily_loss",
    label: "Perda máxima no dia",
    kind: "pct",
    effect: "Menor: o sistema pausa mais cedo num dia ruim (a pausa vai até a meia-noite).",
  },
  {
    key: "drawdown",
    label: <Term id="drawdown">Queda máxima desde o pico</Term>,
    kind: "pct",
    effect: "Menor: a pausa para revisão chega antes, com menos dinheiro perdido.",
  },
  {
    key: "round_exposure",
    label: "Exposição total (apostas abertas)",
    kind: "pct",
    effect: "Menor: menos apostas abertas ao mesmo tempo; uma rodada ruim pesa menos.",
  },
  {
    key: "min_odds",
    label: "Odd mínima",
    kind: "odd",
    effect: "Maior: evita as odds baixas, em que a margem come quase todo o valor possível.",
  },
  {
    key: "max_odds",
    label: "Odd máxima",
    kind: "odd",
    effect: "Menor: evita as zebras, em que o viés favorito-zebra pesa contra quem aposta.",
  },
];

function LimitsForm({ bankroll }: { bankroll: Bankroll }) {
  const client = useQueryClient();
  const toInput = (f: LimitField, v: number) => (f.kind === "pct" ? +(v * 100).toFixed(2) : v).toString();
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(LIMIT_FIELDS.map((f) => [f.key, toInput(f, bankroll.limits[f.key])])),
  );
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const save = useMutation({
    mutationFn: () => {
      const body = Object.fromEntries(
        LIMIT_FIELDS.map((f) => {
          const n = Number(values[f.key].replace(",", "."));
          return [f.key, f.kind === "pct" ? n / 100 : n];
        }),
      );
      return api<Bankroll>("/api/betting/bankroll/limits", { method: "PUT", body });
    },
    onSuccess: (data) => {
      client.setQueryData(BANKROLL_KEY, data);
      setMessage({ ok: true, text: "Limites salvos." });
    },
    onError: (e) => setMessage({ ok: false, text: e.message }),
  });
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setMessage(null);
        save.mutate();
      }}
    >
      <p className="text-muted-foreground text-sm">
        Os tetos são fixos no código (regra 4). Aqui você só pode <strong>apertar</strong>. Durante uma pausa, afrouxar
        fica bloqueado: seria um jeito de contornar a pausa.
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        {LIMIT_FIELDS.map((f) => {
          const ceiling = bankroll.ceilings[f.key];
          const ceilingText = f.kind === "pct" ? formatPct(ceiling) : formatOdd(ceiling);
          return (
            <label key={f.key} className="flex flex-col gap-1 text-sm">
              <span>
                {f.label}{" "}
                <span className="text-muted-foreground">
                  ({f.key === "min_odds" ? "mínimo" : "teto"} {ceilingText})
                </span>
              </span>
              <span className="flex items-center gap-2">
                <input
                  inputMode="decimal"
                  value={values[f.key]}
                  onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}
                  className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
                />
                {f.kind === "pct" && <span className="text-muted-foreground">%</span>}
              </span>
              <span className="text-muted-foreground text-xs">{f.effect}</span>
            </label>
          );
        })}
      </div>
      {message && (
        <p role={message.ok ? "status" : "alert"} className={cn("text-sm", !message.ok && "text-down")}>
          {message.text}
        </p>
      )}
      <div>
        <Button type="submit" className="h-11" disabled={save.isPending}>
          {save.isPending ? "Salvando..." : "Salvar limites"}
        </Button>
      </div>
    </form>
  );
}

function InitialForm({ bankroll }: { bankroll: Bankroll }) {
  const client = useQueryClient();
  const [amount, setAmount] = useState(String(bankroll.initial));
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      api<Bankroll>("/api/betting/bankroll/initial", {
        method: "POST",
        body: { amount: Number(amount.replace(/\./g, "").replace(",", ".")) },
      }),
    onSuccess: (data) => client.setQueryData(BANKROLL_KEY, data),
    onError: (e) => setError(e.message),
  });
  return (
    <form
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        save.mutate();
      }}
    >
      <label className="flex flex-col gap-1 text-sm">
        Banca inicial (R$ fictícios)
        <input
          inputMode="decimal"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          className="bg-background min-h-11 w-40 rounded-lg border px-3 tabular-nums"
        />
      </label>
      <Button type="submit" variant="outline" className="h-11" disabled={save.isPending}>
        Definir
      </Button>
      <p className="text-muted-foreground w-full text-xs">
        Entre {formatBrl(bankroll.min_initial)} e {formatBrl(bankroll.max_initial)}. Só pode mudar antes da primeira
        aposta; depois disso, mudar a banca mudaria o histórico.
      </p>
      {error && (
        <p role="alert" className="text-down w-full text-sm">
          {error}
        </p>
      )}
    </form>
  );
}

const EVENT_LABELS: Record<string, string> = {
  kill_switch_on: "Parar tudo",
  kill_switch_off: "Retomada",
  veto: "Veto",
  daily_stop: "Stop diário",
  drawdown_pause: "Pausa por queda",
  drawdown_review: "Revisão",
  limits: "Limites",
  initial: "Banca inicial",
};

function WeeklyCard() {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const notes = useQuery({
    queryKey: ["professor-weekly"],
    queryFn: () => api<ProfessorNote[]>("/api/professor/notes?kind=weekly"),
  });
  const generate = useMutation({
    mutationFn: () => api<ProfessorNote>("/api/professor/weekly", { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["professor-weekly"] });
      client.invalidateQueries({ queryKey: LLM_USAGE_KEY });
    },
    onError: (e) => setError(e.message),
  });
  const latest = notes.data?.[0];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <GraduationCap className="text-primary size-4" aria-hidden="true" /> Resumo da semana (Professor)
        </CardTitle>
        <CardDescription>
          Os números vêm do sistema; o Claude só explica. Um resumo novo só é gerado quando alguma aposta é liquidada;
          abrir de novo não gasta.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div>
          <Button
            variant="outline"
            className="h-11"
            disabled={generate.isPending}
            onClick={() => {
              setError(null);
              generate.mutate();
            }}
          >
            {generate.isPending ? "Escrevendo..." : "Gerar o resumo desta semana"}
          </Button>
        </div>
        {error && (
          <p role="alert" className="text-down text-sm">
            {error}
          </p>
        )}
        {notes.isPending && <LoadingState />}
        {notes.isError && <ErrorState message={notes.error.message} onRetry={() => notes.refetch()} />}
        {latest ? <ProfessorText note={latest} /> : notes.data && <EmptyState title="Nenhum resumo ainda" />}
      </CardContent>
    </Card>
  );
}

const TABS = ["resumo", "apostas", "limites", "risco"] as const;

export default function BankrollPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <BankrollContent />
    </Suspense>
  );
}

function BankrollContent() {
  const [tab, setTab] = useUrlTab("/banca", TABS, "resumo");
  const bankroll = useBankroll();
  const bets = useQuery({ queryKey: ["bets"], queryFn: () => api<PaperBet[]>("/api/betting/bets") });
  const events = useQuery({ queryKey: ["risk-events"], queryFn: () => api<RiskEvent[]>("/api/betting/events") });

  if (bankroll.isPending) return <LoadingState />;
  if (bankroll.isError) return <ErrorState message={bankroll.error.message} onRetry={() => bankroll.refetch()} />;
  const b = bankroll.data;
  const pinnacle = b.clv.find((c) => c.reference === "pinnacle");

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Wallet}
        title="Banca fictícia"
        summary="Saldo, risco e histórico das apostas no papel e dos seus palpites. Nenhum dinheiro real."
        actions={
          <Link href="/apostas" className="text-primary text-sm hover:underline">
            Registrar um palpite ou ver sinais ›
          </Link>
        }
        about={
          <>
            Apostas no papel, com a odd do momento e sob o Agente de Risco. Nenhum dinheiro real. Lembre: a maioria dos
            apostadores perde dinheiro por causa da <Term id="margem">margem</Term> das casas, e o que conta para saber
            se há vantagem é o <Term id="clv">CLV</Term>, não o lucro de algumas semanas.
          </>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Saldo"
          value={formatBrl(b.balance)}
          hint={`Inicial ${formatBrl(b.initial)} · pico ${formatBrl(b.peak)}`}
        />
        <MetricCard
          label={
            <>
              Lucro · <Term id="roi">ROI</Term>
            </>
          }
          value={formatBrl(b.profit)}
          hint={`${signedPct(b.roi)} sobre o apostado · ${b.settled_bets} liquidadas`}
          tone={b.profit < 0 ? "down" : undefined}
        />
        <MetricCard
          label="Apostas abertas"
          value={formatBrl(b.open_stakes)}
          hint={`${b.open_bets} aberta(s), ${formatPct(b.balance > 0 ? b.open_stakes / b.balance : 0)} da banca`}
        />
        <MetricCard
          label={
            <>
              <Term id="clv">CLV</Term> médio (Pinnacle)
            </>
          }
          value={pinnacle ? signedPct(pinnacle.mean, 2) : "–"}
          hint={
            pinnacle
              ? `${pinnacle.n} aposta(s) com fechamento importado`
              : "Aparece quando o fechamento dos jogos for importado"
          }
          tone={pinnacle && pinnacle.mean < 0 ? "down" : undefined}
        />
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTab value="resumo">Resumo</TabsTab>
          <TabsTab value="apostas">Apostas{bets.data ? ` (${bets.data.length})` : ""}</TabsTab>
          <TabsTab value="limites">Limites</TabsTab>
          <TabsTab value="risco">Agente de Risco</TabsTab>
        </TabsList>
        <TabsPanel value="resumo" className="flex flex-col gap-4">
          <div className="grid gap-4 lg:grid-cols-2">
            <RiskCard bankroll={b} />
            <Card>
              <CardHeader>
                <CardTitle>Evolução da banca</CardTitle>
                <CardDescription>Um ponto a cada aposta liquidada.</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                {b.curve.length < 2 ? (
                  <EmptyState title="Nenhuma aposta liquidada ainda" />
                ) : (
                  <BalanceChart bankroll={b} />
                )}
                <ChartGuide>
                  <p>
                    A linha mostra o saldo depois de cada aposta liquidada; a tracejada é a banca inicial. Em poucas
                    dezenas de apostas, a linha é quase só <Term id="variancia">variância</Term>: subir ou descer não
                    prova nada.
                  </p>
                  <p>
                    Para saber se há vantagem, olhe o <Term id="clv">CLV</Term>: se as suas odds costumam ser melhores
                    que a odd justa de fechamento, o lucro tende a vir; se são piores, a sorte acaba.
                  </p>
                </ChartGuide>
              </CardContent>
            </Card>
          </div>
          <WeeklyCard />
        </TabsPanel>
        <TabsPanel value="apostas">
          <Card>
            <CardHeader>
              <CardTitle>Apostas no papel</CardTitle>
              <CardDescription>
                Liquidadas pelo placar do calendário. O CLV aparece quando o fechamento é importado (Pinnacle pela
                OddsPapi; Betfair e média pelo football-data.co.uk). Passe o mouse no CLV para ver as outras
                referências.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {bets.isPending && <LoadingState />}
              {bets.isError && <ErrorState message={bets.error.message} onRetry={() => bets.refetch()} />}
              {bets.data && bets.data.length === 0 && (
                <EmptyState title="Nenhuma aposta no papel ainda">
                  Registre um palpite ou aprove um sinal em Sinais e apostas.
                </EmptyState>
              )}
              {bets.data && bets.data.length > 0 && <BetsTable bets={bets.data} />}
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="limites">
          <Card className="max-w-3xl">
            <CardHeader>
              <CardTitle>Seus limites</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-6">
              <LimitsForm key={JSON.stringify(b.limits)} bankroll={b} />
              {b.can_change_initial && <InitialForm bankroll={b} />}
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="risco">
          <Card>
            <CardHeader>
              <CardTitle>Histórico do Agente de Risco</CardTitle>
              <CardDescription>Vetos, pausas, kill switch e limites. Os 50 mais recentes.</CardDescription>
            </CardHeader>
            <CardContent>
              {events.isPending && <LoadingState />}
              {events.isError && <ErrorState message={events.error.message} onRetry={() => events.refetch()} />}
              {events.data && events.data.length === 0 && <EmptyState title="Nada registrado ainda" />}
              {events.data && events.data.length > 0 && (
                <ul className="flex flex-col divide-y text-sm">
                  {events.data.map((e, i) => (
                    <li key={`${e.at}-${i}`} className="py-2">
                      <span className="font-medium">{EVENT_LABELS[e.kind] ?? e.kind}</span>{" "}
                      <span className="text-muted-foreground text-xs">{formatDateTime(e.at)}</span>
                      <p className="text-muted-foreground">{e.detail}</p>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </TabsPanel>
      </Tabs>
    </div>
  );
}
