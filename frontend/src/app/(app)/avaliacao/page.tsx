"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { ChartGuide } from "@/components/chart-guide";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { VerdictBadge } from "@/components/evaluation/verdict-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { LEAGUE_NAMES, MARKET_NAMES } from "@/lib/football";
import type { EvaluationOptions, TrialList, TrialSummary } from "@/lib/types";
import { cn } from "@/lib/utils";
import { MetricCard } from "@/components/patterns/metric-card";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { useUrlTab } from "@/lib/use-url-tab";

const KIND_LABELS = { strategy: "Estratégia", model: "Modelo", control: "Controle" } as const;
const RULE_LABELS: Record<string, string> = {
  favorite: "Sempre no favorito",
  longshot: "Sempre na zebra",
  home: "Sempre no mandante",
  value: "Quando o modelo vê valor",
};

function signedPct(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined) return "–";
  return `${value > 0 ? "+" : ""}${formatPct(value, digits)}`;
}

function TrialsTable({ trials }: { trials: TrialSummary[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-sm">
        <caption className="sr-only">Testes registrados</caption>
        <thead className="text-muted-foreground text-xs">
          <tr className="border-b">
            <th scope="col" className="px-2 py-2 text-left">
              Teste
            </th>
            <th scope="col" className="px-2 py-2 text-left">
              Tipo
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              Apostas
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              <Term id="roi">ROI</Term>
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              <Term id="clv">CLV</Term> (Pinnacle)
            </th>
            <th scope="col" className="px-2 py-2 text-left">
              Veredito
            </th>
          </tr>
        </thead>
        <tbody>
          {trials.map((t) => (
            <tr key={t.id} className="border-b last:border-0">
              <th scope="row" className="px-2 py-2 text-left font-medium">
                <Link
                  href={`/avaliacao/teste?id=${t.id}`}
                  className="hover:text-primary underline-offset-4 hover:underline"
                >
                  {t.name}
                </Link>
                <div className="text-muted-foreground text-xs font-normal">
                  {t.leagues.map((l) => LEAGUE_NAMES[l] ?? l).join(", ")} · {t.evaluation_seasons[0]}
                  {t.evaluation_seasons.length > 1 ? ` a ${t.evaluation_seasons.at(-1)}` : ""} · registrado em{" "}
                  {formatDateTime(t.registered_at)}
                </div>
              </th>
              <td className="px-2 py-2">
                {KIND_LABELS[t.kind]}
                {!t.counts_in_n && <span className="text-muted-foreground block text-xs">fora do N</span>}
              </td>
              <td className="px-2 py-2 text-right tabular-nums">{t.bets ?? "–"}</td>
              <td className={cn("px-2 py-2 text-right tabular-nums", (t.roi ?? 0) < 0 && "text-down")}>
                {signedPct(t.roi)}
              </td>
              <td className={cn("px-2 py-2 text-right tabular-nums", (t.clv_pinnacle ?? 0) < 0 && "text-down")}>
                {signedPct(t.clv_pinnacle, 2)}
              </td>
              <td className="px-2 py-2">
                {t.latest_status === "running" ? (
                  <span className="text-muted-foreground">Rodando...</span>
                ) : (
                  <VerdictBadge status={t.verdict} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RegisterControl({ options }: { options: EvaluationOptions }) {
  const router = useRouter();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [expected, setExpected] = useState("");
  const [rule, setRule] = useState("favorite");
  const [leagues, setLeagues] = useState<string[]>(["EPL"]);
  const [markets, setMarkets] = useState<string[]>(["1x2"]);
  const european = options.leagues.filter((l) => l.id !== "BRASILEIRAO");
  const seasons = european[0]?.seasons.filter((s) => s < "2026/27") ?? [];
  const [from, setFrom] = useState(seasons[0] ?? "");
  const [to, setTo] = useState(seasons.at(-1) ?? "");
  const [error, setError] = useState<string | null>(null);

  const register = useMutation({
    mutationFn: async () => {
      const evaluation = seasons.filter((s) => s >= from && s <= to);
      const trial = await api<TrialSummary>("/api/evaluation/trials", {
        method: "POST",
        body: {
          name,
          hypothesis,
          expected_result: expected || null,
          config: {
            kind: "control",
            model: { name: rule === "value" ? "market_noise" : "market" },
            leagues,
            evaluation_seasons: evaluation,
            betting: { markets, rule },
          },
        },
      });
      if (trial.latest_status !== "running") {
        await api(`/api/evaluation/trials/${trial.id}/runs`, { method: "POST" }).catch(() => undefined);
      }
      return trial;
    },
    onSuccess: (trial) => {
      client.invalidateQueries({ queryKey: ["trials"] });
      router.push(`/avaliacao/teste?id=${trial.id}`);
    },
    onError: (e) => setError(e.message),
  });

  const toggle = (list: string[], value: string, set: (v: string[]) => void) =>
    set(list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        register.mutate();
      }}
    >
      <p className="text-muted-foreground text-sm">
        Nesta fase só existem <Term id="controle">controles</Term>, testes com resultado conhecido que provam que o
        motor não inventa lucro. Estratégias e modelos de verdade (Elo, Poisson) chegam na Fase 4 e somam no{" "}
        <Term id="n-tentativas">N</Term>.
      </p>
      <label className="flex flex-col gap-1 text-sm">
        Nome
        <input
          required
          minLength={3}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="bg-background min-h-11 rounded-lg border px-3"
          placeholder="Ex.: Sempre no mandante na Serie A"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Hipótese (o que você espera aprender)
        <textarea
          required
          minLength={10}
          value={hypothesis}
          onChange={(e) => setHypothesis(e.target.value)}
          className="bg-background min-h-20 rounded-lg border px-3 py-2"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Resultado esperado, escrito antes de rodar
        <textarea
          value={expected}
          onChange={(e) => setExpected(e.target.value)}
          className="bg-background min-h-16 rounded-lg border px-3 py-2"
          placeholder="Ex.: ROI negativo, perto da margem"
        />
      </label>
      <fieldset className="flex flex-col gap-2 text-sm">
        <legend className="mb-1">Regra de aposta</legend>
        {Object.entries(RULE_LABELS).map(([id, label]) => (
          <label key={id} className="flex min-h-11 items-center gap-2">
            <input type="radio" name="rule" checked={rule === id} onChange={() => setRule(id)} />
            {label}
            {id === "value" && <span className="text-muted-foreground">(mercado com ruído: falsas oportunidades)</span>}
          </label>
        ))}
      </fieldset>
      <fieldset className="flex flex-wrap gap-x-4 text-sm">
        <legend className="mb-1">Ligas (o Brasileirão não tem odd de pré-fechamento no histórico)</legend>
        {european.map((l) => (
          <label key={l.id} className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox"
              checked={leagues.includes(l.id)}
              onChange={() => toggle(leagues, l.id, setLeagues)}
            />
            {l.name}
          </label>
        ))}
      </fieldset>
      <fieldset className="flex flex-wrap gap-x-4 text-sm">
        <legend className="mb-1">Mercados</legend>
        {options.markets.map((m) => (
          <label key={m} className="flex min-h-11 items-center gap-2">
            <input type="checkbox" checked={markets.includes(m)} onChange={() => toggle(markets, m, setMarkets)} />
            {MARKET_NAMES[m] ?? m}
          </label>
        ))}
      </fieldset>
      <div className="flex flex-wrap gap-4 text-sm">
        <label className="flex flex-col gap-1">
          Da temporada
          <select
            value={from}
            onChange={(e) => setFrom(e.target.value)}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {seasons.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          Até
          <select
            value={to}
            onChange={(e) => setTo(e.target.value)}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {seasons.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
      </div>
      {error && (
        <p role="alert" className="text-down text-sm">
          {error}
        </p>
      )}
      <div>
        <Button type="submit" className="h-11" disabled={register.isPending || !leagues.length || !markets.length}>
          {register.isPending ? "Registrando..." : "Registrar e rodar"}
        </Button>
      </div>
    </form>
  );
}

const TABS = ["testes", "como-funciona", "controle"] as const;

export default function EvaluationPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <EvaluationContent />
    </Suspense>
  );
}

function EvaluationContent() {
  const [tab, setTab] = useUrlTab("/avaliacao", TABS, "testes");
  const list = useQuery({
    queryKey: ["trials"],
    queryFn: () => api<TrialList>("/api/evaluation/trials"),
    refetchInterval: (query) => (query.state.data?.trials.some((t) => t.latest_status === "running") ? 3000 : false),
  });
  const options = useQuery({
    queryKey: ["evaluation-options"],
    queryFn: () => api<EvaluationOptions>("/api/evaluation/options"),
  });

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={FlaskConical}
        title="Testes históricos"
        summary="Cada ideia testada contra o mercado sem margem, com o N de tentativas."
        about={
          <>
            O Avaliador testa cada ideia contra o histórico, sem deixar o modelo ver o futuro, e mede se ela vence o
            próprio mercado depois da <Term id="margem">margem</Term>. &quot;Acerta muito&quot; não é &quot;dá
            lucro&quot;.
          </>
        }
      />

      <div className="grid gap-3 sm:grid-cols-3">
        <MetricCard
          label={<Term id="n-tentativas">N de tentativas</Term>}
          value={list.data?.trials_in_n ?? "–"}
          loading={list.isPending}
          hint="Estratégias, modelos e regras. Os controles ficam de fora."
          size="lg"
        />
        <MetricCard
          label="Testes registrados"
          value={(list.data?.trials ?? []).length}
          loading={list.isPending}
          hint="Nada é apagado: cada teste e cada execução ficam no histórico."
        />
        <MetricCard
          label="Rodando agora"
          value={(list.data?.trials ?? []).filter((t) => t.latest_status === "running").length}
          loading={list.isPending}
          hint="A lista se atualiza sozinha enquanto houver teste rodando."
        />
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTab value="testes">Testes</TabsTab>
          <TabsTab value="como-funciona">Como funciona</TabsTab>
          <TabsTab value="controle">Registrar um controle</TabsTab>
        </TabsList>
        <TabsPanel value="testes">
          <Card>
            <CardHeader>
              <CardTitle>Testes registrados</CardTitle>
              <CardDescription>Nada é apagado: cada teste e cada execução ficam no histórico.</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              {list.isPending && <LoadingState />}
              {list.isError && <ErrorState message={list.error.message} onRetry={() => list.refetch()} />}
              {list.data && list.data.trials.length === 0 && <EmptyState title="Nenhum teste registrado ainda" />}
              {list.data && list.data.trials.length > 0 && <TrialsTable trials={list.data.trials} />}
              <ChartGuide title="Como ler esta tabela">
                <p>
                  <strong>ROI</strong> é o lucro dividido pelo total apostado. <strong>CLV</strong> é quanto a odd
                  apostada era melhor (positivo) ou pior (negativo) que a odd justa de fechamento da Pinnacle. Em
                  milhares de apostas, o CLV aponta valor antes do ROI, porque varia muito menos.
                </p>
                <p>Os controles perdem de propósito: mostram quanto o mercado cobra de quem aposta sem vantagem.</p>
              </ChartGuide>
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="como-funciona">
          <Card className="max-w-3xl">
            <CardHeader>
              <CardTitle>Como o Avaliador funciona</CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground flex flex-col gap-2 text-sm leading-relaxed">
              <p>
                <strong className="text-foreground">Sem olhar o futuro:</strong> cada jogo é decidido no momento em que
                a odd foi coletada (sexta ou terça à tarde), com a odd daquele momento. O resultado de sábado só chega
                ao modelo depois do jogo de sábado (<Term id="walk-forward">walk-forward</Term>).
              </p>
              <p>
                <strong className="text-foreground">Régua fixa antes do teste:</strong> hipótese, ligas, temporadas,
                regra de aposta e critério de aprovação ficam congelados no <Term id="pre-registro">pré-registro</Term>.
                Mudar qualquer coisa é um teste novo, que soma no N.
              </p>
              <p>
                <strong className="text-foreground">Contra o mercado:</strong> a métrica principal é o{" "}
                <Term id="clv">CLV</Term>, contra o fechamento da Pinnacle, da Betfair e da média, separados. Aprovação
                exige CLV positivo com significância, <Term id="sharpe-deflacionado">Sharpe deflacionado</Term> pelo N e
                consistência entre temporadas.
              </p>
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="controle">
          <Card>
            <CardHeader>
              <CardTitle>Registrar um controle</CardTitle>
            </CardHeader>
            <CardContent>
              {options.isPending && <LoadingState />}
              {options.isError && <ErrorState message={options.error.message} onRetry={() => options.refetch()} />}
              {options.data && <RegisterControl options={options.data} />}
            </CardContent>
          </Card>
        </TabsPanel>
      </Tabs>
    </div>
  );
}
