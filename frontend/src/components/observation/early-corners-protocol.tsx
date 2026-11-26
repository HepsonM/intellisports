"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { toast } from "sonner";

import { Callout } from "@/components/patterns/callout";
import { MetricCard } from "@/components/patterns/metric-card";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import type { EarlyCornersSection } from "@/lib/types";

const VERDICTS = {
  approved: "Aprovado: lucro médio acima de zero com significância.",
  rejected: "Reprovado: sem lucro significativo depois da margem.",
  inconclusive: "Inconclusivo: a amostra não fechou até o prazo.",
};

const ROWS: [string, string][] = [
  ["hypothesis", "Hipótese"],
  ["market", "Mercado e preço"],
  ["sample", "Amostra"],
  ["estimate", "Estimativa"],
  ["criterion", "Critério de aprovação"],
  ["stop_rule", "Regra de parada"],
  ["no_clv", "Limitação"],
];

/** Pré-registro do escanteio nos 10 primeiros minutos: protocolo por extenso, registro e andamento (sem espiar). */
export function EarlyCornersProtocolCard({ section }: { section: EarlyCornersSection }) {
  const client = useQueryClient();
  const register = useMutation({
    mutationFn: () => api("/api/observation/early-corners", { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["observation"] });
      toast.success("Protocolo registrado", { description: "Congelado com data e código. Soma 1 no N." });
    },
    onError: (e) => toast.error("Não foi possível registrar", { description: e.message }),
  });
  const p = section.protocol;
  const calibTarget = section.calibration_target ?? Number(p.calibration_games ?? 100);
  const testTarget = section.test_target ?? Number(p.test_games ?? 300);
  const calib = section.calibration_games ?? 0;
  const test = section.test_games ?? 0;
  const r = section.result;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Escanteio nos 10 primeiros minutos (protocolo v1)</CardTitle>
        <CardDescription>
          A casa erra o preço desse mercado em relação à linha de escanteios da Pinnacle? Duas fases fixas:{" "}
          {calibTarget} jogos de calibração, sem apostas, e {testTarget} jogos de teste. Soma 1 no N.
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
          <div className="grid gap-0.5 sm:grid-cols-[11rem_1fr] sm:gap-3">
            <dt className="text-muted-foreground">Regra de aposta</dt>
            <dd>
              Na fase de teste, 1 unidade no lado em que a estimativa passa da chance da casa sem{" "}
              <Term id="margem">margem</Term> por {formatPct(Number(p.edge ?? 0.05), 0)} ou mais.
            </dd>
          </div>
        </dl>
        {!section.registered ? (
          <div className="flex flex-col items-start gap-2">
            <Callout tone="honest" title="Registrar é definitivo">
              O protocolo fica congelado com data e código e soma 1 no N de tentativas. Só jogos com apito depois do
              registro contam. Mudar qualquer número depois seria um teste novo.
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
            <div className="grid gap-2 sm:grid-cols-3">
              <MetricCard label="Calibração" value={`${calib} de ${calibTarget}`} hint="Jogos válidos, sem apostas" />
              <MetricCard label="Teste" value={`${test} de ${testTarget}`} hint="Jogos depois da calibração" />
              <MetricCard
                label="Fora da amostra"
                value={String(section.skipped ?? 0)}
                hint="Indefinidos ou sem a linha da Pinnacle"
              />
            </div>
            <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
              <div
                className="bg-primary h-full"
                style={{ width: `${Math.min(1, (calib + test) / (calibTarget + testTarget)) * 100}%` }}
              />
            </div>
            {section.calibration && (
              <p className="text-muted-foreground">
                Calibração congelada em {formatDateTime(section.calibration.frozen_at)}: saiu escanteio até os 10&apos;
                em {formatPct(section.calibration.rate, 0)} dos {calibTarget} jogos; fator de ritmo m ={" "}
                {section.calibration.m.toLocaleString("pt-BR")} (1 seria o ritmo médio do jogo).
              </p>
            )}
            {!section.ready || !r ? (
              <p className="text-muted-foreground flex items-start gap-2">
                <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <span>
                  Resultado do teste escondido até {testTarget} jogos de teste (ou {String(p.deadline ?? "o prazo")}).
                  Com tamanho fixo, não dá para parar quando o placar parcial agrada.
                </span>
              </p>
            ) : (
              <div className="flex flex-col gap-2">
                <div className="grid gap-2 sm:grid-cols-3">
                  <MetricCard
                    label="Apostas"
                    value={String(r.bets)}
                    hint={`${r.over_bets} no mais · ${r.won} certas`}
                  />
                  <MetricCard
                    label="Lucro médio por aposta"
                    value={r.roi === null ? "–" : formatPct(r.roi, 1)}
                    hint={
                      r.roi_ci ? `IC 95%: ${formatPct(r.roi_ci[0], 1)} a ${formatPct(r.roi_ci[1], 1)}` : "Sem intervalo"
                    }
                    tone={r.roi !== null && r.roi < 0 ? "down" : undefined}
                  />
                  <MetricCard
                    label="p (lucro > 0)"
                    value={r.p_value === null ? "–" : r.p_value.toLocaleString("pt-BR")}
                  />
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
