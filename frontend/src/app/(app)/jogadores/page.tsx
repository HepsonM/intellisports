"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Users } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ClubLink } from "@/components/explore/parts";
import { MetricCard } from "@/components/patterns/metric-card";
import { ExploreTab } from "@/components/players/explore-tab";
import { GamesTab } from "@/components/players/games-tab";
import { SearchTab } from "@/components/players/search-tab";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { type PlayerDetail, POSITION_NAMES, playerPhoto } from "@/lib/explore";
import { useUrlTab } from "@/lib/use-url-tab";
import { cn } from "@/lib/utils";
import { PlayerProps } from "@/components/players/props";

const fmt = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: digits });

function Photo({ id, size }: { id: number; size: string }) {
  return (
    <span
      className={cn("bg-muted shrink-0 rounded-full bg-cover bg-top", size)}
      style={{ backgroundImage: `url(${playerPhoto(id)})` }}
      aria-hidden="true"
    />
  );
}

const TABS = ["jogos", "explorar", "buscar"] as const;

function PlayersHome() {
  const [tab, setTab] = useUrlTab("/jogadores", TABS, "jogos");
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Users}
        title="Jogadores"
        summary="Os jogadores dos jogos de hoje e dos próximos dias, o histórico de cada competição e a busca."
        about={
          <>
            <b>Jogos</b>: os jogadores de cada jogo, por campeonato e por time, com o que o modelo espera e os últimos
            10 jogos de cada um. <b>Explorar</b>: o histórico de uma competição numa estatística, com quantas vezes cada
            jogador chegou a uma linha. <b>Buscar</b>: pelo nome, no nosso banco. Tudo vem do nosso banco, sem gastar
            requisição; só a busca na API-Football e a temporada no perfil gastam. Nenhuma odd aparece aqui: as da casa
            só na página do jogo, depois do apito.
          </>
        }
      />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTab value="jogos">Jogos</TabsTab>
          <TabsTab value="explorar">Explorar</TabsTab>
          <TabsTab value="buscar">Buscar</TabsTab>
        </TabsList>
        <TabsPanel value="jogos">
          <GamesTab />
        </TabsPanel>
        <TabsPanel value="explorar">
          <ExploreTab />
        </TabsPanel>
        <TabsPanel value="buscar">
          <SearchTab />
        </TabsPanel>
      </Tabs>
    </div>
  );
}

const COLUMNS: { key: keyof PlayerDetail["competitions"][number]; label: string; digits?: number }[] = [
  { key: "appearances", label: "Jogos" },
  { key: "minutes", label: "Min" },
  { key: "goals", label: "Gols" },
  { key: "assists", label: "Assist." },
  { key: "shots", label: "Chutes" },
  { key: "shots_on", label: "No gol" },
  { key: "key_passes", label: "Passes p/ chute" },
  { key: "dribbles", label: "Dribles" },
  { key: "tackles", label: "Desarmes" },
  { key: "duels_won", label: "Duelos ganhos" },
  { key: "fouls", label: "Faltas com." },
  { key: "fouls_drawn", label: "Faltas sofr." },
  { key: "yellow", label: "Amar." },
  { key: "red", label: "Verm." },
  { key: "saves", label: "Defesas" },
  { key: "rating", label: "Nota", digits: 2 },
];

function PlayerView({ id }: { id: string }) {
  const query = useQuery({
    queryKey: ["explore", "player", id],
    queryFn: () => api<PlayerDetail>(`/api/explore/players/${id}`),
  });
  if (query.isPending) return <LoadingState rows={6} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const p = query.data;
  const rows = p.competitions;
  const total = (key: "goals" | "assists" | "appearances" | "minutes") =>
    rows.reduce((sum, r) => sum + (Number(r[key]) || 0), 0);
  const rated = rows.filter((r) => r.rating !== null && r.minutes);
  const rating = rated.length
    ? rated.reduce((s, r) => s + (r.rating ?? 0) * (r.minutes ?? 0), 0) /
      rated.reduce((s, r) => s + (r.minutes ?? 0), 0)
    : null;
  const columns = COLUMNS.filter((c) => c.key === "rating" || rows.some((r) => Number(r[c.key]) > 0));
  const main = rows[0];
  return (
    <div className="flex flex-col gap-4">
      <Link
        href="/jogadores"
        className="text-muted-foreground hover:text-foreground inline-flex w-fit items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden="true" /> Jogadores
      </Link>
      <header className="flex items-center gap-4">
        <Photo id={p.id} size="size-20" />
        <div className="min-w-0">
          <h1 className="font-heading truncate text-2xl font-semibold tracking-tight">{p.name}</h1>
          <p className="text-muted-foreground text-sm">
            {[
              main?.position && (POSITION_NAMES[main.position] ?? main.position),
              p.age && `${p.age} anos`,
              p.nationality,
              p.height,
            ]
              .filter(Boolean)
              .join(" · ")}
            {p.injured && <span className="text-down ml-2 font-medium">lesionado</span>}
          </p>
          {main && <ClubLink id={main.team_id} apiId={main.api_team_id} name={main.team} className="mt-1 text-sm" />}
        </div>
      </header>
      <h2 className="text-muted-foreground -mb-2 text-xs font-semibold tracking-wide uppercase">
        Temporada atual (API-Football)
      </h2>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricCard
          label="Jogos na temporada"
          value={fmt(total("appearances"))}
          hint={`${fmt(total("minutes"))} minutos`}
        />
        <MetricCard label="Gols" value={fmt(total("goals"))} />
        <MetricCard label="Assistências" value={fmt(total("assists"))} />
        <MetricCard label="Nota média" value={fmt(rating, 2)} hint="Pondera pelos minutos em cada competição" />
      </div>
      <PlayerProps id={p.id} />
      <Card>
        <CardHeader>
          <CardTitle>Temporada por competição (API-Football)</CardTitle>
          <CardDescription>
            Números oficiais da temporada atual, inclusive seleção. Podem diferir dos nossos jogo a jogo, que só cobrem
            as competições que acompanhamos.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {rows.length === 0 ? (
            <EmptyState title="Sem jogos nesta temporada" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-xs">
                <thead className="text-muted-foreground">
                  <tr className="border-b">
                    <th scope="col" className="bg-card sticky left-0 py-2 pr-2 text-left font-normal">
                      Competição
                    </th>
                    {columns.map((c) => (
                      <th key={c.key} scope="col" className="px-1.5 py-2 text-right font-normal">
                        {c.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i} className="border-b last:border-0">
                      <th scope="row" className="bg-card sticky left-0 max-w-40 py-2 pr-2 text-left font-medium">
                        <span className="block truncate">{r.competition}</span>
                        <span className="text-muted-foreground block truncate font-normal">{r.team}</span>
                      </th>
                      {columns.map((c) => (
                        <td key={c.key} className="px-1.5 py-2 text-right tabular-nums">
                          {fmt(r[c.key] as number | null, c.digits ?? 0)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function PlayersContent() {
  const id = useSearchParams().get("id");
  return id ? <PlayerView id={id} /> : <PlayersHome />;
}

export default function PlayersPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <PlayersContent />
    </Suspense>
  );
}
