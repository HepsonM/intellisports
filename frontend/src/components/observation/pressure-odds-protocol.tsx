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
import type { PressureOddsSection } from "@/lib/types";

const VERDICTS = {
  approved: "Aprovado: lucro médio acima de zero com significância.",
  rejected: "Reprovado: a odd ao vivo já embute o que a pressão mostra.",
  inconclusive: "Inconclusivo: a amostra não fechou até o prazo.",
};

const ROWS: [string, string][] = [
  ["hypothesis", "Hipótese"],
  ["market", "Mercado e preço"],
  ["sample", "Amostra"],
  ["criterion", "Critério de aprovação"],
  ["stop_rule", "Regra de parada"],
  ["note", "Atenção"],
];

/** Pré-registro da pressão contra a odd ao vivo do próximo gol: protocolo, registro e andamento (sem espiar). */
export function PressureOddsProtocolCard({ section }: { section: PressureOddsSection }) {
  const client = useQueryClient();
  const register = useMutation({
    mutationFn: () => api("/api/observation/pressure-odds", { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["observation"] });
      toast.success("Protocolo registrado", { description: "Congelado com data e código. Soma 1 no N." });
    },
    onError: (e) => toast.error("Não foi possível registrar", { description: e.message }),
  });
  const p = section.protocol;
  const rule = (p.rule ?? {}) as Record<string, number | string>;
  const target = section.target ?? 300;
  const collected = section.collected ?? 0;
  const r = section.result;
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <Term id="pressao">Pressão</Term> contra a odd ao vivo do próximo gol (protocolo v1)
        </CardTitle>
        <CardDescription>
          A pressão v2 compara o índice com o nosso modelo; esta pergunta compara com o preço do mercado no minuto. Se a
          odd ao vivo já embute a pressão, apostar no time que pressiona perde a margem. Soma 1 no N.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        <dl className="grid gap-2">
          <div className="grid gap-0.5 sm:grid-cols-[11rem_1fr] sm:gap-3">
            <dt className="text-muted-foreground">Regra congelada</dt>
            <dd>
              Pressão de {rule.pressure_min}+ por {rule.pressure_minutes} minutos seguidos de qualquer time, entre os
              minutos {rule.minute_from} e {rule.minute_to}, qualquer placar; uma entrada por jogo (o primeiro minuto em
              que isso acontece com odd disponível).
            </dd>
          </div>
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
              O protocolo fica congelado com data e código e soma 1 no N de tentativas. Só jogos com apito depois do
              registro contam. Mudar a regra depois seria um teste novo.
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
              <MetricCard label="Jogos processados" value={String(section.games ?? 0)} hint="Encerrados, pelo replay" />
              <MetricCard label="Entradas com odd" value={`${collected} de ${target}`} hint="Uma por jogo, no máximo" />
            </div>
            <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
              <div className="bg-primary h-full" style={{ width: `${Math.min(1, collected / target) * 100}%` }} />
            </div>
            {!section.ready || !r ? (
              <p className="text-muted-foreground flex items-start gap-2">
                <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <span>
                  Total guardado até {target} entradas (ou {String(p.deadline ?? "o prazo")}); cada entrada mostra o
                  resultado em Entradas desde 28/11/2026, por decisão do usuário. Com tamanho fixo, não dá para parar
                  antes.
                </span>
              </p>
            ) : (
              <div className="flex flex-col gap-2">
                <div className="grid gap-2 sm:grid-cols-3">
                  <MetricCard
                    label="Marcou o próximo gol"
                    value={r.hit_rate === null ? "–" : formatPct(r.hit_rate, 0)}
                    hint={
                      r.market_prob === null
                        ? undefined
                        : `Odd ao vivo sem margem previa ${formatPct(r.market_prob, 0)}`
                    }
                  />
                  <MetricCard
                    label="Lucro médio por entrada"
                    value={r.roi === null ? "–" : formatPct(r.roi, 1)}
                    hint={r.roi_ci ? `IC 95%: ${formatPct(r.roi_ci[0], 1)} a ${formatPct(r.roi_ci[1], 1)}` : undefined}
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
