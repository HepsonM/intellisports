"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Play, ShieldCheck } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { LiveTimeMachine } from "@/components/time-machine/live";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { br, pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

type Group = { key: string; bets: number; roi: number | null; clv_pinnacle: number | null };
type Run = {
  id: string;
  role: "explore" | "validate";
  parent_id: string | null;
  title: string;
  conditions: Record<string, unknown>;
  description: string[];
  created_at: string;
  status: "pending" | "running" | "done" | "error";
  error_code: string | null;
  bets: number;
  roi: number | null;
  roi_ci: [number, number] | null;
  hit_rate: number | null;
  average_odd: number | null;
  clv: number | null;
  clv_p: number | null;
  clv_n: number | null;
  dsr: number | null;
  by_season: Group[];
  by_league: Group[];
  verdict: { status: string; checks: { name: string; ok: boolean; detail: string }[] } | null;
  trials_at_run: number | null;
  validated: boolean;
  validation?: Run | null;
};
type Overview = {
  trials_in_n: number;
  next_n: number;
  holdout_used: number;
  holdout_limit: number;
  explore_seasons: string[];
  reserve_seasons: string[];
  leagues: { id: string; name: string }[];
  min_ranked_bets: number;
  explorations: Run[];
  validations: Run[];
  recent: Run[];
};

const MAIN = ["EPL", "SERIE_A", "LA_LIGA", "BUNDESLIGA"];
const SELECTIONS: Record<string, { value: string; label: string }[]> = {
  "1x2": [
    { value: "home", label: "Mandante" },
    { value: "draw", label: "Empate" },
    { value: "away", label: "Visitante" },
  ],
  ou: [
    { value: "over", label: "Mais de 2,5" },
    { value: "under", label: "Menos de 2,5" },
  ],
  ah: [
    { value: "home", label: "Mandante" },
    { value: "away", label: "Visitante" },
  ],
};

// Condições opcionais: vazio = não usa. Cada uma diz o que acontece ao apertar.
const FIELDS: { group: string; items: { key: string; label: string; hint: string; step: number; pct?: boolean }[] }[] =
  [
    {
      group: "Preço",
      items: [
        {
          key: "prob_min",
          label: "Chance mínima (%)",
          hint: "chance da seleção pela casa sem margem",
          step: 1,
          pct: true,
        },
        { key: "prob_max", label: "Chance máxima (%)", hint: "evita favoritos fortes", step: 1, pct: true },
        {
          key: "ev_min",
          label: "Valor mínimo contra a Pinnacle (%)",
          hint: "odd da fonte × chance justa da Pinnacle − 1",
          step: 0.5,
          pct: true,
        },
      ],
    },
    {
      group: "Forma (pontos nos últimos 5 jogos, 0 a 15)",
      items: [
        { key: "home_form_min", label: "Mandante: mínimo", hint: "", step: 1 },
        { key: "home_form_max", label: "Mandante: máximo", hint: "", step: 1 },
        { key: "away_form_min", label: "Visitante: mínimo", hint: "", step: 1 },
        { key: "away_form_max", label: "Visitante: máximo", hint: "", step: 1 },
      ],
    },
    {
      group: "Gols (média nos últimos 10 jogos)",
      items: [
        { key: "home_scored_min", label: "Mandante marca ≥", hint: "", step: 0.1 },
        { key: "home_conceded_min", label: "Mandante sofre ≥", hint: "", step: 0.1 },
        { key: "away_scored_min", label: "Visitante marca ≥", hint: "", step: 0.1 },
        { key: "away_conceded_min", label: "Visitante sofre ≥", hint: "", step: 0.1 },
      ],
    },
    {
      group: "Descanso, tabela e confronto",
      items: [
        { key: "home_rest_min", label: "Mandante descansou ≥ (dias)", hint: "", step: 1 },
        { key: "away_rest_min", label: "Visitante descansou ≥ (dias)", hint: "", step: 1 },
        { key: "position_gap_min", label: "Mandante acima por ≥ (posições)", hint: "negativo = abaixo", step: 1 },
        { key: "position_gap_max", label: "Mandante acima por ≤ (posições)", hint: "", step: 1 },
        { key: "h2h_home_wins_min", label: "Vitórias do mandante nos últimos 5 confrontos ≥", hint: "", step: 1 },
      ],
    },
  ];

const ABOUT = (
  <>
    Monte uma estratégia pré-jogo por condições (mercado, faixa de odd, forma, gols, descanso, tabela, confronto direto)
    e veja como ela teria ido no passado, jogo a jogo, só com o que se sabia antes de cada partida e com a odd de
    sexta/terça. O <Term id="clv">CLV</Term> compara essa odd com o fechamento da Pinnacle.
    <br />
    <br />
    <b>Explorar</b> roda nas temporadas de 2016/17 a 2022/23. Cada configuração nova soma 1 no{" "}
    <Term id="n-tentativas">N de tentativas</Term>: quanto mais você procura, mais fácil achar algo bonito por sorte.
    <br />
    <b>Validar</b> roda uma única vez, nas temporadas reservadas (2023/24 a 2025/26), que nenhuma exploração vê, com o
    critério de sempre. Só a validação aprovada vale como prova.
  </>
);

const signed = (x: number) => `${x >= 0 ? "+" : "−"}${br(Math.abs(x) * 100, 1)}%`;

function Value({ x, good }: { x: number | null; good?: boolean }) {
  if (x === null) return <span className="text-muted-foreground">–</span>;
  return (
    <span className={cn("tabular-nums", good !== false && x > 0 && "text-primary", x < 0 && "text-destructive")}>
      {signed(x)}
    </span>
  );
}

function Builder({ data, onStarted }: { data: Overview; onStarted: (id: string) => void }) {
  const client = useQueryClient();
  const [market, setMarket] = useState("1x2");
  const [selection, setSelection] = useState("home");
  const [source, setSource] = useState("market_avg");
  const [oddMin, setOddMin] = useState("1.40");
  const [oddMax, setOddMax] = useState("5.00");
  const [leagues, setLeagues] = useState<"all" | "main">("all");
  const [values, setValues] = useState<Record<string, string>>({});
  const pctKeys = new Set(FIELDS.flatMap((g) => g.items.filter((i) => i.pct).map((i) => i.key)));
  const body = () => {
    const out: Record<string, unknown> = {
      market,
      selection,
      price_source: source,
      odd_min: Number(oddMin.replace(",", ".")),
      odd_max: Number(oddMax.replace(",", ".")),
    };
    if (leagues === "main") out.leagues = MAIN;
    for (const [key, raw] of Object.entries(values)) {
      if (raw.trim() === "") continue;
      const n = Number(raw.replace(",", "."));
      if (Number.isFinite(n)) out[key] = pctKeys.has(key) ? n / 100 : n;
    }
    return out;
  };
  const start = useMutation({
    mutationFn: () =>
      api<{ id: string; started: boolean }>("/api/time-machine/explore", { method: "POST", body: body() }),
    onSuccess: (r) => {
      client.invalidateQueries({ queryKey: ["time-machine"] });
      onStarted(r.id);
    },
  });
  const input = "bg-background h-9 w-full rounded-lg border px-2 text-sm tabular-nums";
  return (
    <section className="bg-card flex flex-col gap-4 rounded-xl border p-4">
      <h2 className="font-semibold">Montar a estratégia</h2>
      <div className="flex flex-col gap-2">
        <span className="text-muted-foreground text-xs">Mercado</span>
        <Chips
          label="Mercado"
          value={market}
          onChange={(m) => {
            setMarket(m);
            setSelection(SELECTIONS[m][0].value);
          }}
          options={[
            { value: "1x2", label: "Resultado" },
            { value: "ou", label: "Mais/menos 2,5" },
            { value: "ah", label: "Handicap asiático" },
          ]}
        />
        <Chips label="Seleção" value={selection} onChange={setSelection} options={SELECTIONS[market]} size="sm" />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="flex flex-col gap-1 text-xs sm:col-span-1">
          <span className="text-muted-foreground">Preço (odd de sexta/terça)</span>
          <select value={source} onChange={(e) => setSource(e.target.value)} className={input}>
            <option value="market_avg">Média das casas</option>
            <option value="pinnacle">Pinnacle</option>
            <option value="bet365">Bet365</option>
            <option value="best_named">Melhor entre casas grandes</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs">
          <span className="text-muted-foreground">Odd mínima (1,40 ou mais)</span>
          <input value={oddMin} onChange={(e) => setOddMin(e.target.value)} className={input} inputMode="decimal" />
        </label>
        <label className="flex flex-col gap-1 text-xs">
          <span className="text-muted-foreground">Odd máxima (até 5,00)</span>
          <input value={oddMax} onChange={(e) => setOddMax(e.target.value)} className={input} inputMode="decimal" />
        </label>
      </div>
      <div className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">Ligas</span>
        <Chips
          label="Ligas"
          value={leagues}
          onChange={setLeagues}
          size="sm"
          options={[
            { value: "all", label: `Todas as ${data.leagues.length} europeias` },
            { value: "main", label: "Só as 4 grandes" },
          ]}
        />
      </div>
      {FIELDS.map((g) => (
        <details key={g.group} className="rounded-lg border p-3" open={g.group === "Preço"}>
          <summary className="cursor-pointer text-sm font-medium">{g.group}</summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {g.items.map((f) => (
              <label key={f.key} className="flex flex-col gap-1 text-xs">
                <span className="text-muted-foreground">
                  {f.label}
                  {f.hint ? ` · ${f.hint}` : ""}
                </span>
                <input
                  value={values[f.key] ?? ""}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
                  placeholder="não usar"
                  inputMode="decimal"
                  className={input}
                />
              </label>
            ))}
          </div>
        </details>
      ))}
      <p className="text-muted-foreground text-xs">
        Mais condições = menos jogos. Abaixo de {data.min_ranked_bets} apostas a estratégia nem entra na lista, e abaixo
        de 300 a validação fica inconclusiva.
      </p>
      {start.isError && <p className="text-destructive text-sm">{start.error.message}</p>}
      <button
        type="button"
        onClick={() => start.mutate()}
        disabled={start.isPending}
        className="bg-primary text-primary-foreground flex h-10 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold disabled:opacity-60"
      >
        <Play className="size-4" aria-hidden="true" /> Explorar no passado
      </button>
      <p className="text-muted-foreground text-xs">
        Custo: se a configuração for nova, as ideias testadas passam de {data.trials_in_n} para {data.next_n}, e a prova
        exigida de qualquer achado fica um pouco maior. Temporadas reservadas já usadas como prova: {data.holdout_used}{" "}
        de {data.holdout_limit}
        {data.holdout_used >= data.holdout_limit
          ? " (esgotadas: uma validação agora vale só como exploração; a prova passa a ser um estudo em jogos novos)."
          : "."}
      </p>
    </section>
  );
}

function SeasonTable({ rows, title }: { rows: Group[]; title: string }) {
  if (!rows.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead className="text-muted-foreground">
          <tr className="border-b">
            <th className="py-1.5 text-left font-medium">{title}</th>
            <th className="text-right font-medium">Apostas</th>
            <th className="text-right font-medium">Retorno</th>
            <th className="text-right font-medium">CLV</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className="border-b last:border-0">
              <td className="py-1.5">{r.key}</td>
              <td className="text-right tabular-nums">{r.bets}</td>
              <td className="text-right">
                <Value x={r.roi} />
              </td>
              <td className="text-right">
                <Value x={r.clv_pinnacle} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const STATUS_LABEL: Record<string, string> = {
  exploracao: "Exploração (não é prova)",
  aprovado: "Aprovada",
  reprovado: "Reprovada",
  inconclusivo: "Inconclusiva (poucas apostas)",
};

function Metrics({ run }: { run: Run }) {
  if (run.status === "pending" || run.status === "running")
    return <p className="text-muted-foreground text-sm">Rodando no histórico… costuma levar menos de 1 minuto.</p>;
  if (run.status === "error")
    return (
      <p className="text-destructive text-sm">
        {run.error_code === "no_data" ? "Sem jogos para essas ligas e temporadas." : "A execução falhou."}
      </p>
    );
  if (!run.bets) return <p className="text-muted-foreground text-sm">Nenhum jogo passou em todas as condições.</p>;
  const leagues = [...run.by_league].sort((a, b) => b.bets - a.bets);
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          { label: "Apostas", value: <span className="tabular-nums">{run.bets}</span> },
          {
            label: "Retorno",
            value: (
              <>
                <Value x={run.roi} />
                {run.roi_ci && (
                  <span className="text-muted-foreground block text-[11px]">
                    {signed(run.roi_ci[0])} a {signed(run.roi_ci[1])}
                  </span>
                )}
              </>
            ),
          },
          {
            label: "CLV (Pinnacle)",
            value: (
              <>
                <Value x={run.clv} />
                {run.clv_p !== null && (
                  <span className="text-muted-foreground block text-[11px]">p = {br(run.clv_p, 3)}</span>
                )}
              </>
            ),
          },
          {
            label: "Acerto · odd média",
            value: (
              <span className="tabular-nums">
                {run.hit_rate === null ? "–" : pct(run.hit_rate)} · {run.average_odd ? br(run.average_odd, 2) : "–"}
              </span>
            ),
          },
        ].map((m) => (
          <div key={m.label} className="bg-muted/40 rounded-lg p-2">
            <span className="text-muted-foreground block text-[11px]">{m.label}</span>
            <span className="font-heading text-lg font-semibold">{m.value}</span>
          </div>
        ))}
      </div>
      {run.verdict && run.role === "validate" && (
        <ul className="flex flex-col gap-1 text-xs">
          {run.verdict.checks.map((c) => (
            <li key={c.name} className={cn(c.ok ? "text-primary" : "text-muted-foreground")}>
              {c.ok ? "✓" : "✗"} {c.name}: {c.detail}
            </li>
          ))}
        </ul>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <SeasonTable rows={run.by_season} title="Temporada" />
        <SeasonTable rows={leagues} title="Liga" />
      </div>
    </div>
  );
}

function Detail({ id }: { id: string }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const query = useQuery({
    queryKey: ["time-machine", id],
    queryFn: () => api<Run>(`/api/time-machine/${id}`),
    refetchInterval: (q) => {
      const d = q.state.data;
      const busy = (r?: Run | null) => r && (r.status === "running" || r.status === "pending");
      return busy(d) || busy(d?.validation) ? 3000 : false;
    },
  });
  const validate = useMutation({
    mutationFn: () => api(`/api/time-machine/${id}/validate`, { method: "POST" }),
    onSuccess: () => {
      setConfirming(false);
      client.invalidateQueries({ queryKey: ["time-machine"] });
    },
  });
  if (query.isPending) return <Skeleton className="h-64 rounded-xl" />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const run = query.data;
  const status = run.verdict?.status;
  return (
    <section className="bg-card flex flex-col gap-4 rounded-xl border p-4">
      <div className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">
          {run.role === "explore" ? "Exploração · 2016/17 a 2022/23" : "Validação · temporadas reservadas"}
          {status ? ` · ${STATUS_LABEL[status] ?? status}` : ""}
          {run.trials_at_run ? ` · N = ${run.trials_at_run} na execução` : ""}
        </span>
        <h2 className="font-semibold">{run.title}</h2>
        <ul className="text-muted-foreground flex flex-wrap gap-1.5 text-xs">
          {run.description.map((d) => (
            <li key={d} className="rounded-full border px-2 py-0.5">
              {d}
            </li>
          ))}
        </ul>
      </div>
      <Metrics run={run} />
      {run.role === "explore" && run.status === "done" && (
        <div className="flex flex-col gap-3 border-t pt-3">
          {run.validation ? (
            <>
              <h3 className="flex items-center gap-2 text-sm font-semibold">
                <ShieldCheck className="text-primary size-4" aria-hidden="true" /> Validação nas temporadas reservadas
                {run.validation.verdict ? ` · ${STATUS_LABEL[run.validation.verdict.status] ?? ""}` : ""}
              </h3>
              <Metrics run={run.validation} />
            </>
          ) : confirming ? (
            <div className="flex flex-col gap-2 text-sm">
              <p>
                A validação é uma só: roda em 2023/24 a 2025/26 e o resultado fica gravado, bom ou ruim. Soma 1 no N.
                Mexer nas condições depois e validar de novo é procurar até achar, e o N mostra isso.
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => validate.mutate()}
                  disabled={validate.isPending}
                  className="border-primary text-primary h-9 rounded-lg border px-3 font-semibold"
                >
                  Validar agora
                </button>
                <button type="button" onClick={() => setConfirming(false)} className="h-9 rounded-lg border px-3">
                  Cancelar
                </button>
              </div>
              {validate.isError && <p className="text-destructive">{validate.error.message}</p>}
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirming(true)}
              className="hover:bg-muted flex h-9 items-center gap-2 self-start rounded-lg border px-3 text-sm"
            >
              <ShieldCheck className="size-4" aria-hidden="true" /> Validar nas temporadas reservadas
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function RankList({ runs, empty, onOpen }: { runs: Run[]; empty: string; onOpen: (id: string) => void }) {
  if (!runs.length) return <p className="text-muted-foreground text-sm">{empty}</p>;
  return (
    <ol className="flex flex-col gap-1.5">
      {runs.map((r, i) => (
        <li key={r.id}>
          <button
            type="button"
            onClick={() => onOpen(r.role === "validate" && r.parent_id ? r.parent_id : r.id)}
            className="hover:bg-muted flex w-full items-center gap-3 rounded-lg border p-2 text-left text-sm"
          >
            <span className="text-muted-foreground w-5 text-xs tabular-nums">{i + 1}</span>
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{r.title}</span>
              <span className="text-muted-foreground block truncate text-xs">{r.description.slice(2).join(" · ")}</span>
            </span>
            <span className="flex shrink-0 flex-col items-end text-xs">
              <span>
                CLV <Value x={r.clv} />
              </span>
              <span className="text-muted-foreground tabular-nums">
                {r.bets} ap. · <Value x={r.roi} good={false} />
              </span>
            </span>
            {r.validated && <ShieldCheck className="text-primary size-4 shrink-0" aria-label="já validada" />}
          </button>
        </li>
      ))}
    </ol>
  );
}

function TimeMachinePage() {
  const router = useRouter();
  const params = useSearchParams();
  const selected = params.get("id");
  const tab = params.get("aba") === "aovivo" ? "aovivo" : "pre";
  const open = (id: string) => router.replace(`/maquina-do-tempo?id=${id}`, { scroll: false });
  const query = useQuery({
    queryKey: ["time-machine"],
    queryFn: () => api<Overview>("/api/time-machine"),
    refetchInterval: 15_000,
  });
  const data = query.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={History}
        title="Máquina do tempo"
        summary="Monte uma estratégia, pré-jogo ou ao vivo, e veja como teria ido no passado."
        about={ABOUT}
      />
      <div className="flex gap-1 border-b" role="tablist" aria-label="Momento">
        {[
          { key: "pre", label: "Pré-jogo" },
          { key: "aovivo", label: "Ao vivo" },
        ].map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => router.replace(`/maquina-do-tempo?aba=${t.key}`, { scroll: false })}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm",
              tab === t.key ? "border-primary font-semibold" : "text-muted-foreground border-transparent",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "aovivo" ? (
        <LiveTimeMachine
          selected={selected}
          onOpen={(id) => router.replace(`/maquina-do-tempo?aba=aovivo&id=${id}`, { scroll: false })}
        />
      ) : (
        <>
          <Callout tone="honest" title="Procurar até achar também é sorte">
            Quase toda combinação de condições perde depois da margem; as poucas que ganham na exploração costumam ser
            sorte. Por isso cada configuração nova soma no N{data ? ` (hoje ${data.trials_in_n})` : ""} e só a
            validação, uma vez, em temporadas nunca vistas, vale como prova. Os modelos de forma, confronto, descanso e
            tabela já foram reprovados no teste histórico.
          </Callout>
          {query.isPending && <LoadingState />}
          {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
          {data && (
            <div className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
              <Builder data={data} onStarted={open} />
              <div className="flex flex-col gap-4">
                {selected ? (
                  <Detail id={selected} />
                ) : (
                  <EmptyState title="Nenhuma estratégia aberta">
                    Monte as condições e clique em Explorar, ou abra uma das explorações abaixo.
                  </EmptyState>
                )}
                <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
                  <h2 className="font-semibold">Últimas explorações</h2>
                  <p className="text-muted-foreground -mt-2 text-xs">
                    As mais recentes primeiro, com {data.min_ranked_bets}+ apostas. Sem ranking: a melhor de muitas
                    tentativas quase sempre é sorte.
                  </p>
                  <RankList
                    runs={data.explorations}
                    empty="Nenhuma exploração com apostas suficientes ainda."
                    onOpen={open}
                  />
                </section>
                <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
                  <h2 className="font-semibold">Validadas (temporadas reservadas)</h2>
                  <RankList runs={data.validations} empty="Nenhuma estratégia validada ainda." onOpen={open} />
                </section>
                {data.recent.length > 0 && (
                  <details className="bg-card rounded-xl border p-4">
                    <summary className="cursor-pointer text-sm font-semibold">
                      Todas as execuções ({data.recent.length} mais recentes)
                    </summary>
                    <div className="mt-3">
                      <RankList runs={data.recent} empty="" onOpen={open} />
                    </div>
                  </details>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<LoadingState />}>
      <TimeMachinePage />
    </Suspense>
  );
}
