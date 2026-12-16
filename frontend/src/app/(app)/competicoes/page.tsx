"use client";
/* eslint-disable @next/next/no-img-element -- logos externos pequenos (servidor de imagens da API-Football) */

import { useQuery } from "@tanstack/react-query";
import { Trophy } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { CompareView } from "@/components/competitions/compare-view";
import { RefereesView } from "@/components/competitions/referees-view";
import { RoundsView } from "@/components/competitions/rounds-view";
import { TableView } from "@/components/competitions/table-view";
import { TeamsView } from "@/components/competitions/teams-view";
import { Chips } from "@/components/patterns/chips";
import { PageHeader } from "@/components/patterns/page-header";
import { ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { LIVE_LEAGUE_ORDER } from "@/lib/football";
import { leagueLogo } from "@/lib/explore";

type Competition = {
  code: string;
  api_id: number;
  name: string;
  country: string;
  season: string;
  cup: boolean;
  games: number;
  live: number;
  next_kickoff: string | null;
  active: boolean;
  reason: string | null;
};

const VIEWS = [
  { value: "tabela", label: "Tabela" },
  { value: "rodadas", label: "Rodadas" },
  { value: "times", label: "Times em números" },
  { value: "arbitros", label: "Árbitros" },
] as const;
type View = (typeof VIEWS)[number]["value"];

// Em destaque nas opções; as outras ficam no seletor ao lado (45 competições não cabem em botões).
const FEATURED = LIVE_LEAGUE_ORDER;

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

function CompetitionsContent() {
  const params = useSearchParams();
  const router = useRouter();
  const query = useQuery({
    queryKey: ["leagues", "overview"],
    queryFn: () => api<Competition[]>("/api/explore/leagues"),
    refetchInterval: 60_000,
  });
  const list = query.data ?? [];
  const raw = params.get("c");
  const chosen = list.find((c) => c.code === raw) ?? null;
  const code = chosen ? chosen.code : "todas";
  const rawView = params.get("ver");
  const view: View = VIEWS.some((v) => v.value === rawView) ? (rawView as View) : chosen?.cup ? "rodadas" : "tabela";
  const go = (c: string, v?: View) => {
    const q = new URLSearchParams();
    if (c !== "todas") q.set("c", c);
    if (c !== "todas" && v) q.set("ver", v);
    router.replace(`/competicoes${q.size ? `?${q}` : ""}`, { scroll: false });
  };
  const active = list.filter((c) => c.active && FEATURED.includes(c.code));
  const others = list.filter((c) => !active.includes(c));
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Trophy}
        title="Competições"
        summary="A liga inteira lado a lado: tabela, rodadas, números dos times e árbitros."
        about={
          <>
            <b>Todas</b> compara as ligas entre si e com as 3 temporadas anteriores. Escolhendo uma competição:{" "}
            <b>Tabela</b> (geral, só em casa, só fora), <b>Rodadas</b> (resultados e próximos jogos),{" "}
            <b>Times em números</b> (a favor e contra por jogo) e <b>Árbitros</b> (cartões por jogo contra a média).
            Tudo vem do nosso banco, sem gastar requisição; só a classificação vem da API-Football, guardada por 3
            horas. É descrição da liga, não sinal.
          </>
        }
      />
      {query.isPending && <LoadingState rows={3} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && (
        <Step n={1} title="Competição">
          <div className="flex flex-wrap items-center gap-2">
            <Chips
              label="Competição"
              size="sm"
              value={code}
              onChange={(c) => go(c)}
              options={[
                { value: "todas", label: "Todas (comparar)" },
                ...active.map((c) => ({
                  value: c.code,
                  label: (
                    <>
                      {c.name}
                      {c.live > 0 && <span className="text-down font-semibold">● {c.live}</span>}
                    </>
                  ),
                })),
              ]}
            />
            {others.length > 0 && (
              <select
                value={others.some((c) => c.code === code) ? code : ""}
                onChange={(e) => e.target.value && go(e.target.value)}
                className="bg-background text-foreground h-8 rounded-lg border px-2 text-xs"
                aria-label="Outras competições"
              >
                <option value="">+ mais ({others.length})</option>
                {others.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name}
                    {c.live > 0 ? ` ● ${c.live} ao vivo` : c.active ? "" : " (sem jogos)"}
                  </option>
                ))}
              </select>
            )}
          </div>
        </Step>
      )}
      {query.data && !chosen && <CompareView onPick={(c) => go(c)} />}
      {chosen && (
        <>
          <header className="flex flex-wrap items-center gap-3">
            <img
              src={leagueLogo(chosen.api_id)}
              alt=""
              width={36}
              height={36}
              className="shrink-0 rounded bg-white/90 object-contain p-0.5"
            />
            <div className="min-w-0 flex-1">
              <h2 className="font-heading text-xl font-semibold tracking-tight">{chosen.name}</h2>
              <p className="text-muted-foreground text-sm">
                {chosen.country} · temporada {chosen.season} · {chosen.games} {chosen.games === 1 ? "jogo" : "jogos"} no
                nosso banco
                {chosen.live > 0 && (
                  <>
                    {" · "}
                    <Link href="/ao-vivo" className="text-down font-medium hover:underline">
                      ● {chosen.live} ao vivo agora
                    </Link>
                  </>
                )}
              </p>
              {chosen.reason && <p className="text-muted-foreground text-xs">Poucos dados: {chosen.reason}.</p>}
            </div>
          </header>
          <Step n={2} title="O que ver">
            <Chips
              label="O que ver"
              size="sm"
              value={view}
              onChange={(v) => go(chosen.code, v)}
              options={VIEWS.map((v) => ({ value: v.value, label: v.label }))}
            />
          </Step>
          <Step n={3} title={VIEWS.find((v) => v.value === view)?.label ?? ""}>
            {view === "tabela" && <TableView code={chosen.code} onRounds={() => go(chosen.code, "rodadas")} />}
            {view === "rodadas" && <RoundsView key={chosen.code} code={chosen.code} />}
            {view === "times" && <TeamsView key={chosen.code} code={chosen.code} />}
            {view === "arbitros" && <RefereesView code={chosen.code} />}
          </Step>
        </>
      )}
    </div>
  );
}

export default function CompetitionsPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <CompetitionsContent />
    </Suspense>
  );
}
