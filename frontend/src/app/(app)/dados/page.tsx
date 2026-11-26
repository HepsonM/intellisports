"use client";

import { useQuery } from "@tanstack/react-query";
import { Suspense, useState } from "react";

import { Database } from "lucide-react";

import { PageHeader } from "@/components/patterns/page-header";
import { ChartGuide } from "@/components/chart-guide";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatPct } from "@/lib/api";
import { api } from "@/lib/api";
import { BOOKMAKER_NAMES, LEAGUE_NAMES, LEAGUE_ORDER, MARKET_NAMES } from "@/lib/football";
import type { MarginRow, SeasonCoverage, SourceCheck } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { useUrlTab } from "@/lib/use-url-tab";

const BOOKMAKERS = ["pinnacle", "betfair_exchange", "bet365", "market_avg"];
const MARKETS = ["1x2", "ou", "ah"];

function pct(part: number, total: number) {
  return total ? formatPct(part / total, 0) : "–";
}

function Cell({ part, total }: { part: number; total: number }) {
  const ratio = total ? part / total : 0;
  return (
    <td
      className={cn(
        "px-2 py-1.5 text-right",
        ratio === 0 ? "text-muted-foreground" : ratio < 0.9 ? "text-down" : "text-foreground",
      )}
    >
      {pct(part, total)}
    </td>
  );
}

function CoverageTable({ rows }: { rows: SeasonCoverage[] }) {
  const [league, setLeague] = useState(LEAGUE_ORDER[0]);
  const visible = rows.filter((r) => r.league === league);
  return (
    <div className="flex flex-col gap-3">
      <div role="tablist" aria-label="Liga" className="flex flex-wrap gap-1">
        {LEAGUE_ORDER.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={id === league}
            onClick={() => setLeague(id)}
            className={cn(
              "min-h-11 rounded-lg px-3 text-sm font-medium",
              id === league ? "bg-accent-soft text-primary" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {LEAGUE_NAMES[id]}
          </button>
        ))}
      </div>
      {visible.length === 0 ? (
        <EmptyState title="Nenhum jogo importado para esta liga" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <caption className="sr-only">Cobertura por temporada: {LEAGUE_NAMES[league]}</caption>
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b">
                <th scope="col" className="px-2 py-2 text-left">
                  Temporada
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  Jogos
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  Com horário
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  Estatísticas
                </th>
                <th scope="col" className="px-2 py-2 text-right">
                  <Term id="xg">xG</Term>
                </th>
                {BOOKMAKERS.map((b) => (
                  <th key={b} scope="col" className="px-2 py-2 text-right">
                    Fech. {BOOKMAKER_NAMES[b]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.season} className="border-b last:border-0">
                  <th scope="row" className="px-2 py-1.5 text-left font-medium">
                    {r.season}
                  </th>
                  <td className="px-2 py-1.5 text-right">{r.matches}</td>
                  <Cell part={r.with_time} total={r.matches} />
                  <Cell part={r.with_stats} total={r.matches} />
                  <Cell part={r.with_xg} total={r.matches} />
                  {BOOKMAKERS.map((b) => (
                    <Cell key={b} part={r.closing_1x2[b] ?? 0} total={r.matches} />
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function MarginTable({ rows, phase }: { rows: MarginRow[]; phase: MarginRow["phase"] }) {
  const lookup = new Map(
    rows.filter((r) => r.phase === phase).map((r) => [`${r.league}|${r.market}|${r.bookmaker}`, r]),
  );
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-sm">
        <caption className="sr-only">
          Margem média {phase === "closing" ? "no fechamento" : "no pré-fechamento"}
        </caption>
        <thead className="text-muted-foreground text-xs">
          <tr className="border-b">
            <th scope="col" className="px-2 py-2 text-left">
              Liga
            </th>
            <th scope="col" className="px-2 py-2 text-left">
              Mercado
            </th>
            {BOOKMAKERS.map((b) => (
              <th key={b} scope="col" className="px-2 py-2 text-right">
                {BOOKMAKER_NAMES[b]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {LEAGUE_ORDER.flatMap((league) =>
            MARKETS.map((market) => {
              const cells = BOOKMAKERS.map((b) => lookup.get(`${league}|${market}|${b}`));
              if (cells.every((c) => !c)) return null;
              return (
                <tr key={`${league}-${market}`} className="border-b last:border-0">
                  <th scope="row" className="px-2 py-1.5 text-left font-medium">
                    {LEAGUE_NAMES[league]}
                  </th>
                  <td className="px-2 py-1.5">{MARKET_NAMES[market]}</td>
                  {cells.map((c, i) => (
                    <td key={BOOKMAKERS[i]} className="px-2 py-1.5 text-right">
                      {c ? (
                        <span title={`${c.markets} mercados`}>{formatPct(c.mean_margin, 2)}</span>
                      ) : (
                        <span className="text-muted-foreground">–</span>
                      )}
                    </td>
                  ))}
                </tr>
              );
            }),
          )}
        </tbody>
      </table>
    </div>
  );
}

function pp(value: number) {
  const sign = value > 0 ? "+" : "";
  return `${sign}${(value * 100).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} p.p.`;
}

function SourceCheckCard() {
  const query = useQuery({
    queryKey: ["data-source-check"],
    queryFn: () => api<SourceCheck[]>("/api/data/source-check"),
    // Importações longas gravam aos poucos: a tabela acompanha sem recarregar a página (só com a aba visível).
    refetchInterval: 60_000,
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Conferência das fontes: Pinnacle desde 13/01/2026</CardTitle>
        <CardDescription>
          O football-data.co.uk perdeu a Pinnacle em janeiro de 2026. O fechamento dela a partir daí vem da OddsPapi.
          Antes de confiar, comparamos com o fechamento da Betfair e da média do mercado nos mesmos jogos.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {query.isPending && <LoadingState />}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {query.data && query.data.length === 0 && (
          <EmptyState title="O histórico da OddsPapi ainda não foi importado" />
        )}
        {query.data && query.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <caption className="sr-only">Pinnacle (OddsPapi) contra Betfair e média do mercado</caption>
              <thead className="text-muted-foreground text-xs">
                <tr className="border-b">
                  <th scope="col" className="px-2 py-2 text-left">
                    Liga
                  </th>
                  <th scope="col" className="px-2 py-2 text-left">
                    Comparada com
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    Jogos
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    Diferença média
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    Viés no mandante
                  </th>
                  <th scope="col" className="px-2 py-2 text-right">
                    <Term id="margem">Margem</Term> da Pinnacle
                  </th>
                </tr>
              </thead>
              <tbody>
                {LEAGUE_ORDER.flatMap((league) =>
                  query.data
                    .filter((r) => r.league === league)
                    .map((r) => (
                      <tr key={`${league}-${r.reference}`} className="border-b last:border-0">
                        <th scope="row" className="px-2 py-1.5 text-left font-medium">
                          {LEAGUE_NAMES[league]}
                        </th>
                        <td className="px-2 py-1.5">{BOOKMAKER_NAMES[r.reference]}</td>
                        <td className="px-2 py-1.5 text-right">{r.matches}</td>
                        <td className="px-2 py-1.5 text-right">{pp(r.mean_abs_diff)}</td>
                        <td className="px-2 py-1.5 text-right">{pp(r.mean_home_diff)}</td>
                        <td className="px-2 py-1.5 text-right">{formatPct(r.pinnacle_margin, 2)}</td>
                      </tr>
                    )),
                )}
              </tbody>
            </table>
          </div>
        )}
        <ChartGuide title="Como ler esta tabela">
          <p>
            As odds de cada casa viram <Term id="probabilidade-implicita">probabilidades</Term> sem a margem. A
            &quot;diferença média&quot; é quanto, em pontos percentuais, a Pinnacle e a referência discordam em cada
            resultado (casa, empate, fora). Perto de 1 p.p. é o esperado entre duas casas afiadas.
          </p>
          <p>
            O &quot;viés no mandante&quot; mostra se a diferença tem direção: se fosse grande e sempre do mesmo lado,
            seria sinal de dado errado (por exemplo, preço ao vivo misturado com o de fechamento), não de opinião
            diferente das casas.
          </p>
          <p>
            Só entram jogos em que a Pinnacle mudou de preço na última hora antes do horário marcado. Quando a coleta da
            fonte parou antes, o jogo fica sem fechamento da Pinnacle, em vez de ganhar um preço velho.
          </p>
        </ChartGuide>
      </CardContent>
    </Card>
  );
}

const TABS = ["margens", "conferencia", "cobertura"] as const;

export default function DataPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <DataContent />
    </Suspense>
  );
}

function DataContent() {
  const [tab, setTab] = useUrlTab("/dados", TABS, "margens");
  const coverage = useQuery({
    queryKey: ["data-coverage"],
    queryFn: () => api<SeasonCoverage[]>("/api/data/coverage"),
    refetchInterval: 60_000,
  });
  const margins = useQuery({ queryKey: ["data-margins"], queryFn: () => api<MarginRow[]>("/api/data/margins") });

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Database}
        title="Dados"
        summary="Cobertura, margens e conferência das fontes de dados."
        about={
          <>
            O histórico importado do football-data.co.uk: resultados, estatísticas e odds com a{" "}
            <Term id="odd-fechamento">odd de fechamento</Term>. É a base do backtest e do baseline do mercado.
          </>
        }
      />

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTab value="margens">Margens</TabsTab>
          <TabsTab value="conferencia">Conferência das fontes</TabsTab>
          <TabsTab value="cobertura">Cobertura</TabsTab>
        </TabsList>
        <TabsPanel value="margens">
          <Card>
            <CardHeader>
              <CardTitle>
                <Term id="margem">Margem</Term> medida das casas
              </CardTitle>
              <CardDescription>
                Média da soma das probabilidades implícitas menos 100%, em todos os jogos com o mercado completo. Só
                odds do football-data.co.uk.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              {margins.isPending && <LoadingState />}
              {margins.isError && <ErrorState message={margins.error.message} onRetry={() => margins.refetch()} />}
              {margins.data && margins.data.length === 0 && <EmptyState title="Nenhuma odd importada ainda" />}
              {margins.data && margins.data.length > 0 && (
                <>
                  <h3 className="font-medium">No fechamento</h3>
                  <MarginTable rows={margins.data} phase="closing" />
                  <h3 className="font-medium">No pré-fechamento (sexta ou terça à tarde)</h3>
                  <MarginTable rows={margins.data} phase="pre_closing" />
                </>
              )}
              <ChartGuide title="Como ler esta tabela">
                <p>
                  Cada número é o &quot;imposto&quot; médio cobrado naquele mercado. Com margem de 5%, quem aposta sem
                  vantagem perde, em média, cerca de 5% do que aposta.
                </p>
                <p>
                  A <Term id="casa-afiada">Pinnacle</Term> costuma ter a menor margem. A{" "}
                  <Term id="exchange">Betfair Exchange</Term> aparece perto de zero porque o preço é entre apostadores;
                  a comissão sobre o lucro (2–5%) não está no número. A média do mercado mostra o que uma casa típica
                  cobra.
                </p>
              </ChartGuide>
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="conferencia">
          <SourceCheckCard />
        </TabsPanel>
        <TabsPanel value="cobertura">
          <Card>
            <CardHeader>
              <CardTitle>Cobertura por temporada</CardTitle>
              <CardDescription>
                Percentual dos jogos disputados com cada informação. Em vermelho, menos de 90%. O fechamento da Pinnacle
                vem do football-data.co.uk até janeiro de 2026 e da OddsPapi a partir de 13/01/2026.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {coverage.isPending && <LoadingState />}
              {coverage.isError && <ErrorState message={coverage.error.message} onRetry={() => coverage.refetch()} />}
              {coverage.data && <CoverageTable rows={coverage.data} />}
            </CardContent>
          </Card>
        </TabsPanel>
      </Tabs>
    </div>
  );
}
