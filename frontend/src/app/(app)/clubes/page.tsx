"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Search, Shield } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FormStrip, GameList, TeamLogo } from "@/components/explore/parts";
import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { api, formatPct } from "@/lib/api";
import { type ClubDetail, type ClubGroup, playerPhoto, type SideFrequencies } from "@/lib/explore";
import { LEAGUE_NAMES } from "@/lib/football";
import { cn } from "@/lib/utils";

function fold(text: string) {
  return text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();
}

function ClubList() {
  const [query, setQuery] = useState("");
  const [league, setLeague] = useState("all");
  const groups = useQuery({ queryKey: ["explore", "clubs"], queryFn: () => api<ClubGroup[]>("/api/explore/clubs") });
  const q = fold(query.trim());
  const shown = (groups.data ?? [])
    .filter((g) => league === "all" || g.code === league)
    .map((g) => ({ ...g, clubs: g.clubs.filter((c) => !q || fold(c.name).includes(q)) }))
    .filter((g) => g.clubs.length);
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Shield}
        title="Clubes"
        summary="Forma, frequências em casa e fora, próximos jogos e elenco de cada clube."
        about={
          <>
            Os clubes das 11 competições na temporada atual. Forma e frequências vêm do nosso banco e, para times de
            copa, dos últimos jogos trazidos da API-Football. O elenco vem da API-Football e fica guardado por 7 dias.
          </>
        }
      />
      <div className="flex flex-col gap-3">
        <label className="relative block max-w-md">
          <span className="sr-only">Buscar clube</span>
          <Search
            className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
            aria-hidden="true"
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Buscar clube (ex.: Flamengo, Arsenal)"
            className="bg-background focus-visible:ring-ring/50 min-h-11 w-full rounded-lg border pr-3 pl-9 text-sm outline-none focus-visible:ring-3"
          />
        </label>
        {groups.data && (
          <Chips
            label="Competição"
            size="sm"
            value={league}
            onChange={setLeague}
            options={[
              { value: "all", label: "Todas" },
              ...groups.data.map((g) => ({ value: g.code, label: g.name, count: g.clubs.length })),
            ]}
          />
        )}
      </div>
      {groups.isPending && <LoadingState rows={6} />}
      {groups.isError && <ErrorState message={groups.error.message} onRetry={() => groups.refetch()} />}
      {groups.data && shown.length === 0 && <EmptyState title="Nenhum clube encontrado">Tente outro nome.</EmptyState>}
      {shown.map((g) => (
        <section key={g.code} className="flex flex-col gap-2">
          <h2 className="text-primary text-xs font-semibold tracking-wide uppercase">{g.name}</h2>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {g.clubs.map((c) => (
              <li key={c.id}>
                <Link
                  href={`/clubes?id=${c.id}`}
                  className="bg-card hover:border-primary/60 hover:bg-surface-2 flex min-h-12 items-center gap-2.5 rounded-lg border px-3 text-sm transition-colors"
                >
                  <TeamLogo apiId={c.api_id} name={c.name} size={24} />
                  <span className="truncate">{c.name}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

const FREQ_ROWS: [keyof SideFrequencies, string][] = [
  ["win", "Venceu"],
  ["draw", "Empatou"],
  ["lose", "Perdeu"],
  ["o15", "Mais de 1,5 gol"],
  ["o25", "Mais de 2,5 gols"],
  ["btts", "Ambos marcam"],
  ["o05ht", "Gol no 1º tempo"],
];

function FrequencyCard({ title, f }: { title: string; f: SideFrequencies }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>Últimos {f.games} jogos. Com 10 jogos, a margem de erro é de ~±30 pontos.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 text-sm">
        {f.games === 0 ? (
          <p className="text-muted-foreground">Sem jogos anteriores.</p>
        ) : (
          FREQ_ROWS.map(([key, label]) => {
            const v = f[key] as number | null;
            return (
              <div key={key} className="grid grid-cols-[8.5rem_1fr_3rem] items-center gap-2">
                <span className="text-muted-foreground">{label}</span>
                <span className="bg-muted h-2 overflow-hidden rounded-full">
                  <span
                    className={cn(
                      "block h-full rounded-full",
                      key === "lose" ? "bg-down" : key === "win" ? "bg-up" : "bg-primary",
                    )}
                    style={{ width: `${(v ?? 0) * 100}%` }}
                  />
                </span>
                <span className="text-right tabular-nums">{v === null ? "–" : formatPct(v, 0)}</span>
              </div>
            );
          })
        )}
      </CardContent>
    </Card>
  );
}

function ClubView({ id }: { id: string }) {
  const query = useQuery({
    queryKey: ["explore", "club", id],
    queryFn: () => api<ClubDetail>(`/api/explore/clubs/${id}`),
  });
  if (query.isPending) return <LoadingState rows={6} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const c = query.data;
  const positions = [...new Set(c.squad.map((p) => p.position))];
  return (
    <div className="flex flex-col gap-4">
      <Link
        href="/clubes"
        className="text-muted-foreground hover:text-foreground inline-flex w-fit items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden="true" /> Clubes
      </Link>
      <header className="flex items-center gap-3">
        <TeamLogo apiId={c.api_id} name={c.name} size={56} />
        <div className="min-w-0">
          <h1 className="font-heading truncate text-2xl font-semibold tracking-tight">{c.name}</h1>
          <p className="text-muted-foreground flex flex-wrap gap-x-2 text-sm">
            {c.competitions.map((code) => (
              <Link key={code} href={`/competicoes?c=${code}`} className="hover:text-foreground hover:underline">
                {LEAGUE_NAMES[code] ?? code}
              </Link>
            ))}
          </p>
        </div>
      </header>
      {c.recent.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">Forma (mais recente à esquerda):</span>
          <FormStrip results={c.recent.slice(0, 10).map((g) => g.result)} />
        </div>
      )}
      <Tabs defaultValue="resumo">
        <TabsList>
          <TabsTab value="resumo">Resumo</TabsTab>
          <TabsTab value="jogos">Jogos</TabsTab>
          <TabsTab value="elenco">Elenco{c.squad.length ? ` (${c.squad.length})` : ""}</TabsTab>
        </TabsList>
        <TabsPanel value="resumo" className="flex flex-col gap-4">
          <div className="grid gap-4 md:grid-cols-2">
            <FrequencyCard title="Em casa" f={c.home} />
            <FrequencyCard title="Fora" f={c.away} />
          </div>
          <Callout tone="honest" title="Frequência não é probabilidade">
            Dez jogos dizem pouco, e o mercado já conhece esses números. Para comparar com a odd, veja a tela{" "}
            <Link href="/mercados?aba=frequencias" className="underline">
              Frequências
            </Link>
            , que mostra a diferença para o mercado sem <Term id="margem">margem</Term>.
          </Callout>
          <Card>
            <CardHeader>
              <CardTitle>Próximos jogos</CardTitle>
            </CardHeader>
            <CardContent>
              {c.upcoming.length ? (
                <GameList games={c.upcoming} showLeague />
              ) : (
                <EmptyState title="Nenhum jogo marcado no nosso calendário" />
              )}
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="jogos">
          <Card>
            <CardHeader>
              <CardTitle>Últimos jogos</CardTitle>
              <CardDescription>Todas as competições, placar dos 90 minutos.</CardDescription>
            </CardHeader>
            <CardContent>
              {c.recent.length === 0 ? (
                <EmptyState title="Sem jogos anteriores" />
              ) : (
                <ul className="divide-y text-sm">
                  {c.recent.map((g, i) => (
                    <li key={i} className="grid grid-cols-[4rem_1fr_auto] items-center gap-2 py-2">
                      <span className="text-muted-foreground text-xs tabular-nums">
                        {new Date(g.kickoff_utc).toLocaleDateString("pt-BR", {
                          day: "2-digit",
                          month: "2-digit",
                          year: "2-digit",
                          timeZone: "America/Sao_Paulo",
                        })}
                      </span>
                      <span className="min-w-0">
                        <span className="block truncate">
                          {g.home ? "×" : "@"} {g.opponent}
                        </span>
                        <span className="text-muted-foreground block truncate text-xs">
                          {g.competition} · {g.home ? "em casa" : "fora"}
                        </span>
                      </span>
                      <span className="flex items-center gap-2">
                        <span className="font-semibold tabular-nums">
                          {g.goals_for}–{g.goals_against}
                        </span>
                        <FormStrip results={[g.result]} />
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </TabsPanel>
        <TabsPanel value="elenco">
          {c.squad_error && (
            <Callout tone="warning" title="Elenco indisponível">
              {c.squad_error}
            </Callout>
          )}
          {positions.map((pos) => (
            <section key={pos} className="mb-4 flex flex-col gap-2">
              <h2 className="text-primary text-xs font-semibold tracking-wide uppercase">{pos}</h2>
              <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
                {c.squad
                  .filter((p) => p.position === pos)
                  .map((p) => (
                    <li key={p.id}>
                      <Link
                        href={`/jogadores?id=${p.id}`}
                        className="bg-card hover:border-primary/60 hover:bg-surface-2 flex flex-col items-center gap-1.5 rounded-xl border p-3 text-center text-sm transition-colors"
                      >
                        <span
                          className="bg-muted size-14 rounded-full bg-cover bg-top"
                          style={{ backgroundImage: `url(${playerPhoto(p.id)})` }}
                          aria-hidden="true"
                        />
                        <span className="w-full truncate font-medium">{p.name}</span>
                        <span className="text-muted-foreground text-xs">
                          {p.number !== null && `#${p.number} · `}
                          {p.age !== null ? `${p.age} anos` : ""}
                        </span>
                      </Link>
                    </li>
                  ))}
              </ul>
            </section>
          ))}
        </TabsPanel>
      </Tabs>
    </div>
  );
}

function ClubsContent() {
  const id = useSearchParams().get("id");
  return id ? <ClubView id={id} /> : <ClubList />;
}

export default function ClubsPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <ClubsContent />
    </Suspense>
  );
}
