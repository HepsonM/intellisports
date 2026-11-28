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
import type { LineValueSection } from "@/lib/types";

const VERDICTS = {
  approved: "Aprovado: lucro médio acima de zero com significância e CLV positivo.",
  rejected: "Reprovado: a diferença contra a Pinnacle não virou lucro depois da margem.",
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

/** Pré-registro do valor dos cartões contra a Pinnacle: protocolo, registro e andamento (sem espiar). */
const KINDS = {
  cards: {
    endpoint: "/api/observation/line-value",
    title: "Valor dos cartões contra a Pinnacle (protocolo v1)",
    intro:
      "A tela Odds de valor mostra diferenças grandes entre o modelo de cartões e a Pinnacle. Contra a casa mais afiada, isso pode ser erro do modelo ou valor de verdade: só jogos novos, com a regra congelada antes, respondem. Soma 1 no N.",
    book: "Só a Pinnacle.",
    count: "Cartões na conta da casa (amarelo 1, vermelho 2; cartão de técnico não conta).",
    unit: "cartões",
  },
  shots_on: {
    endpoint: "/api/observation/line-value-shots",
    title: "Valor dos chutes no gol contra a Bet365 (protocolo v1)",
    intro:
      "O modelo de chutes no gol foi o mais preciso no histórico (2,9% melhor que a média da liga na Europa). A Bet365 é a única casa com este mercado na fonte, com margem maior: a pergunta é se a diferença sobra depois dela. Soma 1 no N.",
    book: "Só a Bet365.",
    count: "Chutes no gol dos dois times pela API-Football (a contagem da casa pode diferir: bloqueados, trave).",
    unit: "chutes no gol",
  },
  team_corners: {
    endpoint: "/api/observation/line-value-team-corners",
    title: "Valor dos escanteios por time contra a Pinnacle (protocolo v1)",
    intro:
      "O modelo de escanteios por time foi o mais preciso no histórico (8% melhor que a média de mando), mas boa parte disso vem da força relativa, que a casa já precifica. A pergunta é se o resto do modelo sabe algo que a linha não sabe. Soma 1 no N.",
    book: "Só a Pinnacle; uma entrada por jogo somando os dois times.",
    count: "Escanteios do time pela API-Football (campo ausente = 0).",
    unit: "escanteios por time",
  },
} as const;

/** Pré-registro do valor de um mercado de linhas: protocolo, registro e andamento (sem espiar). */
export function LineValueProtocolCard({
  section,
  kind = "cards",
}: {
  section: LineValueSection;
  kind?: keyof typeof KINDS;
}) {
  const info = KINDS[kind];
  const client = useQueryClient();
  const register = useMutation({
    mutationFn: () => api(info.endpoint, { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["observation"] });
      toast.success("Protocolo registrado", { description: "Congelado com data e código. Soma 1 no N." });
    },
    onError: (e) => toast.error("Não foi possível registrar", { description: e.message }),
  });
  const p = section.protocol;
  const target = section.target ?? 300;
  const collected = section.collected ?? 0;
  const r = section.result;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{info.title}</CardTitle>
        <CardDescription>{info.intro}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        <dl className="grid gap-2">
          <div className="grid gap-0.5 sm:grid-cols-[11rem_1fr] sm:gap-3">
            <dt className="text-muted-foreground">Regra congelada</dt>
            <dd>
              {info.book} Uma entrada por jogo: a linha e o lado (mais ou menos) de maior diferença entre o modelo e a
              casa sem a <Term id="margem">margem</Term>, com 5 pontos ou mais e odd entre 1,40 e 5,00, decidida pela
              última foto de odds tirada mais de 1 hora antes do apito. <Term id="clv">CLV</Term> contra a foto de 1
              hora antes. {info.count}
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
              registro contam. Mudar a regra depois (outra folga, outra casa) seria um teste novo.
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
              <MetricCard label="Jogos decididos" value={String(section.games ?? 0)} hint="Com ou sem entrada" />
              <MetricCard label={`Entradas de ${info.unit}`} value={`${collected} de ${target}`} hint="Com resultado" />
              <MetricCard
                label="Aguardando resultado"
                value={String(section.pending ?? 0)}
                hint="Jogos ainda sem fim"
              />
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
                <div className="grid gap-2 sm:grid-cols-4">
                  <MetricCard
                    label="Acerto"
                    value={r.hit_rate === null ? "–" : formatPct(r.hit_rate, 0)}
                    hint={
                      r.market_prob === null
                        ? undefined
                        : `Pinnacle previa ${formatPct(r.market_prob, 0)}; modelo ${formatPct(r.model_prob ?? 0, 0)}`
                    }
                  />
                  <MetricCard
                    label="Lucro médio por entrada"
                    value={r.roi === null ? "–" : formatPct(r.roi, 1)}
                    hint={r.roi_ci ? `IC 95%: ${formatPct(r.roi_ci[0], 1)} a ${formatPct(r.roi_ci[1], 1)}` : undefined}
                    tone={r.roi !== null && r.roi < 0 ? "down" : undefined}
                  />
                  <MetricCard
                    label="CLV médio"
                    value={r.clv === null ? "–" : formatPct(r.clv, 1)}
                    hint={`${r.clv_entries} com fechamento`}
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
