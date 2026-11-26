"use client";
/* eslint-disable @next/next/no-img-element -- escudos e logos externos pequenos (servidor de imagens da API-Football) */

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Radio, Trophy } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ClubLink, FormStrip, GameList } from "@/components/explore/parts";
import { Callout } from "@/components/patterns/callout";
import { MetricCard } from "@/components/patterns/metric-card";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { api, formatPct } from "@/lib/api";
import { type CompetitionDetail, type CompetitionSummary, leagueLogo, type Standing } from "@/lib/explore";
import { cn } from "@/lib/utils";

function LeagueLogo({ apiId, size = 40 }: { apiId: number; size?: number }) {
  return (
    <img
      src={leagueLogo(apiId)}
      alt=""
      width={size}
      height={size}
      className="shrink-0 rounded bg-white/90 object-contain p-0.5"
    />
  );
}

function nextText(iso: string | null) {
  if (!iso) return "sem jogos marcados";
  return `próximo: ${new Date(iso).toLocaleString("pt-BR", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  })}`;
}

function CompetitionList() {
  const query = useQuery({
    queryKey: ["explore", "competitions"],
    queryFn: () => api<CompetitionSummary[]>("/api/explore/competitions"),
    refetchInterval: 60_000,
  });
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Trophy}
        title="Competições"
        summary="As 11 competições coletadas: classificação, jogos e números da temporada."
        about={
          <>
            Jogos, resultados e médias vêm do nosso banco (grátis). A classificação vem da API-Football e fica guardada
            por 3 horas: abrir de novo não gasta cota. É descrição, não sinal.
          </>
        }
      />
      {query.isPending && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {query.data.map((c) => (
            <Link
              key={c.code}
              href={`/competicoes?c=${c.code}`}
              className="bg-card hover:border-primary/60 hover:bg-surface-2 flex items-center gap-3 rounded-xl border p-4 transition-colors"
            >
              <LeagueLogo apiId={c.api_id} />
              <span className="min-w-0 flex-1">
                <span className="font-heading block truncate font-semibold">{c.name}</span>
                <span className="text-muted-foreground block text-xs">
                  {c.country === "World" ? "Internacional" : c.country} · {c.season} · {c.games_played} jogos
                </span>
                <span className="text-muted-foreground block truncate text-xs">{nextText(c.next_kickoff)}</span>
              </span>
              {c.live_now > 0 && (
                <span className="text-primary flex shrink-0 items-center gap-1 text-xs font-semibold">
                  <Radio className="size-3.5" aria-hidden="true" /> {c.live_now}
                </span>
              )}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/** Zonas da classificação pela descrição da fonte (Champions, rebaixamento...). */
function zone(description: string) {
  const d = description.toLowerCase();
  if (d.includes("relegation")) return "bg-down";
  if (d.includes("champions league") || d.includes("promotion") || d.includes("libertadores")) return "bg-up";
  if (d.includes("europa") || d.includes("conference") || d.includes("sudamericana") || d.includes("play"))
    return "bg-warning";
  return "bg-transparent";
}

const ZONE_NAMES: [string, string][] = [
  ["bg-up", "classificação / acesso"],
  ["bg-warning", "outras vagas / repescagem"],
  ["bg-down", "rebaixamento"],
];

function StandingsTable({ rows }: { rows: Standing[] }) {
  const groups = [...new Set(rows.map((r) => r.group))];
  return (
    <div className="flex flex-col gap-4">
      {groups.map((group) => (
        <div key={group} className="overflow-x-auto">
          {groups.length > 1 && <p className="mb-1 text-sm font-medium">{group}</p>}
          <table className="w-full min-w-[560px] text-sm">
            <caption className="sr-only">Classificação {group}</caption>
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b">
                <th scope="col" className="w-8 py-2 text-left">
                  #
                </th>
                <th scope="col" className="py-2 text-left">
                  Clube
                </th>
                {["J", "V", "E", "D", "Gols", "SG", "Pts"].map((h) => (
                  <th key={h} scope="col" className="px-1.5 py-2 text-right">
                    {h}
                  </th>
                ))}
                <th scope="col" className="hidden px-2 py-2 text-left sm:table-cell">
                  Últimos 5
                </th>
              </tr>
            </thead>
            <tbody>
              {rows
                .filter((r) => r.group === group)
                .map((r) => (
                  <tr key={`${r.group}-${r.api_team_id}`} className="border-b last:border-0">
                    <td className="py-1.5">
                      <span className="flex items-center gap-1.5 tabular-nums">
                        <span className={cn("h-5 w-1 rounded-full", zone(r.description))} title={r.description} />
                        {r.rank}
                      </span>
                    </td>
                    <td className="max-w-48 py-1.5">
                      <ClubLink id={r.team_id} apiId={r.api_team_id} name={r.team} />
                    </td>
                    {[
                      r.played,
                      r.win,
                      r.draw,
                      r.lose,
                      `${r.goals_for}:${r.goals_against}`,
                      r.goals_for - r.goals_against,
                    ].map((v, i) => (
                      <td key={i} className="text-muted-foreground px-1.5 py-1.5 text-right tabular-nums">
                        {typeof v === "number" && i === 5 && v > 0 ? `+${v}` : v}
                      </td>
                    ))}
                    <td className="px-1.5 py-1.5 text-right font-semibold tabular-nums">{r.points}</td>
                    <td className="hidden px-2 py-1.5 sm:table-cell">
                      <FormStrip results={r.form.split("")} />
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      ))}
      <p className="text-muted-foreground flex flex-wrap gap-3 text-xs">
        {ZONE_NAMES.map(([tone, label]) => (
          <span key={tone} className="flex items-center gap-1.5">
            <span className={cn("h-3 w-1 rounded-full", tone)} aria-hidden="true" /> {label}
          </span>
        ))}
      </p>
    </div>
  );
}

function CompetitionView({ code }: { code: string }) {
  const query = useQuery({
    queryKey: ["explore", "competition", code],
    queryFn: () => api<CompetitionDetail>(`/api/explore/competitions/${code}`),
    refetchInterval: 60_000,
  });
  if (query.isPending) return <LoadingState rows={6} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const { summary: c, numbers: n } = query.data;
  const pct = (v: number | undefined) => (v === undefined ? "–" : formatPct(v, 0));
  return (
    <div className="flex flex-col gap-4">
      <Link
        href="/competicoes"
        className="text-muted-foreground hover:text-foreground inline-flex w-fit items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden="true" /> Competições
      </Link>
      <header className="flex items-center gap-3">
        <LeagueLogo apiId={c.api_id} size={48} />
        <div className="min-w-0">
          <h1 className="font-heading truncate text-2xl font-semibold tracking-tight">{c.name}</h1>
          <p className="text-muted-foreground text-sm">
            {c.country === "World" ? "Internacional" : c.country} · temporada {c.season}
            {c.live_now > 0 && ` · ${c.live_now} ao vivo agora`}
          </p>
        </div>
      </header>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricCard label="Jogos encerrados" value={n.games} hint="Na temporada, no nosso banco" />
        <MetricCard
          label="Gols por jogo"
          value={n.goals_per_game?.toLocaleString("pt-BR") ?? "–"}
          hint={`Mais de 2,5 em ${pct(n.over_2_5)} · ambos marcam ${pct(n.btts)}`}
        />
        <MetricCard
          label="Mandante · empate · visitante"
          value={`${pct(n.home_win)} · ${pct(n.draw)} · ${pct(n.away_win)}`}
          size="sm"
        />
        <MetricCard
          label="Escanteios · amarelos por jogo"
          value={`${n.corners_per_game?.toLocaleString("pt-BR") ?? "–"} · ${n.yellow_per_game?.toLocaleString("pt-BR") ?? "–"}`}
          hint="Só quando a fonte traz o dado"
          size="sm"
        />
      </div>
      <Tabs defaultValue={query.data.standings.length ? "classificacao" : "jogos"}>
        <TabsList>
          <TabsTab value="classificacao">Classificação</TabsTab>
          <TabsTab value="jogos">Próximos jogos</TabsTab>
          <TabsTab value="resultados">Resultados</TabsTab>
        </TabsList>
        <TabsPanel value="classificacao">
          <Card>
            <CardContent className="pt-4">
              {query.data.standings.length ? (
                <StandingsTable rows={query.data.standings} />
              ) : query.data.standings_error ? (
                <Callout tone="warning" title="Classificação indisponível">
                  {query.data.standings_error}
                </Callout>
              ) : (
                <EmptyState title="Sem classificação">
                  Copas em mata-mata não têm tabela; veja os jogos e os resultados.
                </EmptyState>
              )}
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="jogos">
          <Card>
            <CardHeader>
              <CardTitle>Próximos jogos</CardTitle>
              <CardDescription>Horários de Brasília. Toque num clube para ver a página dele.</CardDescription>
            </CardHeader>
            <CardContent>
              {query.data.upcoming.length ? (
                <GameList games={query.data.upcoming} />
              ) : (
                <EmptyState title="Nenhum jogo marcado no nosso calendário" />
              )}
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="resultados">
          <Card>
            <CardHeader>
              <CardTitle>Últimos resultados</CardTitle>
            </CardHeader>
            <CardContent>
              {query.data.results.length ? (
                <GameList games={query.data.results} />
              ) : (
                <EmptyState title="Nenhum resultado ainda" />
              )}
            </CardContent>
          </Card>
        </TabsPanel>
      </Tabs>
    </div>
  );
}

function CompetitionsContent() {
  const code = useSearchParams().get("c");
  return code ? <CompetitionView code={code} /> : <CompetitionList />;
}

export default function CompetitionsPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <CompetitionsContent />
    </Suspense>
  );
}
