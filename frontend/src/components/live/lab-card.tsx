"use client";

import { useQuery } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";

import { ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import { cn } from "@/lib/utils";

type Summary = {
  games: number;
  alerts: number;
  settled: number;
  wins: number;
  hit_rate: number | null;
  profit: number;
  roi: number | null;
  avg_odd: number | null;
  market_prob: number | null;
  lower_bound?: number;
  p_value?: number | null;
};

type Candidate = {
  base_rule: string;
  label: string;
  config_hash: string;
  training: Summary;
};

type Cycle = {
  id: number;
  created_at: string;
  status: "validating" | "finished";
  train_games: number;
  variations: number;
  new_trials: number;
  protocol_hash: string;
  candidates: Candidate[];
  result: {
    verdict?: string;
    alpha?: number;
    deadline?: string;
    candidates?: { config_hash: string; validation: Summary; done: boolean; verdict: "approved" | "rejected" | null }[];
  } | null;
  finished_at: string | null;
};

type LabView = {
  protocol: {
    min_training_games: number;
    min_training_entries: number;
    candidates: number;
    validation_entries: number;
    validation_weeks: number;
    alpha: number;
  };
  games_ready: number;
  data_start: string;
  cycles: Cycle[];
};

const pct = (v: number | null | undefined, d = 0) => (v === null || v === undefined ? "–" : formatPct(v, d));

function SummaryLine({ s }: { s: Summary }) {
  return (
    <span className="tabular-nums">
      {s.settled} entradas · acerto {pct(s.hit_rate)} × mercado {pct(s.market_prob)} ·{" "}
      <span className={cn(s.profit > 0 ? "text-up" : s.profit < 0 ? "text-down" : "")}>ROI {pct(s.roi, 1)}</span>
    </span>
  );
}

export function LabCard() {
  const query = useQuery({ queryKey: ["lab"], queryFn: () => api<LabView>("/api/live/lab"), refetchInterval: 300_000 });
  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else {
    const d = query.data;
    const p = d.protocol;
    const progress = Math.min(1, d.games_ready / p.min_training_games);
    body = (
      <div className="flex flex-col gap-4 text-sm">
        <ol className="text-muted-foreground list-decimal space-y-1 pl-5">
          <li>Para cada regra ativa, o laboratório testa até 9 variações (pressão ±10 e o sinal principal ±1).</li>
          <li>
            <strong>Treino</strong>: replay nos jogos gravados antes do ciclo (precisa de {p.min_training_games}+ jogos
            com odds ao vivo). Ficam as variações com {p.min_training_entries}+ entradas e lucro médio positivo; as{" "}
            {p.candidates} melhores pelo limite inferior (média − 1 erro-padrão).
          </li>
          <li>
            <strong>Validação</strong>: as candidatas ficam congeladas e são medidas só em jogos <em>depois</em> do
            início do ciclo, até {p.validation_entries} entradas cada (ou {p.validation_weeks} semanas).
          </li>
          <li>
            <strong>Aprovação</strong>: lucro médio por entrada acima de zero, à odd real (com a{" "}
            <Term id="margem">margem</Term>), com p &lt; {p.alpha} ÷ {p.candidates}. A aprovada vira regra &quot;Lab ·
            …&quot;; cada variação nova soma 1 no <Term id="n-tentativas">N</Term>.
          </li>
        </ol>
        {d.cycles.length === 0 && (
          <div className="flex flex-col gap-1">
            <p>
              Jogos prontos para o primeiro treino: <strong>{d.games_ready}</strong> de {p.min_training_games} (jogos
              encerrados com odds ao vivo, desde {formatDateTime(d.data_start)}). O laboratório roda sozinho uma vez por
              dia, de madrugada.
            </p>
            <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
              <div className="bg-primary h-full" style={{ width: `${progress * 100}%` }} />
            </div>
          </div>
        )}
        {d.cycles.map((c) => {
          const validation = new Map((c.result?.candidates ?? []).map((r) => [r.config_hash, r]));
          return (
            <div key={c.id} className="flex flex-col gap-2 rounded-xl border p-3">
              <p className="font-medium">
                Ciclo {c.id} · {c.status === "validating" ? "em validação" : "encerrado"}
              </p>
              <p className="text-muted-foreground text-xs">
                Começou em {formatDateTime(c.created_at)} · treino em {c.train_games} jogos · {c.variations} variações (
                {c.new_trials} novas no N) · protocolo {c.protocol_hash.slice(0, 8)}
                {c.result?.deadline && c.status === "validating" && ` · prazo ${formatDateTime(c.result.deadline)}`}
              </p>
              {c.candidates.length === 0 ? (
                <p>Nenhuma variação teve lucro médio positivo no treino. Nada foi para validação.</p>
              ) : (
                <ul className="flex flex-col gap-2">
                  {c.candidates.map((cand) => {
                    const v = validation.get(cand.config_hash);
                    return (
                      <li key={cand.config_hash} className="rounded-lg border px-3 py-2">
                        <p>
                          {cand.base_rule.replace("Modelo · ", "")} · <strong>{cand.label}</strong>
                          {v?.verdict && (
                            <span
                              className={cn(
                                "ml-2 text-xs font-semibold",
                                v.verdict === "approved" ? "text-up" : "text-down",
                              )}
                            >
                              {v.verdict === "approved" ? "APROVADA" : "REPROVADA"}
                            </span>
                          )}
                        </p>
                        <p className="text-muted-foreground text-xs">
                          Treino: <SummaryLine s={cand.training} />
                        </p>
                        <p className="text-xs">
                          Validação (jogos novos):{" "}
                          {v ? (
                            <>
                              <SummaryLine s={v.validation} />
                              {v.validation.p_value !== null && v.validation.p_value !== undefined && (
                                <span className="text-muted-foreground"> · p {v.validation.p_value.toFixed(3)}</span>
                              )}
                            </>
                          ) : (
                            <span className="text-muted-foreground">aguardando jogos novos</span>
                          )}
                        </p>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FlaskConical className="text-primary size-5" aria-hidden="true" /> Laboratório adaptativo
        </CardTitle>
        <CardDescription>
          Procura as variações de regra mais consistentes sem se enganar: aprende no passado e só confia no que se
          confirma em jogos novos.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}
