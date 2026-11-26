"use client";

import { useQuery } from "@tanstack/react-query";
import { BarChart3, ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { ChartGuide } from "@/components/chart-guide";
import { EarlyCornersCard } from "@/components/early-corners-card";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatOdd, formatPct } from "@/lib/api";
import { LEAGUE_NAMES, LEAGUE_ORDER } from "@/lib/football";
import type { FrequencyCell, FrequencyTable } from "@/lib/types";
import { cn } from "@/lib/utils";

const TZ = "America/Sao_Paulo";
const SHORT: Record<string, string> = {
  o05ht: "+0,5 1º T",
  o15: "+1,5",
  o25: "+2,5",
  btts: "Ambos",
  home: "Casa",
  draw: "Empate",
  away: "Fora",
};

function shift(iso: string, days: number) {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function dayLabel(iso: string) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("pt-BR", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

const signed = (v: number) => `${v > 0 ? "+" : ""}${Math.round(v * 100)}`;

function Cell({ cell, label }: { cell: FrequencyCell; label: string }) {
  if (cell.frequency === null)
    return (
      <td
        className="text-muted-foreground px-1 py-2 text-center text-xs"
        title={`${label}: só ${cell.n} jogo(s) com o dado`}
      >
        –
      </td>
    );
  const f = cell.frequency;
  const tone = f >= 0.65 ? "text-up" : f < 0.4 ? "text-down" : "text-foreground";
  // Só destaca a diferença para o mercado quando ela passa da margem de erro da amostra.
  const beyond = cell.difference !== null && cell.margin !== null && Math.abs(cell.difference) > cell.margin;
  return (
    <td
      className="px-1 py-2 text-center tabular-nums"
      title={
        `${label}: ${cell.hits} de ${cell.n} jogos (${formatPct(f, 0)} ± ${formatPct(cell.margin ?? 0, 0)}).` +
        (cell.market_probability !== null
          ? ` Mercado sem margem: ${formatPct(cell.market_probability, 0)} (odd ${formatOdd(cell.market_odd ?? 0)}; para empatar, precisa acertar ${formatPct(1 / (cell.market_odd ?? 1), 0)}).`
          : " Sem odd do mercado para este mercado.")
      }
    >
      <span className={cn("block font-semibold", tone)}>{formatPct(f, 0)}</span>
      <span className="text-muted-foreground block text-[11px]">{cell.fair_odd ? formatOdd(cell.fair_odd) : "–"}</span>
      {cell.market_probability !== null && cell.difference !== null && (
        <span
          className={cn(
            "block text-[11px]",
            beyond
              ? cell.difference > 0
                ? "text-up font-semibold"
                : "text-down font-semibold"
              : "text-muted-foreground",
          )}
        >
          merc. {formatPct(cell.market_probability, 0)} ({signed(cell.difference)})
        </span>
      )}
    </td>
  );
}

export default function FrequenciesPage() {
  // Sem data = hoje, decidido pelo servidor no horário de Brasília (a página é pré-renderizada sem relógio).
  const [date, setDate] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["frequencies", date],
    queryFn: () => api<FrequencyTable>(`/api/fixtures/frequencies${date ? `?date=${date}` : ""}`),
  });
  const shown = date ?? query.data?.date ?? null;

  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else if (query.data.matches.length === 0)
    body = (
      <EmptyState title="Nenhum jogo das 5 ligas neste dia">
        Escolha outro dia ou atualize o calendário no Painel.
      </EmptyState>
    );
  else {
    const data = query.data;
    const markets = Object.keys(data.markets);
    body = (
      <div className="overflow-x-auto">
        <table className="w-full min-w-[880px] text-sm">
          <caption className="sr-only">Frequência de cada mercado nos últimos jogos dos dois times</caption>
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b">
              <th scope="col" className="bg-card sticky left-0 z-10 px-2 py-2 text-left">
                Jogo
              </th>
              {markets.map((m) => (
                <th key={m} scope="col" className="px-1 py-2 text-center" title={data.markets[m]}>
                  {SHORT[m] ?? m}
                </th>
              ))}
            </tr>
          </thead>
          {LEAGUE_ORDER.map((league) => {
            const rows = data.matches.filter((r) => r.league === league);
            if (!rows.length) return null;
            const avg = data.leagues.find((l) => l.league === league);
            return (
              <tbody key={league}>
                <tr className="bg-muted/30">
                  <th colSpan={markets.length + 1} scope="rowgroup" className="px-2 py-1.5 text-left text-xs">
                    {/* No celular, a coluna do jogo fica fixa ao rolar a tabela para o lado. */}
                    <span className="text-primary font-semibold tracking-wide uppercase">{LEAGUE_NAMES[league]}</span>
                    {avg?.goals_per_game != null && (
                      <span className="text-muted-foreground ml-2 font-normal">
                        média da temporada {avg.season}: {avg.goals_per_game.toFixed(2).replace(".", ",")} gols por jogo
                        · mais de 2,5 em {formatPct(avg.over_2_5 ?? 0, 0)} ({avg.games} jogos)
                      </span>
                    )}
                  </th>
                </tr>
                {rows.map((r) => (
                  <tr key={r.match_id} className="border-b last:border-0">
                    <th
                      scope="row"
                      className="bg-card sticky left-0 z-10 max-w-44 px-2 py-2 text-left font-medium shadow-[1px_0_0_var(--border)] sm:max-w-none"
                    >
                      {r.home} × {r.away}
                      <span className="text-muted-foreground block text-xs font-normal">
                        {new Date(r.kickoff_utc).toLocaleTimeString("pt-BR", {
                          hour: "2-digit",
                          minute: "2-digit",
                          timeZone: TZ,
                        })}
                        {r.status === "finished" &&
                          r.home_goals !== null &&
                          ` · terminou ${r.home_goals}–${r.away_goals}`}
                        {r.status === "live" && " · ao vivo"}
                        {(r.home_games < data.games_per_side || r.away_games < data.games_per_side) &&
                          ` · amostra ${r.home_games}+${r.away_games}`}
                      </span>
                    </th>
                    {r.cells.map((c) => (
                      <Cell key={c.market} cell={c} label={data.markets[c.market]} />
                    ))}
                  </tr>
                ))}
              </tbody>
            );
          })}
        </table>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={BarChart3}
        title="Frequências por mercado"
        summary="Quantas vezes cada mercado saiu nos últimos jogos de cada time."
        about={
          <>
            Em quantos dos últimos jogos de cada time o mercado saiu: os 10 últimos em casa do mandante e os 10 últimos
            fora do visitante. Embaixo, a odd &quot;justa&quot; pela frequência e, quando há foto de odds, o mercado sem{" "}
            <Term id="margem">margem</Term>.
          </>
        }
      />
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>Jogos do dia</CardTitle>
              <CardDescription>Horários de Brasília. Passe o mouse numa célula para ver a conta.</CardDescription>
            </div>
            <div className="flex items-center gap-1" aria-label="Escolher o dia">
              <Button
                variant="outline"
                size="icon-lg"
                onClick={() => shown && setDate(shift(shown, -1))}
                aria-label="Dia anterior"
              >
                <ChevronLeft aria-hidden="true" />
              </Button>
              <span className="min-w-36 text-center text-sm font-medium capitalize">
                {shown ? dayLabel(shown) : "Hoje"}
              </span>
              <Button
                variant="outline"
                size="icon-lg"
                onClick={() => shown && setDate(shift(shown, 1))}
                aria-label="Próximo dia"
              >
                <ChevronRight aria-hidden="true" />
              </Button>
              {date !== null && (
                <Button variant="ghost" className="h-11" onClick={() => setDate(null)}>
                  Hoje
                </Button>
              )}
            </div>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {body}
          <ChartGuide title="Como ler esta tabela">
            <p>
              O número grande é a frequência: em quantos dos 20 jogos o mercado saiu (verde a partir de 65%, vermelho
              abaixo de 40%). O menor é a odd &quot;justa&quot; por essa frequência (1 dividido por ela).
            </p>
            <p>
              <strong>Frequência não é probabilidade.</strong> Com 20 jogos, ela erra uns 20 pontos para mais ou para
              menos. &quot;Mercado&quot; é o que as casas pagam, já sem a margem; o número entre parênteses é a
              diferença. Ele só fica colorido quando passa da margem de erro, e mesmo assim é um indício, não um sinal:
              o mercado conhece esses números e outros que a tabela não vê (escalação, desfalques, motivação).
            </p>
            <p>
              <strong>Acertar muito não é ganhar dinheiro.</strong> Um mercado que sai em 75% dos jogos a odd 1,25 só
              empata se acertar 80%: acerta três em cada quatro e ainda perde. Usar &quot;frequência acima do
              mercado&quot; para apostar é uma estratégia nova: ela precisa de{" "}
              <Term id="pre-registro">pré-registro</Term> e do Avaliador antes de valer.
            </p>
          </ChartGuide>
        </CardContent>
      </Card>
      <EarlyCornersCard />
    </div>
  );
}
