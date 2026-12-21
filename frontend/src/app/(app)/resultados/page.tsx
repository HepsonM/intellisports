"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, ListChecks } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import {
  consistencyClass,
  points,
  type Ranking,
  rankingPath,
  RULER_LABEL,
  signedPct,
  type Strategy,
  units,
  whole,
} from "@/lib/results";
import { cn } from "@/lib/utils";

const ABOUT = (
  <>
    Cada cartão é uma forma de anotar do sistema: o Diário (onde o modelo, já calibrado, vê 5+ pontos acima da casa), as
    Múltiplas, por família de mercado, e as regras ao vivo (cada regra ativa; as desligadas juntas). Cada anotação vale
    1 unidade.
    <br />
    <br />
    <b>Medidor de consistência:</b> o lucro oscila demais para mostrar vantagem em poucas centenas de anotações. Por
    isso cada cartão abre com duas réguas que oscilam menos. A primeira é o acerto contra a casa: quantos pontos a mais
    (ou a menos) do que as chances da casa, sem a margem, previam. A segunda é o CLV, só antes do jogo: a odd anotada
    foi melhor que a do fechamento? Só ganha cor o que fica acima ou abaixo além da margem de erro. Com quase 20
    estratégias, uma ou outra passa por acaso: confirmar exige estudo registrado e jogos novos.
    <br />
    <br />
    <b>Como ler:</b> o acerto vem sempre ao lado do que a casa esperava (as chances dela, sem a margem). O resultado em
    unidades vem com a faixa provável: se ela vai do negativo ao positivo, ainda não dá para saber. Com menos de 300
    anotações, quase tudo é sorte. A ordem é fixa por família, nunca pelo saldo: quem lidera com pouca amostra quase
    sempre está com sorte.
    <br />
    <br />
    Os estudos pré-registrados não aparecem aqui: o total de cada um só abre na regra de parada, em Estudos.
  </>
);

function SampleBar({ s }: { s: Strategy }) {
  const pct = Math.min(100, (s.entries / s.target) * 100);
  return (
    <div className="flex flex-col gap-1">
      <div className="bg-muted h-1.5 overflow-hidden rounded-full" aria-hidden="true">
        <div className="bg-primary/70 h-full" style={{ width: `${pct}%` }} />
      </div>
      <span className="text-muted-foreground text-[11px]">
        Amostra: {s.entries} de {s.target} para tirar conclusão
      </span>
    </div>
  );
}

function StrategyCard({ s }: { s: Strategy }) {
  return (
    <Link
      href={`/resultados/estrategia?k=${encodeURIComponent(s.key)}`}
      className="bg-card hover:border-primary/60 flex flex-col gap-2 rounded-xl border p-4 transition-colors"
    >
      <div className="flex items-start justify-between gap-2">
        <h2 className="text-sm font-semibold">{s.label}</h2>
        <span className="text-primary text-xs">Ver ›</span>
      </div>
      <p className={cn("text-sm font-medium", consistencyClass(s.consistency))}>
        <span className="text-muted-foreground font-normal">Consistência: </span>
        {s.consistency_label}
      </p>
      {s.entries > 0 ? (
        <>
          {s.beat && (
            <p className="text-sm">
              Contra a casa:{" "}
              <b className={cn("tabular-nums", consistencyClass(s.beat.verdict))}>{points(s.beat.excess)}</b>
              <span className="text-muted-foreground">
                {" "}
                ({RULER_LABEL[s.beat.verdict]}
                {s.clv_meter && s.clv_meter.verdict !== "small" && (
                  <>
                    {" "}
                    · CLV {signedPct(s.clv_meter.mean)}: {RULER_LABEL[s.clv_meter.verdict]}
                  </>
                )}
                )
              </span>
            </p>
          )}
          <p className="text-sm">
            Acertou <b>{s.wins}</b> de {s.entries}
            {s.expected_wins !== null && (
              <span className="text-muted-foreground"> · a casa esperava {whole(s.expected_wins)}</span>
            )}
          </p>
          <p className="text-sm">
            Resultado: <b className="tabular-nums">{units(s.profit_units)} unidades</b>
            {s.profit_ci_units && (
              <span className="text-muted-foreground">
                {" "}
                (faixa provável: {units(s.profit_ci_units[0], 0)} a {units(s.profit_ci_units[1], 0)})
              </span>
            )}
          </p>
        </>
      ) : (
        <p className="text-muted-foreground text-sm">Nenhuma anotação encerrada neste período.</p>
      )}
      <SampleBar s={s} />
    </Link>
  );
}

export default function ResultsPage() {
  const [view, setView] = useState<string>("atual");
  const [showPaused, setShowPaused] = useState(false);
  const query = useQuery({
    queryKey: ["strategies", view],
    queryFn: () => api<Ranking>(rankingPath(view)),
    refetchInterval: 120_000,
  });
  const data = query.data;
  const active = data?.strategies.filter((s) => !s.paused) ?? [];
  const paused = data?.strategies.filter((s) => s.paused) ?? [];
  const settled = active.reduce((sum, s) => sum + s.entries, 0);
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={ListChecks}
        title="Resumo dos resultados"
        summary="Como as anotações do sistema estão indo, e se alguma coisa está batendo a casa de verdade."
        about={ABOUT}
      />
      <p className="border-primary/40 bg-primary/5 rounded-xl border px-3 py-2 text-sm">
        <b>Nenhum modelo provou vantagem sobre a casa até agora.</b>{" "}
        <span className="text-muted-foreground">
          Nada aqui é recomendação. Escolher depois só o que deu certo é uma hipótese nova: precisa de estudo registrado
          e de jogos novos.
        </span>
      </p>
      {query.isPending && (
        <div className="grid gap-3 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-40 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-muted-foreground text-sm">{settled} anotações encerradas neste período</span>
            <label className="text-muted-foreground flex items-center gap-1.5 text-xs">
              Período
              <select
                value={view}
                onChange={(e) => setView(e.target.value)}
                className="bg-background text-foreground h-8 rounded-lg border px-2 text-xs"
              >
                <option value="atual">Temporada atual</option>
                {data.seasons.slice(0, -1).map((x) => (
                  <option key={x.id} value={String(x.id)}>
                    Temporada de {new Date(x.started_at).toLocaleDateString("pt-BR")}
                  </option>
                ))}
                <option value="tudo">Tudo</option>
              </select>
            </label>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {active.map((s) => (
              <StrategyCard key={s.key} s={s} />
            ))}
          </div>
          {paused.length > 0 && (
            <section className="flex flex-col gap-2">
              <button
                type="button"
                onClick={() => setShowPaused((v) => !v)}
                aria-expanded={showPaused}
                className="text-muted-foreground hover:text-foreground flex items-center gap-1 text-left text-sm"
              >
                {showPaused ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                Paradas ({paused.length}): modelo de gols reprovado no histórico e regras ao vivo desligadas
              </button>
              {showPaused && (
                <div className="grid gap-3 opacity-75 md:grid-cols-2">
                  {paused.map((s) => (
                    <StrategyCard key={s.key} s={s} />
                  ))}
                </div>
              )}
            </section>
          )}
          <p className="text-muted-foreground text-xs">
            Quer ver cada anotação? Vá em{" "}
            <Link href="/entradas?aba=todas&periodo=tudo" className="text-primary hover:underline">
              Anotações
            </Link>
            . A calibração do modelo (quanto da diferença com a casa se confirma) está em{" "}
            <Link href="/diario-pre" className="text-primary hover:underline">
              Estudos › Calibração
            </Link>
            .
          </p>
        </>
      )}
    </div>
  );
}
