"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Binoculars, CheckCircle2, CircleAlert, Clock, Lock } from "lucide-react";
import { useState } from "react";

import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatBrl, formatDateTime, formatPct } from "@/lib/api";
import { BOOKMAKER_NAMES } from "@/lib/football";
import type { BetsBlock, ObservationView, PressureSection, PressureV2Section } from "@/lib/types";
import { cn } from "@/lib/utils";

const KEY = ["observation"];
const ORIGIN_NAMES: Record<string, string> = {
  manual: "Palpites manuais",
  signal: "Sinais aprovados",
};

function signedPct(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined) return "–";
  return `${value > 0 ? "+" : ""}${formatPct(value, digits)}`;
}

function formatP(value: number | null | undefined) {
  if (value === null || value === undefined) return "–";
  return value < 0.001 ? "< 0,001" : value.toLocaleString("pt-BR", { maximumFractionDigits: 3 });
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" });
}

function Metric({ label, value, hint, tone }: { label: React.ReactNode; value: string; hint?: string; tone?: string }) {
  return (
    <div className="rounded-xl border p-3">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className={cn("font-heading text-xl font-semibold tabular-nums", tone)}>{value}</p>
      {hint && <p className="text-muted-foreground text-xs">{hint}</p>}
    </div>
  );
}

function BetsCard({ title, block }: { title: string; block: BetsBlock }) {
  const refs = Object.entries(block.clv);
  return (
    <div className="flex flex-col gap-3 rounded-xl border p-4">
      <p className="font-medium">{title}</p>
      <div className="grid gap-2 sm:grid-cols-4">
        <Metric
          label="Apostas"
          value={String(block.bets)}
          hint={`${block.open} aberta(s), ${block.settled} liquidada(s)`}
        />
        <Metric
          label="Lucro"
          value={formatBrl(block.profit)}
          hint={`de ${formatBrl(block.staked)} apostados`}
          tone={block.profit > 0 ? "text-up" : block.profit < 0 ? "text-down" : undefined}
        />
        <Metric
          label={<Term id="roi">ROI</Term>}
          value={signedPct(block.roi)}
          hint={
            block.roi_ci
              ? `IC 95%: ${signedPct(block.roi_ci[0])} a ${signedPct(block.roi_ci[1])}`
              : "Intervalo com 10+ liquidadas"
          }
        />
        <Metric
          label="Acertos"
          value={block.settled ? formatPct(block.won / block.settled, 0) : "–"}
          hint="Acertar muito não é dar lucro"
        />
      </div>
      <div>
        <p className="text-sm font-medium">
          <Term id="clv">CLV</Term> por referência de fechamento
        </p>
        {refs.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            Ainda sem fechamento importado para estas apostas. O coletor busca o da Pinnacle uma vez por dia e os CSVs a
            cada 3 dias e meio.
          </p>
        ) : (
          <table className="mt-1 w-full text-sm">
            <thead className="text-muted-foreground text-left text-xs">
              <tr>
                <th className="py-1 font-normal">Referência</th>
                <th className="py-1 font-normal">Apostas</th>
                <th className="py-1 font-normal">CLV médio</th>
                <th className="py-1 font-normal">p (CLV &gt; 0)</th>
              </tr>
            </thead>
            <tbody>
              {refs.map(([ref, stat]) => (
                <tr key={ref} className="border-t">
                  <td className="py-1">{BOOKMAKER_NAMES[ref] ?? ref}</td>
                  <td className="py-1 tabular-nums">{stat.n}</td>
                  <td className={cn("py-1 tabular-nums", stat.mean > 0 ? "text-up" : "text-down")}>
                    {signedPct(stat.mean, 2)}
                  </td>
                  <td className="py-1 tabular-nums">{formatP(stat.p_value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

const VERDICTS = {
  approved: {
    text: "Aprovado: a pressão trouxe informação além da força dos times.",
    tone: "text-up",
    next: "Isso ainda não é lucro: o próximo passo seria um pré-registro novo contra as odds ao vivo.",
  },
  rejected: {
    text: "Reprovado: o time pressionando não marcou mais do que a força dos times já previa.",
    tone: "text-down",
    next: "A pressão continua só como ilustração do jogo, fora do modelo e dos sinais.",
  },
  inconclusive: {
    text: "Inconclusivo: amostra menor que a mínima do protocolo.",
    tone: "",
    next: "Para decidir, seria preciso um pré-registro novo, que soma outra tentativa no N.",
  },
} as const;

function PressureCard({ section }: { section: PressureSection }) {
  const progress = Math.min(1, section.qualified / section.min_goals);
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          A <Term id="pressao">pressão</Term> prevê o próximo gol?
        </CardTitle>
        <CardDescription>
          Pré-registrado, soma 1 no N. Para cada gol, a pressão é medida com fotos até 2 minutos antes dele (sem o
          próprio lance). Quando um time tem 10 pontos ou mais de pressão a mais, ele marca o próximo gol mais vezes do
          que a força dos times (odds pré-jogo e expulsões) previa?
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <div className="grid gap-2 sm:grid-cols-3">
          <Metric label="Jogos acompanhados" value={String(section.games)} hint="Desde o início da observação" />
          <Metric label="Gols medidos" value={String(section.goals)} hint="Com foto até 2 min antes" />
          <Metric
            label="Gols qualificados"
            value={`${section.qualified} de ${section.min_goals}`}
            hint="Diferença de pressão de 10+ pontos"
          />
        </div>
        <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
          <div className="bg-primary h-full" style={{ width: `${progress * 100}%` }} />
        </div>
        {!section.ready || !section.result ? (
          <p className="text-muted-foreground flex items-start gap-2">
            <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>
              Resultado escondido até a <Term id="regra-parada">regra de parada</Term>: a data mínima com 60 gols
              qualificados, ou 31/05/2027. Ver o placar parcial e parar quando ele está bonito transformaria ruído em
              &quot;descoberta&quot;.
            </span>
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            <div className="grid gap-2 sm:grid-cols-3">
              <Metric
                label="Time pressionando marcou"
                value={section.result.observed_rate === null ? "–" : formatPct(section.result.observed_rate)}
              />
              <Metric
                label="Previsto pela força dos times"
                value={section.result.expected_rate === null ? "–" : formatPct(section.result.expected_rate)}
              />
              <Metric label="p (unilateral)" value={formatP(section.result.p_value)} hint="Aprovação: p < 0,05" />
            </div>
            {section.verdict && (
              <p className={cn("font-medium", VERDICTS[section.verdict].tone)}>
                {VERDICTS[section.verdict].text}{" "}
                <span className="text-muted-foreground font-normal">{VERDICTS[section.verdict].next}</span>
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function PressureV2Card({ section }: { section: PressureV2Section }) {
  const client = useQueryClient();
  const register = useMutation({
    mutationFn: () => api<ObservationView>("/api/observation/pressure-v2", { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
  const target = section.target ?? 500;
  const qualified = section.qualified ?? 0;
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <Term id="pressao">Pressão</Term> v2: todos os jogos de 11 competições
        </CardTitle>
        <CardDescription>
          Mesma pergunta e mesmo índice do v1, com a amostra do plano Pro da API-Football: todos os jogos encerrados das
          5 ligas, Champions, Liga Europa, Championship, Copa do Brasil, Libertadores e Série B, só com odds pré-jogo
          para a força dos times. Tamanho fixo: os primeiros {target} gols qualificados. Soma 1 no N. O v1 é um pedaço
          desta amostra, então os dois não são provas independentes.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {!section.registered ? (
          <div className="flex flex-col items-start gap-2">
            <p className="text-muted-foreground">Ainda não registrado. Só jogos com apito depois do registro contam.</p>
            <Button className="h-11" onClick={() => register.mutate()} disabled={register.isPending}>
              Registrar o protocolo v2
            </Button>
          </div>
        ) : (
          <>
            <p className="text-muted-foreground text-xs">
              Registrado em {formatDateTime(section.registered_at ?? "")} · código {section.protocol_hash?.slice(0, 8)}
            </p>
            <div className="grid gap-2 sm:grid-cols-4">
              <Metric label="Jogos medidos" value={String(section.games ?? 0)} hint="Encerrados, com odds pré-jogo" />
              <Metric
                label="Jogos sem odds"
                value={String(section.games_without_odds ?? 0)}
                hint="Ficam de fora da amostra"
              />
              <Metric label="Gols medidos" value={String(section.goals ?? 0)} hint="Com foto até 2 min antes" />
              <Metric label="Gols qualificados" value={`${qualified} de ${target}`} hint="Diferença de 10+ pontos" />
            </div>
            <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
              <div className="bg-primary h-full" style={{ width: `${Math.min(1, qualified / target) * 100}%` }} />
            </div>
            {!section.ready || !section.result ? (
              <p className="text-muted-foreground flex items-start gap-2">
                <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <span>
                  Resultado escondido até {target} gols qualificados (ou 31/05/2027). Com tamanho fixo, não dá para
                  parar no momento em que o placar parcial agrada.
                </span>
              </p>
            ) : (
              <div className="flex flex-col gap-2">
                <div className="grid gap-2 sm:grid-cols-3">
                  <Metric
                    label="Time pressionando marcou"
                    value={section.result.observed_rate === null ? "–" : formatPct(section.result.observed_rate)}
                  />
                  <Metric
                    label="Previsto pela força dos times"
                    value={section.result.expected_rate === null ? "–" : formatPct(section.result.expected_rate)}
                  />
                  <Metric label="p (unilateral)" value={formatP(section.result.p_value)} hint="Aprovação: p < 0,05" />
                </div>
                {section.verdict && (
                  <p className={cn("font-medium", VERDICTS[section.verdict].tone)}>
                    {VERDICTS[section.verdict].text}{" "}
                    <span className="text-muted-foreground font-normal">{VERDICTS[section.verdict].next}</span>
                  </p>
                )}
              </div>
            )}
          </>
        )}
        {register.isError && <p className="text-destructive">Não foi possível registrar agora.</p>}
      </CardContent>
    </Card>
  );
}

function NotStarted({ view }: { view: ObservationView }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const start = useMutation({
    mutationFn: () => api<ObservationView>("/api/observation/start", { method: "POST" }),
    onSuccess: (data) => {
      client.setQueryData(KEY, data);
      client.invalidateQueries({ queryKey: ["trials"] });
    },
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Protocolo (congelado ao começar)</CardTitle>
        <CardDescription>
          Nenhum componente passou no Avaliador, então a observação não mede sinais: mede seus palpites, a pressão e as
          regras de alerta, com jogos e odds que ninguém viu antes. Ao começar, as perguntas e os critérios abaixo ficam
          congelados por {view.protocol.min_days} dias.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {view.protocol.questions.map((q) => (
          <div key={q.id} className="rounded-xl border p-3">
            <p className="font-medium">
              {q.name}{" "}
              <span className="text-muted-foreground text-xs font-normal">
                {q.counts_in_n ? "· soma 1 no N" : "· fora do N"}
              </span>
            </p>
            <p className="text-muted-foreground">{q.hypothesis}</p>
            <p className="text-muted-foreground text-xs">Critério: {q.criterion}</p>
            {q.stop_rule && <p className="text-muted-foreground text-xs">Parada: {q.stop_rule}</p>}
          </div>
        ))}
        <p className="text-muted-foreground">
          <strong>Acompanhamento automático:</strong> {view.protocol.auto_track_rule} Custo: só a cota grátis da
          API-Football.
        </p>
        {start.isError && (
          <p role="alert" className="text-down">
            {start.error.message}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          {confirming ? (
            <>
              <Button className="h-11" onClick={() => start.mutate()} disabled={start.isPending}>
                Confirmar: congelar e começar
              </Button>
              <Button variant="ghost" className="h-11" onClick={() => setConfirming(false)}>
                Cancelar
              </Button>
            </>
          ) : (
            <Button className="h-11" onClick={() => setConfirming(true)}>
              Começar a observação
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function CollectionCard({ view }: { view: ObservationView }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Coleta automática</CardTitle>
        <CardDescription>
          O coletor atualiza sozinho o calendário (e liquida as apostas), o fechamento da Pinnacle e os CSVs. As odds
          atuais continuam no seu clique, porque gastam créditos.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col gap-2 text-sm">
          {view.collection.map((job) => (
            <li key={job.name} className="flex items-start gap-2 rounded-xl border p-3">
              {job.ok === null ? (
                <Clock className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden="true" />
              ) : job.ok ? (
                <CheckCircle2 className="text-up mt-0.5 size-4 shrink-0" aria-hidden="true" />
              ) : (
                <CircleAlert className="text-down mt-0.5 size-4 shrink-0" aria-hidden="true" />
              )}
              <span>
                <span className="font-medium">{job.label}</span>{" "}
                <span className="text-muted-foreground text-xs">
                  (a cada {job.every_hours.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} h)
                </span>
                <span className="text-muted-foreground block text-xs">
                  {job.last_run_at ? `Última: ${formatDateTime(job.last_run_at)} · ${job.detail}` : "Ainda não rodou."}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

export default function ObservationPage() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: KEY,
    queryFn: () => api<ObservationView>("/api/observation"),
    refetchInterval: 120_000,
  });
  const autoTrack = useMutation({
    mutationFn: (active: boolean) =>
      api<ObservationView>("/api/observation/auto-track", { method: "PUT", body: { active } }),
    onSuccess: (data) => client.setQueryData(KEY, data),
  });
  const finish = useMutation({
    mutationFn: () => api<ObservationView>("/api/observation/finish", { method: "POST" }),
    onSuccess: (data) => client.setQueryData(KEY, data),
  });

  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const view = query.data;
  const report = view.report;

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-heading flex items-center gap-2 text-2xl font-semibold">
          <Binoculars className="text-primary size-5" aria-hidden="true" />{" "}
          <Term id="observacao">Observação no papel</Term>
        </h1>
        <p className="text-muted-foreground">
          Fase 9: o sistema roda por pelo menos 3 meses como se fosse de verdade, sempre no papel, e no fim sai um
          relatório honesto. A maioria dos apostadores perde dinheiro por causa da margem das casas; a observação existe
          para medir isso, não para incentivar apostas.
        </p>
      </div>

      {!view.started || !report ? (
        <NotStarted view={view} />
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle>{view.finished_at ? "Relatório final (congelado)" : "Andamento"}</CardTitle>
              <CardDescription>
                Começou em {formatDate(view.started_at!)}; relatório final a partir de {formatDate(view.min_end_at!)}.
                Protocolo congelado (versão {view.protocol.version}, código {view.protocol_hash?.slice(0, 8)}).
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
                <div
                  className="bg-primary h-full"
                  style={{ width: `${Math.min(100, (report.days_elapsed / report.days_total) * 100)}%` }}
                />
              </div>
              <p>
                Dia {Math.min(report.days_elapsed, report.days_total)} de {report.days_total}.
                {view.finished_at && ` Relatório gerado em ${formatDateTime(view.finished_at)}.`}
              </p>
              {!view.finished_at && (
                <label className="flex min-h-11 items-start gap-3">
                  <input
                    type="checkbox"
                    className="mt-0.5 size-4"
                    checked={view.auto_track}
                    disabled={autoTrack.isPending}
                    onChange={(e) => autoTrack.mutate(e.target.checked)}
                  />
                  <span>
                    Acompanhar sozinho um jogo por dia, pela regra do protocolo
                    <span className="text-muted-foreground block text-xs">{view.protocol.auto_track_rule}</span>
                  </span>
                </label>
              )}
              {view.can_finish && (
                <div className="flex flex-col gap-1">
                  <Button className="h-11 w-fit" onClick={() => finish.mutate()} disabled={finish.isPending}>
                    Gerar e congelar o relatório final
                  </Button>
                  {finish.isError && (
                    <p role="alert" className="text-down">
                      {finish.error.message}
                    </p>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Apostas no papel</CardTitle>
              <CardDescription>
                Descritivo, fora do N. O que importa é o <Term id="clv">CLV</Term>: o ROI de poucas apostas é quase só{" "}
                <Term id="variancia">variância</Term>. Critério do protocolo: CLV médio acima de zero com p &lt; 0,05,
                com 100 apostas ou mais. Sinais gerados no período: {report.bets.signals}.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              {report.bets.all.bets === 0 ? (
                <EmptyState title="Nenhuma aposta no papel ainda">
                  Registre palpites em Sinais e apostas: cada um passa pelo Agente de Risco e entra aqui com o CLV
                  quando o fechamento chegar.
                </EmptyState>
              ) : (
                <>
                  <BetsCard title="Todas" block={report.bets.all} />
                  {Object.entries(report.bets.by_origin).map(([origin, block]) => (
                    <BetsCard key={origin} title={ORIGIN_NAMES[origin] ?? origin} block={block} />
                  ))}
                </>
              )}
            </CardContent>
          </Card>

          <PressureCard section={report.pressure} />
          {report.pressure_v2 && <PressureV2Card section={report.pressure_v2} />}

          <Card>
            <CardHeader>
              <CardTitle>
                Regras de <Term id="alerta">alerta</Term>
              </CardTitle>
              <CardDescription>
                Cada regra já somou 1 no N ao ser criada. Aqui: em quantos alertas saiu gol nos 15 minutos seguintes,
                contra o que o modelo ao vivo previa para aquele minuto.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {report.alerts.length === 0 ? (
                <p className="text-muted-foreground text-sm">Nenhuma regra criada. Crie em Ao vivo.</p>
              ) : (
                <table className="w-full text-sm">
                  <thead className="text-muted-foreground text-left text-xs">
                    <tr>
                      <th className="py-1 font-normal">Regra</th>
                      <th className="py-1 font-normal">Alertas</th>
                      <th className="py-1 font-normal">Gol em 15 min</th>
                      <th className="py-1 font-normal">Previsto</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.alerts.map((rule) => (
                      <tr key={rule.rule_id} className="border-t">
                        <td className="py-1">{rule.name}</td>
                        <td className="py-1 tabular-nums">
                          {rule.alerts} ({rule.evaluated} encerrados)
                        </td>
                        <td className="py-1 tabular-nums">
                          {rule.goal_rate === null ? "–" : formatPct(rule.goal_rate)}
                        </td>
                        <td className="py-1 tabular-nums">
                          {rule.expected_rate === null ? "–" : formatPct(rule.expected_rate)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </>
      )}

      <CollectionCard view={view} />
    </div>
  );
}
