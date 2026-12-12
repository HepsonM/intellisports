"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ChevronDown, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { api } from "@/lib/api";
import {
  type Breakdown,
  type Ranking,
  rankingPath,
  type Strategy,
  units,
  unitsCurve,
  verdictClass,
  whole,
} from "@/lib/results";
import { cn } from "@/lib/utils";

const ABOUT: Record<string, string> = {
  journal:
    "Quando o modelo, já calibrado, vê 5 pontos ou mais acima da casa sem a margem antes do jogo (odd de 1,40 a 5,00), anota 1 unidade. Uma por família por jogo, decidida 70 minutos antes do apito.",
  multiple:
    "Combinação de 2 ou 3 jogos próximos no horário, anotada 70 minutos antes do primeiro apito quando o modelo vê a combinação pagando acima da odd justa. Ganha só se todas as pernas ganham.",
};

/** Unidades acumuladas ao longo do tempo, com a linha do zero. */
function UnitsChart({ s, initial, stake }: { s: Strategy; initial: number; stake: number }) {
  const points = unitsCurve(s, initial, stake);
  if (points.length < 2) return null;
  const w = 600;
  const h = 180;
  const values = points.map((p) => p[1]);
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  const span = hi - lo || 1;
  const y = (v: number) => h - 8 - ((v - lo) / span) * (h - 16);
  const x = (i: number) => (i / (points.length - 1)) * w;
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ");
  return (
    <div className="flex flex-col gap-1">
      <svg viewBox={`0 0 ${w} ${h}`} className="h-44 w-full" role="img" aria-label="Unidades acumuladas">
        <line x1={0} x2={w} y1={y(0)} y2={y(0)} className="stroke-border" strokeDasharray="4 4" />
        <path d={path} fill="none" className="stroke-foreground" strokeWidth={2} />
      </svg>
      <div className="text-muted-foreground flex justify-between text-[11px]">
        <span>{new Date(points[0][0]).toLocaleDateString("pt-BR")}</span>
        <span>
          agora: {units(values[values.length - 1])} u (de {units(lo, 0)} a {units(hi, 0)})
        </span>
      </div>
      <ChartGuide title="Como ler este gráfico">
        <p>
          Cada ponto é o total de unidades depois de mais uma anotação encerrada. A linha tracejada é o zero. Subidas e
          descidas fortes com poucas anotações são normais: é a variância. O que importaria é a linha subir de forma
          consistente por centenas de anotações, e mesmo assim só um estudo registrado antes prova alguma coisa.
        </p>
      </ChartGuide>
    </div>
  );
}

function BreakdownTable({ rows, title }: { rows: Breakdown[]; title: string }) {
  if (!rows.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-muted-foreground text-xs">
          <tr className="border-b text-left">
            <th className="py-1.5 pr-3 font-medium">{title}</th>
            <th className="py-1.5 pr-3 text-right font-medium">Acertos</th>
            <th className="py-1.5 pr-3 text-right font-medium">A casa esperava</th>
            <th className="py-1.5 text-right font-medium">Unidades</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((b) => (
            <tr key={b.key} className="border-b last:border-0">
              <td className="py-1.5 pr-3">{b.label}</td>
              <td className="py-1.5 pr-3 text-right tabular-nums">
                {b.wins} de {b.entries}
              </td>
              <td className="text-muted-foreground py-1.5 pr-3 text-right tabular-nums">{whole(b.expected)}</td>
              <td className="py-1.5 text-right tabular-nums">{units(b.units)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Taxa sem sinal (acerto, chance): 52%. */
const rate = (x: number) => `${Math.round(x * 100)}%`;

const pct = (x: number | null, digits = 1) =>
  x === null
    ? "–"
    : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x * 100)
        .toFixed(digits)
        .replace(".", ",")}%`;

function Content() {
  const params = useSearchParams();
  const key = params.get("k") ?? "";
  const [details, setDetails] = useState(false);
  const query = useQuery({
    queryKey: ["strategies", "tudo"],
    queryFn: () => api<Ranking>(rankingPath("tudo")),
    refetchInterval: 120_000,
  });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const s = query.data.strategies.find((x) => x.key === key);
  if (!s)
    return (
      <EmptyState title="Estratégia não encontrada">
        <Link href="/resultados" className="text-primary hover:underline">
          Voltar ao resumo
        </Link>
      </EmptyState>
    );
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <Link href="/resultados" className="text-primary flex w-fit items-center gap-1 text-sm hover:underline">
          <ArrowLeft className="size-4" aria-hidden="true" /> Resumo
        </Link>
        <h1 className="font-heading text-2xl font-semibold tracking-tight">{s.label}</h1>
        <p className="text-muted-foreground text-sm">{ABOUT[s.kind] ?? ""}</p>
        {s.paused_reason && <p className="text-muted-foreground text-sm">Situação: {s.paused_reason}.</p>}
        <p className="text-muted-foreground text-xs">Todo o histórico, desde a primeira anotação.</p>
      </div>
      <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
        <p className={cn("text-lg font-semibold", verdictClass(s))}>{s.confidence_label}</p>
        {s.entries > 0 && (
          <dl className="grid gap-2 text-sm sm:grid-cols-[9rem_1fr]">
            <dt className="text-muted-foreground">Acertos</dt>
            <dd>
              <b>{s.wins}</b> de {s.entries}
              {s.expected_wins !== null && (
                <span className="text-muted-foreground">
                  {" "}
                  · a casa esperava {whole(s.expected_wins)} (pelas chances dela, sem a margem)
                </span>
              )}
            </dd>
            {s.break_even !== null && s.hit_rate !== null && (
              <>
                <dt className="text-muted-foreground">Para empatar</dt>
                <dd>
                  precisava acertar <b>{rate(s.break_even)}</b> (pelas odds anotadas) · acertou {rate(s.hit_rate)}
                  {s.implied !== null && (
                    <span className="text-muted-foreground"> · a casa previa {rate(s.implied)}</span>
                  )}
                  <span className="text-muted-foreground block text-xs">
                    Acertar mais do que errar não basta: só dá lucro acertar acima do que a odd exige.
                  </span>
                </dd>
              </>
            )}
            <dt className="text-muted-foreground">Resultado</dt>
            <dd>
              <b>{units(s.profit_units)} unidades</b>
              {s.profit_ci_units && (
                <span className="text-muted-foreground">
                  {" "}
                  · faixa provável de {units(s.profit_ci_units[0], 0)} a {units(s.profit_ci_units[1], 0)} (onde o
                  resultado verdadeiro provavelmente está, considerando o acaso)
                </span>
              )}
            </dd>
            <dt className="text-muted-foreground">Amostra</dt>
            <dd>
              {s.entries} de {s.target} para tirar conclusão
            </dd>
          </dl>
        )}
        <UnitsChart s={s} initial={query.data.initial} stake={query.data.stake} />
      </section>
      {s.by_market.length > 0 && (
        <section className="bg-card flex flex-col gap-2 rounded-xl border p-4">
          <h2 className="text-sm font-semibold">O que deu certo e o que deu errado</h2>
          <p className="text-muted-foreground text-xs">
            Só para aprender: escolher agora só o que deu certo seria uma hipótese nova, que precisa de estudo
            registrado antes e de jogos novos.
          </p>
          <BreakdownTable rows={s.by_market} title="Mercado" />
        </section>
      )}
      <section className="bg-card rounded-xl border">
        <button
          type="button"
          onClick={() => setDetails((v) => !v)}
          aria-expanded={details}
          className="flex w-full items-center gap-2 p-4 text-left text-sm font-semibold"
        >
          {details ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />} Ver detalhes
        </button>
        {details && (
          <div className="flex flex-col gap-4 border-t p-4 text-sm">
            <dl className="grid gap-2 sm:grid-cols-[12rem_1fr]">
              <dt className="text-muted-foreground">
                <Term id="clv">CLV</Term> médio
              </dt>
              <dd>
                {pct(s.clv, 2)}{" "}
                <span className="text-muted-foreground">
                  ({s.clv_entries} com fechamento). A odd anotada foi melhor ou pior que a do fechamento? Positivo de
                  forma consistente é o melhor sinal de vantagem, mais que o lucro.
                </span>
              </dd>
              {s.clv_still_share !== null && (
                <>
                  <dt className="text-muted-foreground">Odds que se mexeram</dt>
                  <dd>
                    {rate(1 - s.clv_still_share)} das anotações com fechamento
                    {s.clv_moved !== null && (
                      <>
                        {" "}
                        · CLV só dessas: <b>{pct(s.clv_moved, 2)}</b> ({s.clv_moved_entries})
                      </>
                    )}
                    <span className="text-muted-foreground block text-xs">
                      Entre a decisão e a foto de 1 h antes a odd quase nunca muda; sem movimento o CLV fica em zero e
                      não diz nada. Por isso o CLV que importa é o das odds que se mexeram.
                    </span>
                  </dd>
                </>
              )}
              {s.clv5_entries > 0 && (
                <>
                  <dt className="text-muted-foreground">CLV a ~5 min do apito</dt>
                  <dd>
                    {pct(s.clv5, 2)}{" "}
                    <span className="text-muted-foreground">({s.clv5_entries} anotações, desde 12/12)</span>
                  </dd>
                </>
              )}
              {s.without_best_day !== null && s.best_day && (
                <>
                  <dt className="text-muted-foreground">Sem o melhor dia</dt>
                  <dd>
                    {units(s.without_best_day)} unidades
                    <span className="text-muted-foreground">
                      {" "}
                      (o melhor dia, {s.best_day.day.split("-").reverse().join("/")}, deu {units(s.best_day.units)}).
                      Lucro que vem quase todo de um dia só é variância, não método.
                    </span>
                  </dd>
                </>
              )}
              <dt className="text-muted-foreground">Retorno por unidade</dt>
              <dd>
                {pct(s.roi)}
                {s.roi_ci && (
                  <span className="text-muted-foreground">
                    {" "}
                    (faixa {pct(s.roi_ci[0])} a {pct(s.roi_ci[1])})
                  </span>
                )}
              </dd>
              <dt className="text-muted-foreground">Odd média</dt>
              <dd>{s.avg_odd ?? "–"}</dd>
              <dt className="text-muted-foreground">Maior queda</dt>
              <dd>{(s.max_drawdown * 100).toFixed(1).replace(".", ",")}% da banca da estratégia</dd>
            </dl>
            {s.by_reference.length > 0 && (
              <div className="flex flex-col gap-1">
                <h3 className="text-xs font-semibold">Contra a Pinnacle × outras casas</h3>
                <p className="text-muted-foreground text-xs">
                  A Pinnacle é a casa mais precisa: ganhar só das outras não prova nada.
                </p>
                <BreakdownTable rows={s.by_reference} title="Referência da odd" />
              </div>
            )}
          </div>
        )}
      </section>
      <Link href={s.href} className="text-primary w-fit text-sm hover:underline">
        Ver todas as anotações desta estratégia ›
      </Link>
    </div>
  );
}

export default function StrategyPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <Content />
    </Suspense>
  );
}
