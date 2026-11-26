"use client";

import { useQuery } from "@tanstack/react-query";
import { Flag } from "lucide-react";

import { ChartGuide } from "@/components/chart-guide";
import { MetricCard } from "@/components/patterns/metric-card";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatOdd, formatPct } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import { cn } from "@/lib/utils";

type Row = {
  match_id: number;
  league: string;
  kickoff_utc: string;
  home: string;
  away: string;
  odd_over: number;
  odd_under: number;
  books: number;
  fair_over: number;
  lam: number | null;
  model_over: number | null;
  happened: boolean | null;
  finished: boolean;
};
type Summary = {
  games: number;
  undetermined: number;
  rate?: number;
  fair_avg?: number;
  model_avg?: number | null;
  roi_over?: number;
  roi_under?: number;
};

const signed = (v: number | undefined) => (v === undefined ? "–" : `${v > 0 ? "+" : ""}${formatPct(v, 1)}`);

/** Escanteio nos 10 primeiros minutos: odd da casa, estimativa pela Pinnacle e o que aconteceu (descrição). */
export function EarlyCornersCard() {
  const query = useQuery({
    queryKey: ["early-corners"],
    queryFn: () => api<{ summary: Summary; rows: Row[] }>("/api/live/early-corners"),
    refetchInterval: 120_000,
  });
  const s = query.data?.summary;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Flag className="text-primary size-4" aria-hidden="true" /> Escanteio nos 10 primeiros minutos
        </CardTitle>
        <CardDescription>
          Mercado pré-jogo &quot;mais de 0,5 escanteio até os 10 minutos&quot; (hoje quase só a Bet365 cota). A odd é
          gravada cerca de 1 hora antes do apito; o resultado sai das nossas fotos minuto a minuto.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {query.isPending && <LoadingState rows={4} />}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {s && (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <MetricCard
              label="Jogos com resultado"
              value={s.games}
              hint={s.undetermined ? `${s.undetermined} indefinido(s), fora da conta` : "Encerrados, com a odd gravada"}
            />
            <MetricCard
              label="Saiu escanteio até os 10'"
              value={s.rate === undefined ? "–" : formatPct(s.rate, 0)}
              hint={
                s.fair_avg === undefined
                  ? "Aparece com os primeiros jogos"
                  : `Casa sem margem previa ${formatPct(s.fair_avg, 0)}`
              }
            />
            <MetricCard
              label="Estimativa pela Pinnacle"
              value={s.model_avg == null ? "–" : formatPct(s.model_avg, 0)}
              hint="Linha de escanteios do jogo, ritmo uniforme"
            />
            <MetricCard
              label="Sempre no mais · sempre no menos"
              value={`${signed(s.roi_over)} · ${signed(s.roi_under)}`}
              hint="Lucro médio por aposta, só descrição"
              size="sm"
            />
          </div>
        )}
        {query.data && query.data.rows.length === 0 && (
          <EmptyState title="Ainda sem jogos com essa odd">
            A coleta começou em 26/11/2026: cada jogo com odds pré-jogo gravadas entra aqui.
          </EmptyState>
        )}
        {query.data && query.data.rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <caption className="sr-only">Escanteio nos 10 primeiros minutos, jogo a jogo</caption>
              <thead className="text-muted-foreground text-xs">
                <tr className="border-b">
                  <th scope="col" className="py-2 text-left">
                    Jogo
                  </th>
                  <th scope="col" className="px-1.5 py-2 text-right">
                    Mais · menos
                  </th>
                  <th scope="col" className="px-1.5 py-2 text-right">
                    Casa sem margem
                  </th>
                  <th scope="col" className="px-1.5 py-2 text-right">
                    Pinnacle (λ)
                  </th>
                  <th scope="col" className="px-1.5 py-2 text-right">
                    Saiu?
                  </th>
                </tr>
              </thead>
              <tbody>
                {query.data.rows.slice(0, 40).map((r) => (
                  <tr key={r.match_id} className="border-b last:border-0">
                    <th scope="row" className="py-1.5 text-left font-medium">
                      <span className="block max-w-56 truncate">
                        {r.home} × {r.away}
                      </span>
                      <span className="text-muted-foreground block text-xs font-normal">
                        {LEAGUE_NAMES[r.league] ?? r.league} ·{" "}
                        {new Date(r.kickoff_utc).toLocaleString("pt-BR", {
                          day: "2-digit",
                          month: "2-digit",
                          hour: "2-digit",
                          minute: "2-digit",
                          timeZone: "America/Sao_Paulo",
                        })}
                      </span>
                    </th>
                    <td className="px-1.5 py-1.5 text-right tabular-nums">
                      {formatOdd(r.odd_over)} · {formatOdd(r.odd_under)}
                    </td>
                    <td className="px-1.5 py-1.5 text-right tabular-nums">{formatPct(r.fair_over, 0)}</td>
                    <td className="text-muted-foreground px-1.5 py-1.5 text-right tabular-nums">
                      {r.model_over === null
                        ? "–"
                        : `${formatPct(r.model_over, 0)} (${r.lam?.toLocaleString("pt-BR")})`}
                    </td>
                    <td
                      className={cn(
                        "px-1.5 py-1.5 text-right font-medium",
                        r.happened === true && "text-up",
                        r.happened === false && "text-down",
                      )}
                    >
                      {!r.finished ? "a jogar" : r.happened === null ? "indefinido" : r.happened ? "sim" : "não"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ChartGuide title="Como ler">
          <p>
            &quot;Casa sem margem&quot; é a chance que a odd embute depois de tirar a <Term id="margem">margem</Term>{" "}
            (cerca de 7% nesse mercado). &quot;Pinnacle&quot; é uma estimativa independente: λ é o total de escanteios
            esperado no jogo pela linha da Pinnacle, e a chance de pelo menos um nos 10 primeiros minutos é 1 − e
            <sup>−λ·10/90</sup>. O começo de jogo costuma ter ritmo menor que a média, e os dados vão dizer quanto.
          </p>
          <p>
            &quot;Indefinido&quot; é quando o escanteio caiu na virada do minuto 10, entre duas fotos, ou faltam fotos
            do começo: fica fora da conta em vez de ser chutado. Com poucas dezenas de jogos, as diferenças são quase só{" "}
            <Term id="variancia">variância</Term>. Apostar nisso é uma estratégia nova: precisa de{" "}
            <Term id="pre-registro">pré-registro</Term> e soma no N.
          </p>
        </ChartGuide>
      </CardContent>
    </Card>
  );
}
