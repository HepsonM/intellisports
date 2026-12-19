"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { br, pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

type LiveRun = {
  id: string;
  role: "explore" | "validate";
  parent_id: string | null;
  title: string;
  description: string[];
  created_at: string;
  games: number;
  alerts: number;
  with_odds: number;
  bets: number;
  hit_rate: number | null;
  market_prob: number | null;
  average_odd: number | null;
  profit: number | null;
  roi: number | null;
  p_value: number | null;
  verdict: { status: string; checks: { name: string; ok: boolean; detail: string }[] };
  validated?: boolean;
  validation?: LiveRun | null;
  entries?: Record<string, unknown>[];
};
type LiveOverview = {
  games: number;
  min_ranked: number;
  validation_entries: number;
  explorations: LiveRun[];
  validations: LiveRun[];
  recent: LiveRun[];
  targets: Record<string, string>;
};

const TARGETS = [
  { value: "next_goal_side", label: "Próximo gol do time" },
  { value: "over_main", label: "Mais gols (linha principal)" },
  { value: "goals_limit_ft", label: "Mais um gol até o fim" },
  { value: "next_corner_side", label: "Próximo escanteio do time" },
  { value: "corners_over_main", label: "Mais escanteios" },
];

const signed = (x: number) => `${x >= 0 ? "+" : "−"}${br(Math.abs(x) * 100, 1)}%`;

function Num({
  label,
  value,
  onChange,
  hint,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  hint?: string;
}) {
  return (
    <label className="flex flex-col gap-1 text-xs">
      <span className="text-muted-foreground">
        {label}
        {hint ? ` · ${hint}` : ""}
      </span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        inputMode="decimal"
        className="bg-background h-9 w-full rounded-lg border px-2 text-sm tabular-nums"
      />
    </label>
  );
}

function Builder({ onStarted }: { onStarted: (id: string) => void }) {
  const client = useQueryClient();
  const [target, setTarget] = useState("next_goal_side");
  const [side, setSide] = useState("either");
  const [score, setScore] = useState("any");
  const [red, setRed] = useState("any");
  const [f, setF] = useState<Record<string, string>>({
    minute_from: "60",
    minute_to: "85",
    pressure_min: "60",
    pressure_minutes: "5",
    min_shots_on_10: "0",
    min_shots_10: "0",
    min_corners_10: "0",
    min_xg_10: "0",
    min_possession_5: "0",
    cooldown_minutes: "15",
  });
  const set = (k: string) => (v: string) => setF((x) => ({ ...x, [k]: v }));
  const num = (k: string) => Number((f[k] || "0").replace(",", "."));
  const start = useMutation({
    mutationFn: () =>
      api<{ id: string; new_trial: boolean }>("/api/time-machine/live/explore", {
        method: "POST",
        body: {
          target,
          pressure_side: side,
          score_state: score,
          red_card: red,
          ...Object.fromEntries(Object.keys(f).map((k) => [k, num(k)])),
        },
      }),
    onSuccess: (r) => {
      client.invalidateQueries({ queryKey: ["time-machine", "live"] });
      onStarted(r.id);
    },
  });
  return (
    <section className="bg-card flex flex-col gap-4 rounded-xl border p-4">
      <h2 className="font-semibold">Montar a regra ao vivo</h2>
      <div className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">Mercado da entrada (odd ao vivo do minuto)</span>
        <Chips label="Mercado" value={target} onChange={setTarget} options={TARGETS} size="sm" />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Num label="Do minuto" value={f.minute_from} onChange={set("minute_from")} />
        <Num label="Até o minuto" value={f.minute_to} onChange={set("minute_to")} />
      </div>
      <div className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">Placar</span>
        <Chips
          label="Placar"
          value={score}
          onChange={setScore}
          size="sm"
          options={[
            { value: "any", label: "Qualquer" },
            { value: "level", label: "Empatado" },
            { value: "home_ahead", label: "Mandante na frente" },
            { value: "away_ahead", label: "Visitante na frente" },
          ]}
        />
      </div>
      <div className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">Time em foco (quem pressiona)</span>
        <Chips
          label="Time em foco"
          value={side}
          onChange={setSide}
          size="sm"
          options={[
            { value: "either", label: "Qualquer" },
            { value: "home", label: "Mandante" },
            { value: "away", label: "Visitante" },
            { value: "losing", label: "Quem está perdendo" },
            { value: "none", label: "Sem foco" },
          ]}
        />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Num label="Pressão mínima" hint="0 a 100" value={f.pressure_min} onChange={set("pressure_min")} />
        <Num label="Por quantos minutos" value={f.pressure_minutes} onChange={set("pressure_minutes")} />
        <Num label="Chutes no gol em 10 min ≥" value={f.min_shots_on_10} onChange={set("min_shots_on_10")} />
        <Num label="Chutes em 10 min ≥" value={f.min_shots_10} onChange={set("min_shots_10")} />
        <Num label="Escanteios em 10 min ≥" value={f.min_corners_10} onChange={set("min_corners_10")} />
        <Num label="xG em 10 min ≥" value={f.min_xg_10} onChange={set("min_xg_10")} />
        <Num label="Posse nos últimos 5 min ≥ (%)" value={f.min_possession_5} onChange={set("min_possession_5")} />
        <Num label="Silêncio entre entradas (min)" value={f.cooldown_minutes} onChange={set("cooldown_minutes")} />
      </div>
      <div className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">Expulsão</span>
        <Chips
          label="Expulsão"
          value={red}
          onChange={setRed}
          size="sm"
          options={[
            { value: "any", label: "Tanto faz" },
            { value: "opponent_down", label: "Adversário com um a menos" },
            { value: "no_red", label: "Sem expulsão" },
            { value: "focus_not_down", label: "Time em foco sem um a menos" },
          ]}
        />
      </div>
      {start.isError && <p className="text-destructive text-sm">{start.error.message}</p>}
      <button
        type="button"
        onClick={() => start.mutate()}
        disabled={start.isPending}
        className="bg-primary text-primary-foreground flex h-10 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold disabled:opacity-60"
      >
        <Play className="size-4" aria-hidden="true" />
        {start.isPending ? "Rodando nos jogos gravados…" : "Explorar nos jogos gravados (soma 1 no N se for nova)"}
      </button>
    </section>
  );
}

function Metrics({ run }: { run: LiveRun }) {
  if (!run.bets)
    return (
      <p className="text-muted-foreground text-sm">
        {run.games} jogos {run.role === "validate" ? "novos " : ""}olhados, {run.alerts} disparos, nenhuma entrada
        decidida com odd ainda.
      </p>
    );
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {[
        { label: "Jogos · entradas", value: `${run.games} · ${run.bets}` },
        {
          label: "Acerto · mercado dava",
          value: `${run.hit_rate === null ? "–" : pct(run.hit_rate)} · ${run.market_prob === null ? "–" : pct(run.market_prob)}`,
        },
        { label: "Lucro (unidades)", value: run.profit === null ? "–" : br(run.profit, 2) },
        {
          label: "Por entrada",
          value: `${run.roi === null ? "–" : signed(run.roi)}${run.p_value !== null ? ` · p ${br(run.p_value, 2)}` : ""}`,
        },
      ].map((m) => (
        <div key={m.label} className="bg-muted/40 rounded-lg p-2">
          <span className="text-muted-foreground block text-[11px]">{m.label}</span>
          <span
            className={cn(
              "font-heading text-base font-semibold tabular-nums",
              m.label === "Por entrada" && run.roi !== null && run.roi < 0 && "text-destructive",
            )}
          >
            {m.value}
          </span>
        </div>
      ))}
    </div>
  );
}

function Detail({ id, target }: { id: string; target: number }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const query = useQuery({
    queryKey: ["time-machine", "live", id],
    queryFn: () => api<LiveRun>(`/api/time-machine/${id}`),
    refetchInterval: 120_000,
  });
  const validate = useMutation({
    mutationFn: () => api(`/api/time-machine/live/${id}/validate`, { method: "POST" }),
    onSuccess: () => {
      setConfirming(false);
      client.invalidateQueries({ queryKey: ["time-machine", "live"] });
    },
  });
  if (query.isPending) return <Skeleton className="h-56 rounded-xl" />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const run = query.data;
  return (
    <section className="bg-card flex flex-col gap-4 rounded-xl border p-4">
      <div className="flex flex-col gap-1">
        <span className="text-muted-foreground text-xs">Exploração nos jogos gravados (não é prova)</span>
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
      <div className="flex flex-col gap-3 border-t pt-3">
        {run.validation ? (
          <>
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <ShieldCheck className="text-primary size-4" aria-hidden="true" /> Validação em jogos novos ·{" "}
              {run.validation.verdict.status}
            </h3>
            <p className="text-muted-foreground text-xs">
              Congelada em{" "}
              {new Date(run.validation.created_at).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" })}: só
              contam jogos com apito depois disso.
            </p>
            <Metrics run={run.validation} />
            <ul className="flex flex-col gap-1 text-xs">
              {run.validation.verdict.checks.map((c) => (
                <li key={c.name} className={c.ok ? "text-primary" : "text-muted-foreground"}>
                  {c.ok ? "✓" : "…"} {c.name}: {c.detail}
                </li>
              ))}
            </ul>
          </>
        ) : confirming ? (
          <div className="flex flex-col gap-2 text-sm">
            <p>
              A regra fica congelada agora e passa a ser medida só nos jogos que ainda vão acontecer, até {target}{" "}
              entradas com odd. Não dá para mexer depois; outra versão é outra exploração (e soma no N).
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => validate.mutate()}
                disabled={validate.isPending}
                className="border-primary text-primary h-9 rounded-lg border px-3 font-semibold"
              >
                Congelar e validar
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
            <ShieldCheck className="size-4" aria-hidden="true" /> Validar em jogos novos
          </button>
        )}
      </div>
    </section>
  );
}

function List({ runs, empty, onOpen }: { runs: LiveRun[]; empty: string; onOpen: (id: string) => void }) {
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
            <span className="flex shrink-0 flex-col items-end text-xs tabular-nums">
              <span>{r.roi === null ? "–" : signed(r.roi)} por entrada</span>
              <span className="text-muted-foreground">
                {r.bets} entradas{r.role === "validate" ? ` · ${r.verdict.status}` : ""}
              </span>
            </span>
            {r.validated && <ShieldCheck className="text-primary size-4 shrink-0" aria-label="em validação" />}
          </button>
        </li>
      ))}
    </ol>
  );
}

export function LiveTimeMachine({ selected, onOpen }: { selected: string | null; onOpen: (id: string) => void }) {
  const query = useQuery({
    queryKey: ["time-machine", "live"],
    queryFn: () => api<LiveOverview>("/api/time-machine/live"),
    refetchInterval: 120_000,
  });
  const data = query.data;
  return (
    <div className="flex flex-col gap-4">
      <Callout tone="honest" title="Amostra pequena, e cresce todo dia">
        O ao vivo só tem os jogos gravados minuto a minuto desde 25/11/2026
        {data ? ` (${data.games} jogos encerrados até agora)` : ""}, com pressão, chutes, xG, posse e a odd ao vivo de
        cada minuto. O histórico de 66 mil jogos tem só os lances, sem essas estatísticas nem odds. Com poucos jogos,
        qualquer regra pode parecer ótima: por isso a prova é a validação em jogos novos, com{" "}
        {data?.validation_entries ?? 100} entradas.
      </Callout>
      {query.isPending && <LoadingState />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
          <Builder onStarted={onOpen} />
          <div className="flex flex-col gap-4">
            {selected ? (
              <Detail id={selected} target={data.validation_entries} />
            ) : (
              <EmptyState title="Nenhuma regra aberta">
                Monte as condições e clique em Explorar, ou abra uma do ranking abaixo.
              </EmptyState>
            )}
            <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
              <h2 className="font-semibold">Ranking das explorações ao vivo</h2>
              <p className="text-muted-foreground -mt-2 text-xs">
                Pelo lucro por entrada, com {data.min_ranked}+ entradas decididas. Liderar aqui não é prova.
              </p>
              <List
                runs={data.explorations}
                empty="Nenhuma exploração com entradas suficientes ainda."
                onOpen={onOpen}
              />
            </section>
            <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
              <h2 className="font-semibold">Em validação (jogos novos)</h2>
              <List runs={data.validations} empty="Nenhuma regra em validação ainda." onOpen={onOpen} />
            </section>
            {data.recent.length > 0 && (
              <details className="bg-card rounded-xl border p-4">
                <summary className="cursor-pointer text-sm font-semibold">
                  Todas as explorações ({data.recent.length} mais recentes)
                </summary>
                <div className="mt-3">
                  <List runs={data.recent} empty="" onOpen={onOpen} />
                </div>
              </details>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
