"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Search, Shield } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { GamesView, NumbersView, OverviewView, SquadView } from "@/components/clubs/club-views";
import { PatternsView } from "@/components/clubs/patterns-view";
import { when } from "@/components/competitions/common";
import { ClubLink, FormStrip, fromPortuguese, TeamLogo } from "@/components/explore/parts";
import { Chips } from "@/components/patterns/chips";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { CUP_CODES, LEAGUE_NAMES, MORE_LEAGUES } from "@/lib/football";
import { cn } from "@/lib/utils";

const LEAGUES = [
  { value: "EPL", label: "Premier League" },
  { value: "LA_LIGA", label: "La Liga" },
  { value: "SERIE_A", label: "Serie A" },
  { value: "BUNDESLIGA", label: "Bundesliga" },
  { value: "BRASILEIRAO", label: "Brasileirão" },
  { value: "CHAMPIONSHIP", label: "Championship" },
  { value: "BRASILEIRAO_B", label: "Série B" },
];
const named = (codes: string[]) => codes.map((c) => ({ value: c, label: LEAGUE_NAMES[c] ?? c }));
const MORE = named(MORE_LEAGUES);
const CUPS = named(CUP_CODES);

type IndexRow = {
  id: number;
  name: string;
  api_id: number | null;
  position: number | null;
  form: string[];
  next: { match_id: number; kickoff: string; competition: string; home: boolean; opponent: string } | null;
};
type Index = { code: string; name: string; cup: boolean; clubs: IndexRow[] };
type ClubHit = { id: number; name: string; api_id: number | null };

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-muted-foreground text-xs font-medium">
        <span className="bg-muted text-foreground mr-1.5 inline-flex size-5 items-center justify-center rounded-full text-[11px]">
          {n}
        </span>
        {title}
      </p>
      {children}
    </div>
  );
}

function ClubSearch() {
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTerm(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);
  const query = useQuery({
    queryKey: ["clubs", "search", term],
    queryFn: () => api<ClubHit[]>(`/api/explore/search?q=${encodeURIComponent(term)}`),
    enabled: term.length >= 2,
    staleTime: 600_000,
  });
  return (
    <div className="flex max-w-xl flex-col gap-2">
      <label className="relative block">
        <span className="sr-only">Buscar clube</span>
        <Search
          className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
          aria-hidden="true"
        />
        <input
          type="search"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Buscar clube em todas as competições"
          className="bg-background focus-visible:ring-ring/50 min-h-10 w-full rounded-lg border pr-3 pl-9 text-sm outline-none focus-visible:ring-3"
        />
      </label>
      {query.data && term.length >= 2 && (
        <ul className="flex flex-wrap gap-2">
          {query.data.length === 0 && <li className="text-muted-foreground text-sm">Nenhum clube com esse nome.</li>}
          {query.data.map((c) => (
            <li key={c.id}>
              <Link
                href={`/clubes?id=${c.id}`}
                className="hover:bg-muted flex items-center gap-2 rounded-full border px-3 py-1 text-sm"
              >
                <TeamLogo apiId={c.api_id} name={c.name} size={18} /> {c.name}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ClubIndex() {
  const params = useSearchParams();
  const router = useRouter();
  const code = [...LEAGUES, ...MORE, ...CUPS].some((l) => l.value === params.get("c")) ? params.get("c")! : "EPL";
  const query = useQuery({
    queryKey: ["clubs", "index", code],
    queryFn: () => api<Index>(`/api/explore/club-board/index?code=${code}`),
    staleTime: 300_000,
    placeholderData: (prev) => prev,
  });
  const go = (c: string) => router.replace(`/clubes?c=${c}`, { scroll: false });
  const d = query.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Shield}
        title="Clubes"
        summary="Um clube de cada vez: forma, números a favor e contra, jogos e elenco."
        about={
          <>
            Escolha a competição e o clube (ou busque pelo nome). Cada clube aparece uma vez, na liga nacional dele; nas
            copas, só os que não têm liga acompanhada. Tudo vem do nosso banco, sem gastar requisição; só a lista do
            elenco da API-Football (guardada por 7 dias) completa quem ainda não jogou. É descrição, não sinal.
          </>
        }
      />
      <ClubSearch />
      <Step n={1} title="Competição">
        <div className="flex flex-wrap items-center gap-2">
          <Chips label="Liga" size="sm" value={code} onChange={go} options={LEAGUES} />
          <select
            value={[...MORE, ...CUPS].some((c) => c.value === code) ? code : ""}
            onChange={(e) => e.target.value && go(e.target.value)}
            className="bg-background text-foreground h-8 rounded-lg border px-2 text-xs"
            aria-label="Outras ligas e copas"
          >
            <option value="">+ mais ({MORE.length + CUPS.length})</option>
            <optgroup label="Outras ligas">
              {MORE.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </optgroup>
            <optgroup label="Copas">
              {CUPS.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </optgroup>
          </select>
        </div>
      </Step>
      <Step n={2} title="Clube">
        {query.isPending && <LoadingState rows={8} />}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {d && d.clubs.length === 0 && (
          <EmptyState title="Nenhum clube aqui">
            {d.cup ? "Todos os clubes desta copa já aparecem na liga nacional deles." : "Sem jogos nesta temporada."}
          </EmptyState>
        )}
        {d && d.clubs.length > 0 && (
          <div className="bg-card overflow-x-auto rounded-xl border">
            <table className="w-full text-sm">
              <thead className="text-muted-foreground text-xs">
                <tr className="border-b text-left">
                  {!d.cup && <th className="w-10 py-2 pl-3 font-normal">#</th>}
                  <th className={cn("py-2 font-normal", d.cup && "pl-3")}>Clube</th>
                  <th className="hidden px-2 py-2 font-normal sm:table-cell">Forma (antigo → recente)</th>
                  <th className="px-3 py-2 font-normal">Próximo jogo</th>
                </tr>
              </thead>
              <tbody>
                {d.clubs.map((c) => (
                  <tr key={c.id} className="h-11 border-b last:border-0">
                    {!d.cup && <td className="text-muted-foreground pl-3 tabular-nums">{c.position ?? "–"}</td>}
                    <td className={cn("max-w-56", d.cup && "pl-3")}>
                      <ClubLink id={c.id} apiId={c.api_id} name={c.name} className="font-medium" />
                    </td>
                    <td className="hidden px-2 sm:table-cell">
                      {c.form.length > 0 && <FormStrip results={fromPortuguese(c.form)} />}
                    </td>
                    <td className="text-muted-foreground px-3 text-xs">
                      {c.next ? (
                        <Link href={`/jogo?id=${c.next.match_id}`} className="hover:underline">
                          <span className="tabular-nums">{when(c.next.kickoff)}</span> · {c.next.home ? "×" : "@"}{" "}
                          {c.next.opponent}
                          <span className="hidden md:inline"> · {c.next.competition}</span>
                        </Link>
                      ) : (
                        "–"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && !d.cup && (
          <Link href={`/competicoes?c=${code}&ver=tabela`} className="text-primary w-fit text-xs hover:underline">
            Ver a tabela completa em Competições ›
          </Link>
        )}
      </Step>
    </div>
  );
}

const VIEWS = [
  { value: "geral", label: "Visão geral" },
  { value: "numeros", label: "Números" },
  { value: "jogos", label: "Jogos" },
  { value: "padroes", label: "Padrões" },
  { value: "elenco", label: "Elenco" },
] as const;
type View = (typeof VIEWS)[number]["value"];

type Header = {
  id: number;
  name: string;
  api_id: number | null;
  country: string;
  league: string | null;
  league_name: string | null;
  position: number | null;
  stakes: { text: string; kind: string; best: number; worst: number } | null;
  competitions: { code: string; name: string }[];
};

function ClubView({ id }: { id: number }) {
  const params = useSearchParams();
  const router = useRouter();
  const raw = params.get("ver");
  const view: View = VIEWS.some((v) => v.value === raw) ? (raw as View) : "geral";
  const go = (v: View) => router.replace(`/clubes?id=${id}&ver=${v}`, { scroll: false });
  const query = useQuery({
    queryKey: ["clubs", "header", id],
    queryFn: () => api<Header>(`/api/explore/club-board/${id}`),
    staleTime: 300_000,
  });
  if (query.isPending) return <LoadingState rows={4} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const h = query.data;
  return (
    <div className="flex flex-col gap-4">
      <Link
        href={h.league ? `/clubes?c=${h.league}` : "/clubes"}
        className="text-muted-foreground hover:text-foreground inline-flex w-fit items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden="true" /> Clubes
      </Link>
      <header className="flex items-center gap-3">
        <TeamLogo apiId={h.api_id} name={h.name} size={48} />
        <div className="min-w-0">
          <h1 className="font-heading truncate text-2xl font-semibold tracking-tight">{h.name}</h1>
          <p className="text-muted-foreground text-sm">
            {h.country}
            {h.league_name && ` · ${h.position ? `${h.position}º na ` : ""}${h.league_name}`}
            {h.competitions.length > 1 &&
              ` · também ${h.competitions
                .filter((c) => c.code !== h.league)
                .map((c) => c.name)
                .join(", ")}`}
          </p>
          {h.stakes && (
            <p
              className={cn(
                "text-sm",
                h.stakes.kind === "relegation" || h.stakes.text === "rebaixado" ? "text-down" : "text-foreground",
              )}
            >
              {h.stakes.text}
              {h.stakes.best !== h.stakes.worst && (
                <span className="text-muted-foreground text-xs">
                  {" "}
                  (pode terminar de {h.stakes.best}º a {h.stakes.worst}º)
                </span>
              )}
            </p>
          )}
        </div>
      </header>
      <Step n={1} title="O que ver">
        <Chips label="O que ver" size="sm" value={view} onChange={go} options={VIEWS.map((v) => ({ ...v }))} />
      </Step>
      {view === "geral" && <OverviewView id={id} onNumbers={() => go("numeros")} />}
      {view === "numeros" && <NumbersView id={id} />}
      {view === "jogos" && <GamesView id={id} />}
      {view === "padroes" && <PatternsView id={id} />}
      {view === "elenco" && <SquadView id={id} />}
    </div>
  );
}

function ClubsContent() {
  const id = Number(useSearchParams().get("id"));
  return id ? <ClubView id={id} /> : <ClubIndex />;
}

export default function ClubsPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <ClubsContent />
    </Suspense>
  );
}
