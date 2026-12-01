"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Search, Users } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ClubLink } from "@/components/explore/parts";
import { MetricCard } from "@/components/patterns/metric-card";
import { PlayerHighlights } from "@/components/players/highlights";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { type PlayerDetail, type PlayerSearchItem, POSITION_NAMES, playerPhoto } from "@/lib/explore";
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

function PlayerSearch() {
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const results = useQuery({
    queryKey: ["explore", "players", term],
    queryFn: () => api<PlayerSearchItem[]>(`/api/explore/players/search?q=${encodeURIComponent(term)}`),
    enabled: term.length >= 3,
    staleTime: Infinity,
  });
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Users}
        title="Jogadores"
        summary="Números jogo a jogo, a projeção para o próximo jogo e a comparação entre jogadores."
        actions={
          <Link href="/jogadores/comparar" className="text-primary text-sm hover:underline">
            Comparar jogadores por estatística ›
          </Link>
        }
        about={
          <>
            Os destaques e líderes vêm dos jogos gravados ao vivo (sem gastar requisição). A busca e o perfil vêm da
            API-Football: cada nome novo gasta 1 requisição e fica guardado por 7 dias; o perfil, por 12 horas. Também
            dá para chegar aqui pelo elenco de um clube ou tocando num jogador no Ao vivo.
          </>
        }
      />
      <form
        className="flex max-w-xl gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setTerm(text.trim());
        }}
      >
        <label className="relative block flex-1">
          <span className="sr-only">Nome do jogador</span>
          <Search
            className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
            aria-hidden="true"
          />
          <input
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Nome do jogador (mín. 3 letras, ex.: Saka)"
            className="bg-background focus-visible:ring-ring/50 min-h-11 w-full rounded-lg border pr-3 pl-9 text-sm outline-none focus-visible:ring-3"
          />
        </label>
        <Button type="submit" className="h-11" disabled={text.trim().length < 3}>
          Buscar
        </Button>
      </form>
      {results.isFetching && <LoadingState label="Buscando..." rows={4} />}
      {results.isError && <ErrorState message={results.error.message} onRetry={() => results.refetch()} />}
      {results.data && results.data.length === 0 && (
        <EmptyState title="Nenhum jogador encontrado">Tente o sobrenome, sem acento.</EmptyState>
      )}
      {term.length < 3 && <PlayerHighlights />}
      {results.data && results.data.length > 0 && (
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {results.data.map((p) => (
            <li key={p.id}>
              <Link
                href={`/jogadores?id=${p.id}`}
                className="bg-card hover:border-primary/60 hover:bg-surface-2 flex items-center gap-3 rounded-xl border p-3 text-sm transition-colors"
              >
                <Photo id={p.id} size="size-11" />
                <span className="min-w-0">
                  <span className="block truncate font-medium">{p.name}</span>
                  <span className="text-muted-foreground block truncate text-xs">
                    {[p.position && (POSITION_NAMES[p.position] ?? p.position), p.age && `${p.age} anos`, p.nationality]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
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
          <CardTitle>Por competição</CardTitle>
          <CardDescription>Temporada atual, pela API-Football. Inclui seleção, quando houver.</CardDescription>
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
  return id ? <PlayerView id={id} /> : <PlayerSearch />;
}

export default function PlayersPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <PlayersContent />
    </Suspense>
  );
}
