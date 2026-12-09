"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ScanSearch } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, formatDateTime, formatUsd } from "@/lib/api";
import { cn } from "@/lib/utils";

type Stats = {
  entries: number;
  wins: number;
  expected_wins: number;
  hit_rate: number | null;
  house_rate: number | null;
  z: number;
  p_below: number | null;
  units: number;
  avg_odd: number | null;
  margin_units: number;
  skill_units: number;
};

type Segment = Stats & { value: string; flag: "below" | "above" | null };

type Proposal = {
  kind: "margin" | "remove_segment";
  title: string;
  detail: string;
  change: Record<string, unknown> | null;
  status: "pending" | "approved" | "rejected";
  applied?: string;
};

type Review = {
  id: number;
  created_at: string;
  trigger: "weekly" | "cut" | "manual";
  text: string | null;
  llm_error: string | null;
  cost_usd: number | null;
  proposals: Proposal[];
  segments: Record<string, Segment[]>;
  halves: Stats[];
};

type StrategyReviewItem = {
  key: string;
  kind: "rule" | "journal" | "multiple";
  label: string;
  active: boolean;
  stats: Stats;
  cut_at: string | null;
  cut_reason: string | null;
  adjustments: Record<string, unknown>;
  progress: number;
  review: Review | null;
};

type ReviewView = {
  rules: { cut_min_entries: number; review_min_entries: number; weekly_max_texts: number };
  strategies: StrategyReviewItem[];
};

const KEY = ["strategy-review"];
const TRIGGERS = { weekly: "revisão da semana", cut: "revisão do corte", manual: "revisão pedida" };
const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);
const signed = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(1).replace(".", ",")}`;

const ABOUT = (
  <>
    Vale para o que tem o resultado à mostra: cada regra ao vivo, o Diário pré-live e as Múltiplas de cada família. Os
    estudos pré-registrados ficam de fora (o resultado deles é lacrado até a regra de parada).
    <br />
    <br />
    <b>Corte automático:</b> com 100+ entradas, acerto abaixo do que a casa sem margem previa (p &lt; 0,05) e lucro
    negativo, a estratégia é desligada sozinha. Ela só volta se você reativar.
    <br />
    <br />
    <b>Analistas:</b> uma vez por semana, as estratégias no vermelho com 30+ entradas são revisadas. O código separa o
    prejuízo em duas partes: a <b>margem</b> (o que se perde mesmo acertando o que a casa previa) e o <b>acerto</b>{" "}
    acima ou abaixo da casa. Também procura recortes (odd, minuto, placar, mercado, casa, liga) muito abaixo da casa. As
    propostas saem de regras fixas; o Claude só explica.
    <br />
    <br />
    <b>Aprovar</b> uma proposta: numa regra ao vivo, vira regra nova (soma 1 no N; a antiga é desligada); no Diário e
    nas Múltiplas, vira um ajuste da família, que só aperta. O recorte foi visto nos mesmos jogos: só vale se confirmar
    nos jogos seguintes. Olhando muitos recortes, algum sempre parece ruim por acaso.
  </>
);

function Numbers({ s }: { s: Stats }) {
  return (
    <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
      <div>
        <p className="text-muted-foreground text-xs">Acerto × casa</p>
        <p className="tabular-nums">
          <b>{pct(s.hit_rate)}</b> × {pct(s.house_rate)}
        </p>
      </div>
      <div>
        <p className="text-muted-foreground text-xs">Resultado</p>
        <p className="tabular-nums">
          <b>{signed(s.units)}</b> un. em {s.entries}
        </p>
      </div>
      <div>
        <p className="text-muted-foreground text-xs">Parte da margem</p>
        <p className="tabular-nums">{signed(s.margin_units)} un.</p>
      </div>
      <div>
        <p className="text-muted-foreground text-xs">Parte do acerto</p>
        <p className={cn("tabular-nums", s.skill_units < 0 ? "text-destructive" : "")}>{signed(s.skill_units)} un.</p>
      </div>
    </div>
  );
}

function Segments({ segments }: { segments: Record<string, Segment[]> }) {
  const flagged = Object.entries(segments).flatMap(([dim, items]) =>
    items.filter((s) => s.flag).map((s) => ({ dim, ...s })),
  );
  if (!flagged.length) return null;
  return (
    <div className="flex flex-col gap-1">
      <p className="text-muted-foreground text-xs">Recortes muito longe do que a casa previa (vistos depois)</p>
      <ul className="flex flex-col gap-0.5 text-sm">
        {flagged.map((s) => (
          <li key={`${s.dim}:${s.value}`}>
            {s.dim}: <b>{s.value}</b> · {s.entries} entradas, acerto {pct(s.hit_rate)} × {pct(s.house_rate)} da casa ·{" "}
            {signed(s.units)} un.
            <span className={s.flag === "below" ? "text-destructive" : "text-muted-foreground"}>
              {s.flag === "below" ? " (abaixo)" : " (acima, provável sorte)"}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ProposalRow({ p, reviewId, index }: { p: Proposal; reviewId: number; index: number }) {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const decide = useMutation({
    mutationFn: (approve: boolean) =>
      api<ReviewView>(`/api/strategies/reviews/${reviewId}/proposals/${index}`, {
        method: "POST",
        body: { approve },
      }),
    onSuccess: (data) => client.setQueryData(KEY, data),
    onError: (e) => setError(e.message),
  });
  return (
    <li className="bg-muted/40 flex flex-col gap-1 rounded-lg p-3">
      <p className="text-sm font-medium">{p.title}</p>
      <p className="text-muted-foreground text-sm">{p.detail}</p>
      {p.status === "pending" ? (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          {p.change ? (
            <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate(true)}>
              Aprovar e testar em jogos novos
            </Button>
          ) : (
            <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate(true)}>
              Anotar como lido
            </Button>
          )}
          <Button size="sm" variant="ghost" disabled={decide.isPending} onClick={() => decide.mutate(false)}>
            Recusar
          </Button>
          {p.change && <span className="text-muted-foreground text-xs">Aprovar soma 1 no N numa regra ao vivo.</span>}
        </div>
      ) : (
        <p className="text-xs">
          {p.status === "approved" ? "Aprovada" : "Recusada"}
          {p.applied ? ` · ${p.applied}` : ""}
        </p>
      )}
      {error && <p className="text-destructive text-xs">{error}</p>}
    </li>
  );
}

function StrategyCard({ s }: { s: StrategyReviewItem }) {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const run = useMutation({
    mutationFn: () => api<ReviewView>(`/api/strategies/review/${encodeURIComponent(s.key)}/run`, { method: "POST" }),
    onSuccess: (data) => client.setQueryData(KEY, data),
    onError: (e) => setError(e.message),
  });
  const restore = useMutation({
    mutationFn: () =>
      api<ReviewView>(`/api/strategies/review/${encodeURIComponent(s.key)}/restore`, { method: "POST" }),
    onSuccess: (data) => client.setQueryData(KEY, data),
    onError: (e) => setError(e.message),
  });
  const r = s.review;
  const adjustments = Object.entries(s.adjustments);
  return (
    <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold">{s.label}</h2>
          <p className={cn("text-xs", s.cut_at ? "text-destructive" : "text-muted-foreground")}>
            {s.cut_at ? s.cut_reason : s.active ? "Ativa" : "Desligada"}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {s.cut_at && (
            <Button size="sm" variant="outline" disabled={restore.isPending} onClick={() => restore.mutate()}>
              Reativar
            </Button>
          )}
          <Button size="sm" variant="outline" disabled={run.isPending} onClick={() => run.mutate()}>
            {run.isPending ? "Revisando…" : "Pedir revisão"}
          </Button>
        </div>
      </div>
      <Numbers s={s.stats} />
      <div className="flex flex-col gap-1">
        <div className="bg-muted h-1.5 overflow-hidden rounded-full" aria-hidden="true">
          <div className="bg-primary/70 h-full" style={{ width: `${s.progress * 100}%` }} />
        </div>
        <span className="text-muted-foreground text-[11px]">
          {s.stats.entries} de 100 entradas para o corte automático poder agir
        </span>
      </div>
      {adjustments.length > 0 && (
        <p className="text-xs">
          Ajustes aprovados: {adjustments.map(([k, v]) => `${k} = ${Array.isArray(v) ? v.join(", ") : v}`).join(" · ")}
        </p>
      )}
      {r && (
        <div className="flex flex-col gap-3 border-t pt-3">
          <p className="text-muted-foreground text-xs">
            {TRIGGERS[r.trigger]} · {formatDateTime(r.created_at)}
            {r.cost_usd ? ` · ${formatUsd(r.cost_usd, 3)}` : ""}
          </p>
          {r.text ? (
            <div className="flex flex-col gap-2 text-sm whitespace-pre-line">{r.text}</div>
          ) : (
            <p className="text-muted-foreground text-sm">
              Sem o texto do Claude ({r.llm_error ?? "indisponível"}); os números e as propostas abaixo valem.
            </p>
          )}
          {r.halves.length === 2 && (
            <p className="text-sm">
              Primeira metade: acerto {pct(r.halves[0].hit_rate)} × {pct(r.halves[0].house_rate)} da casa · segunda:{" "}
              {pct(r.halves[1].hit_rate)} × {pct(r.halves[1].house_rate)}
            </p>
          )}
          <Segments segments={r.segments} />
          {r.proposals.length > 0 ? (
            <ul className="flex flex-col gap-2">
              {r.proposals.map((p, i) => (
                <ProposalRow key={i} p={p} reviewId={r.id} index={i} />
              ))}
            </ul>
          ) : (
            <p className="text-muted-foreground text-sm">Nenhuma proposta: nenhum recorte longe da casa.</p>
          )}
        </div>
      )}
      {error && <p className="text-destructive text-xs">{error}</p>}
    </section>
  );
}

export default function ReviewPage() {
  const query = useQuery({ queryKey: KEY, queryFn: () => api<ReviewView>("/api/strategies/review") });
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={ScanSearch}
        title="Revisão"
        summary="Corte automático do que vai mal e o diagnóstico dos analistas, com propostas para você decidir."
        about={ABOUT}
      />
      {query.isPending && (
        <div className="flex flex-col gap-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-40 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data &&
        (query.data.strategies.length === 0 ? (
          <EmptyState title="Nenhuma estratégia com entradas decididas ainda" />
        ) : (
          <div className="flex flex-col gap-3">
            {query.data.strategies.map((s) => (
              <StrategyCard key={s.key} s={s} />
            ))}
          </div>
        ))}
    </div>
  );
}
