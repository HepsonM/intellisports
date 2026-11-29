"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { toast } from "sonner";

import { Callout } from "@/components/patterns/callout";
import { MetricCard } from "@/components/patterns/metric-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import type { GoalSignalSection } from "@/lib/types";

const VERDICTS = {
  approved: "Aprovado: os números do jogo antecipam o gol além da base.",
  rejected: "Reprovado: os números do jogo não acrescentam ao minuto, ao placar e à força dos times.",
  inconclusive: "Inconclusivo: o teste não fechou até o prazo.",
};

const WEIGHTS: Record<string, string> = {
  intercept: "Ajuste geral",
  pressure_own: "Pressão do time",
  pressure_opp: "Pressão do adversário",
  shots_on_10: "Chutes no gol (10 min)",
  shots_10: "Chutes (10 min)",
  xg_10: "xG (10 min)",
  corners_10: "Escanteios (10 min)",
};

const ROWS: [string, string][] = [
  ["hypothesis", "Hipótese"],
  ["model", "Modelo"],
  ["sample", "Amostra"],
  ["criterion", "Critério de aprovação"],
  ["stop_rule", "Regra de parada"],
  ["note", "Atenção"],
];

/** Pré-registro "quando o gol tende a sair": os sinais do jogo contra a base do modelo ao vivo v2. */
export function GoalSignalProtocolCard({ section }: { section: GoalSignalSection }) {
  const client = useQueryClient();
  const register = useMutation({
    mutationFn: () => api("/api/observation/goal-signal", { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["observation"] });
      toast.success("Protocolo registrado", { description: "Congelado com data e código. Soma 1 no N." });
    },
    onError: (e) => toast.error("Não foi possível registrar", { description: e.message }),
  });
  const p = section.protocol ?? {};
  const trainTarget = section.train_target ?? 150;
  const testTarget = section.test_target ?? 300;
  const train = section.train_games ?? 0;
  const test = section.test_games ?? 0;
  const training = train < trainTarget;
  const done = training ? train : test;
  const target = training ? trainTarget : testTarget;
  const r = section.result;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Quando o gol tende a sair (protocolo v1)</CardTitle>
        <CardDescription>
          Pressão, chutes no gol, chutes, xG e escanteios dos últimos 10 minutos antecipam o gol nos 10 minutos
          seguintes? A comparação é com o modelo ao vivo v2, que já sabe o minuto, o placar, as expulsões e a força dos
          times. Soma 1 no N.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        <dl className="grid gap-2">
          {ROWS.filter(([key]) => p[key]).map(([key, label]) => (
            <div key={key} className="grid gap-0.5 sm:grid-cols-[11rem_1fr] sm:gap-3">
              <dt className="text-muted-foreground">{label}</dt>
              <dd>{String(p[key])}</dd>
            </div>
          ))}
        </dl>
        {!section.registered ? (
          <div className="flex flex-col items-start gap-2">
            <Callout tone="honest" title="Registrar é definitivo">
              O protocolo fica congelado com data e código e soma 1 no N de tentativas.
            </Callout>
            <Button className="h-11" onClick={() => register.mutate()} disabled={register.isPending}>
              Registrar o protocolo (soma 1 no N)
            </Button>
          </div>
        ) : (
          <>
            <p className="text-muted-foreground text-xs">
              Registrado em {formatDateTime(section.registered_at ?? "")} · código {section.protocol_hash?.slice(0, 8)}
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              <MetricCard
                label="Jogos de ajuste"
                value={`${Math.min(train, trainTarget)} de ${trainTarget}`}
                hint="O modelo é ajustado uma vez com eles"
              />
              <MetricCard
                label="Jogos de teste"
                value={`${test} de ${testTarget}`}
                hint="Só jogos com apito depois do registro"
              />
            </div>
            <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
              <div className="bg-primary h-full" style={{ width: `${Math.min(1, done / target) * 100}%` }} />
            </div>
            {section.weights && (
              <div className="flex flex-col gap-1">
                <span className="text-muted-foreground text-xs">
                  Pesos do ajuste (congelados; positivo = mais chance de gol do que a base diz). Ver os pesos não revela
                  nada do teste.
                </span>
                <div className="grid gap-1 text-xs sm:grid-cols-2">
                  {Object.entries(section.weights).map(([k, v]) => (
                    <span key={k} className="flex justify-between rounded border px-2 py-1">
                      <span>{WEIGHTS[k] ?? k}</span>
                      <span className="tabular-nums">{v.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}</span>
                    </span>
                  ))}
                </div>
              </div>
            )}
            {!section.ready || !r ? (
              <p className="text-muted-foreground flex items-start gap-2">
                <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <span>
                  O resultado do teste fica guardado até {testTarget} jogos (ou {String(p.deadline ?? "o prazo")}). Com
                  tamanho fixo, não dá para parar antes.
                </span>
              </p>
            ) : (
              <div className="flex flex-col gap-2">
                <div className="grid gap-2 sm:grid-cols-3">
                  <MetricCard
                    label="Erro da base (log loss)"
                    value={r.base_log_loss === null ? "–" : r.base_log_loss.toLocaleString("pt-BR")}
                  />
                  <MetricCard
                    label="Erro do modelo"
                    value={r.model_log_loss === null ? "–" : r.model_log_loss.toLocaleString("pt-BR")}
                    hint={r.gain === null ? undefined : `Ganho ${formatPct(r.gain, 2)}`}
                  />
                  <MetricCard label="p" value={r.p_value === null ? "–" : r.p_value.toLocaleString("pt-BR")} />
                </div>
                <Callout tone={r.verdict === "approved" ? "info" : "honest"} title={VERDICTS[r.verdict]}>
                  Resultado congelado: jogos novos não mudam mais este número.
                </Callout>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
