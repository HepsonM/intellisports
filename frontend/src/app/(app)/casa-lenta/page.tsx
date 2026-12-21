"use client";

import { useQuery } from "@tanstack/react-query";
import { Timer } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api, formatDateTime, formatOdd } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import { edgeText, SLOW_BOOK_NAMES, type SlowBookBoard, type SlowBookGame } from "@/lib/slow-book";
import { cn } from "@/lib/utils";

const ABOUT = (
  <>
    A Pinnacle é a casa mais afiada do mundo: aceita apostadores profissionais e move o preço rápido. As casas comuns
    (Bet365, William Hill, BetVictor) costumam copiar o preço dela com atraso. Quando uma delas ainda paga mais do que o
    preço justo da Pinnacle (a odd dela sem a margem), o preço tende a cair até o apito.
    <br />
    <br />
    <b>A conta:</b> chance justa da Pinnacle × odd da casa comum − 1. Com +2% ou mais e odd entre 1,40 e 5,00, a linha
    fica &ldquo;acima da folga&rdquo; (a mesma regra do estudo). Por jogo e mercado aparece só a linha de maior
    diferença.
    <br />
    <br />
    <b>O que já se sabe:</b> no histórico (temporadas 2023/24 a 2025/26), essa regra no resultado do jogo teve CLV de
    +1,77% contra o fechamento da Pinnacle, muito difícil de ser sorte. O lucro ficou dentro do ruído (+5,6%, faixa de
    −7% a +19%) e o teste foi reprovado no Sharpe deflacionado. Pegar preço melhor que o fechamento é sinal de vantagem,
    mas não garante o resultado de nenhum jogo.
    <br />
    <br />
    <b>Os preços:</b> são da foto antecipada da API-Football, renovada a cada ~3 horas. O preço pode já ter mudado na
    casa. Esta tela só descreve preços: não é recomendação e nada vai para a banca.
  </>
);

type View = "above" | "all";
type Order = "time" | "edge";

function GameCard({ game, view }: { game: SlowBookGame; view: View }) {
  const options = view === "above" ? game.options.filter((o) => o.above) : game.options;
  return (
    <article className="bg-card flex flex-col gap-2 rounded-xl border p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <div className="min-w-0">
          <p className="text-muted-foreground text-xs">
            {LEAGUE_NAMES[game.league] ?? game.league} · {formatDateTime(game.kickoff)}
          </p>
          <Link href={`/jogo?id=${game.match_id}&aba=pre`} className="font-medium hover:underline">
            {game.home} × {game.away}
          </Link>
        </div>
        <div className="text-muted-foreground flex flex-wrap items-center gap-2 text-[11px]">
          {game.study_decided && (
            <span className="bg-primary/10 text-primary rounded-full px-2 py-0.5">Já anotado pelo estudo</span>
          )}
          <span>foto de {formatDateTime(game.photo_at)}</span>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] text-sm">
          <thead>
            <tr className="text-muted-foreground text-left text-[11px]">
              <th className="py-1 pr-2 font-normal">Mercado</th>
              <th className="py-1 pr-2 font-normal">Lado</th>
              <th className="py-1 pr-2 text-right font-normal">Pinnacle</th>
              <th className="py-1 pr-2 text-right font-normal">Justa</th>
              <th className="py-1 pr-2 text-right font-normal">Casa comum</th>
              <th className="py-1 text-right font-normal">Diferença</th>
            </tr>
          </thead>
          <tbody>
            {options.map((o) => (
              <tr key={o.market} className="border-t">
                <td className="py-1.5 pr-2">{o.market_name}</td>
                <td className="py-1.5 pr-2">
                  {o.selection}
                  {o.in_study && <span className="text-primary ml-1.5 text-[11px]">(no estudo)</span>}
                </td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{o.sharp_odd ? formatOdd(o.sharp_odd) : "–"}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{o.fair_odd ? formatOdd(o.fair_odd) : "–"}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">
                  <b>{formatOdd(o.odd)}</b>{" "}
                  <span className="text-muted-foreground text-[11px]">{SLOW_BOOK_NAMES[o.book] ?? o.book}</span>
                </td>
                <td
                  className={cn(
                    "py-1.5 text-right font-medium tabular-nums",
                    o.above ? "text-primary" : "text-muted-foreground",
                  )}
                >
                  {edgeText(o.edge)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}

export default function Page() {
  const [view, setView] = useState<View>("above");
  const [order, setOrder] = useState<Order>("time");
  const query = useQuery({
    queryKey: ["slow-book"],
    queryFn: () => api<SlowBookBoard>("/api/odds/slow-book"),
    refetchInterval: 5 * 60_000,
  });
  const games = useMemo(() => {
    const list = (query.data?.games ?? []).filter((g) => view === "all" || g.options.some((o) => o.above));
    const best = (g: SlowBookGame) => Math.max(...g.options.map((o) => o.edge));
    return order === "edge"
      ? [...list].sort((a, b) => best(b) - best(a))
      : [...list].sort((a, b) => a.kickoff.localeCompare(b.kickoff));
  }, [query.data, view, order]);
  const study = query.data?.study;
  const aboveCount = (query.data?.games ?? []).filter((g) => g.options.some((o) => o.above)).length;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Timer}
        title="Casa lenta"
        summary="Os jogos das próximas 48 horas em que uma casa comum paga mais do que o preço justo da Pinnacle."
        about={ABOUT}
      />
      <Callout tone="honest" title="Preço melhor não garante o resultado">
        A vantagem, se existir, aparece em centenas de entradas, não num jogo. O histórico mostrou preço melhor que o
        fechamento, mas o lucro ficou dentro do ruído.
        {study?.registered && (
          <>
            {" "}
            O estudo daqui para frente está em{" "}
            <Link href="/estudos" className="text-primary hover:underline">
              {study.collected} de {study.target} entradas com fechamento
            </Link>
            , com o resultado lacrado até o fim.
          </>
        )}
      </Callout>
      <div className="flex flex-wrap items-center gap-2">
        <Chips<View>
          label="Linhas"
          size="sm"
          value={view}
          onChange={setView}
          options={[
            { value: "above", label: "Acima da folga (+2%)", count: aboveCount },
            { value: "all", label: "Incluir as quase lá", count: query.data?.games.length },
          ]}
        />
        <Chips<Order>
          label="Ordem"
          size="sm"
          value={order}
          onChange={setOrder}
          options={[
            { value: "time", label: "Por horário" },
            { value: "edge", label: "Maior diferença" },
          ]}
        />
      </div>
      {query.isLoading && <LoadingState rows={4} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && games.length === 0 && (
        <EmptyState icon={Timer} title="Nenhum jogo com preço acima do justo da Pinnacle agora">
          As fotos de odds dos jogos das próximas 48 horas são renovadas a cada ~3 horas.
        </EmptyState>
      )}
      <div className="flex flex-col gap-3">
        {games.map((g) => (
          <GameCard key={g.match_id} game={g} view={view} />
        ))}
      </div>
    </div>
  );
}
