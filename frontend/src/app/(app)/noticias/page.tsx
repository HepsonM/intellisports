"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ChevronDown, ChevronRight, Newspaper } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useState } from "react";

import { LLM_USAGE_KEY } from "@/components/claude/usage-card";
import { when } from "@/components/competitions/common";
import { TeamLogo } from "@/components/explore/parts";
import { MatchNews } from "@/components/news/match-news";
import { Chips } from "@/components/patterns/chips";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api, formatUsd } from "@/lib/api";
import type { LlmUsage } from "@/lib/types";
import { cn } from "@/lib/utils";

// Redesenho de 03/12/2026 (opção B): a rodada em passos, com os desfalques pela API-Football (fonte licenciada), o
// titular habitual fora quando a escalação sai e as notas (web e suas). Custo e modelos do Claude foram para Sistema.

type Row = {
  match_id: number;
  kickoff: string;
  status: string;
  day: number;
  league: { code: string; name: string; order: number };
  home: string;
  away: string;
  home_api_id: number | null;
  away_api_id: number | null;
  out: { home: number; away: number };
  doubtful: { home: number; away: number };
  notes: number;
  lineup: boolean;
};
type Board = { days: { offset: number; date: string; games: number }[]; games: Row[]; injuries_at: string | null };
type Show = "all" | "injuries" | "lineup" | "notes";

function dayLabel(offset: number, date: string) {
  if (offset === 0) return "Hoje";
  if (offset === 1) return "Amanhã";
  return new Date(`${date}T12:00:00-03:00`)
    .toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" })
    .replace(".", "");
}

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

function absences(out: number, doubtful: number) {
  if (!out && !doubtful) return <span className="text-muted-foreground">–</span>;
  return (
    <span className="tabular-nums">
      {out > 0 && <span className="text-down">{out} fora</span>}
      {out > 0 && doubtful > 0 && " · "}
      {doubtful > 0 && <span className="text-warning">{doubtful} dúvida</span>}
    </span>
  );
}

function CostLine() {
  const query = useQuery({ queryKey: LLM_USAGE_KEY, queryFn: () => api<LlmUsage>("/api/llm/usage") });
  if (!query.data) return null;
  return (
    <p className="text-muted-foreground text-xs">
      Claude este mês: {formatUsd(query.data.spent_usd)} de {formatUsd(query.data.monthly_budget_usd)} ·{" "}
      <Link href="/configuracoes/claude" className="text-primary hover:underline">
        custo e modelos ›
      </Link>
    </p>
  );
}

function NewsBoard() {
  const params = useSearchParams();
  const focus = Number(params.get("jogo")) || null;
  const [day, setDay] = useState<number | "all" | null>(null);
  const [league, setLeague] = useState("all");
  const [show, setShow] = useState<Show>("all");
  const [open, setOpen] = useState<number | null>(focus);
  const query = useQuery({
    queryKey: ["news", "board"],
    queryFn: () => api<Board>("/api/news/board"),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
  if (query.isPending) return <LoadingState rows={8} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  if (!d.games.length) return <EmptyState icon={CalendarDays} title="Nenhum jogo acompanhado nos próximos 7 dias" />;
  const focused = focus ? d.games.find((g) => g.match_id === focus) : undefined;
  const firstDay = focused?.day ?? d.days.find((x) => x.games > 0)?.offset ?? 0;
  const activeDay = day ?? firstDay;
  const inDay = d.games.filter((g) => activeDay === "all" || g.day === activeDay);
  const leagues = [...new Map(inDay.map((g) => [g.league.code, g.league])).values()].sort(
    (a, b) => a.order - b.order || a.name.localeCompare(b.name),
  );
  const activeLeague = leagues.some((l) => l.code === league) ? league : "all";
  const byLeague = inDay.filter((g) => activeLeague === "all" || g.league.code === activeLeague);
  const has = (g: Row, s: Show) =>
    s === "all" ||
    (s === "injuries" && g.out.home + g.out.away + g.doubtful.home + g.doubtful.away > 0) ||
    (s === "lineup" && g.lineup) ||
    (s === "notes" && g.notes > 0);
  const rows = byLeague.filter((g) => has(g, show));
  return (
    <div className="flex flex-col gap-4">
      <Step n={1} title="Dia">
        <Chips
          label="Dia"
          value={activeDay}
          onChange={(v) => {
            setDay(v);
            setOpen(null);
          }}
          options={[
            ...d.days
              .filter((x) => x.games > 0)
              .map((x) => ({ value: x.offset, label: dayLabel(x.offset, x.date), count: x.games })),
            { value: "all" as const, label: "7 dias", count: d.games.length },
          ]}
        />
      </Step>
      {leagues.length > 1 && (
        <Step n={2} title="Competição">
          <Chips
            label="Competição"
            size="sm"
            value={activeLeague}
            onChange={setLeague}
            options={[
              { value: "all", label: "Todas", count: inDay.length },
              ...leagues.map((l) => ({
                value: l.code,
                label: l.name,
                count: inDay.filter((g) => g.league.code === l.code).length,
              })),
            ]}
          />
        </Step>
      )}
      <Step n={leagues.length > 1 ? 3 : 2} title="Mostrar">
        <Chips
          label="Mostrar"
          size="sm"
          value={show}
          onChange={setShow}
          options={[
            { value: "all", label: "Todos", count: byLeague.length },
            { value: "injuries", label: "Com desfalques", count: byLeague.filter((g) => has(g, "injuries")).length },
            { value: "lineup", label: "Escalação saiu", count: byLeague.filter((g) => has(g, "lineup")).length },
            { value: "notes", label: "Com notas", count: byLeague.filter((g) => has(g, "notes")).length },
          ]}
        />
      </Step>
      <CostLine />
      {rows.length === 0 ? (
        <EmptyState title="Nenhum jogo neste recorte" />
      ) : (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full text-sm">
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b text-left">
                <th className="w-6" />
                <th className="py-2 pl-1 font-normal">Hora</th>
                <th className="px-2 py-2 font-normal">Jogo</th>
                <th className="hidden px-2 py-2 font-normal md:table-cell">Desfalques</th>
                <th className="hidden px-2 py-2 font-normal sm:table-cell">Escalação</th>
                <th className="hidden px-3 py-2 text-right font-normal sm:table-cell">Notas</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((g) => {
                const expanded = open === g.match_id;
                return (
                  <Fragment key={g.match_id}>
                    <tr
                      className="hover:bg-muted/40 cursor-pointer border-b align-top"
                      onClick={() => setOpen(expanded ? null : g.match_id)}
                    >
                      <td className="py-2 pl-2">
                        {expanded ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                      </td>
                      <td className="text-muted-foreground py-2 pl-1 text-xs whitespace-nowrap tabular-nums">
                        {g.status === "live" ? (
                          <span className="text-down font-semibold">ao vivo</span>
                        ) : (
                          when(g.kickoff)
                        )}
                        <span className="block text-[11px]">{g.league.name}</span>
                      </td>
                      <td className="px-2 py-2">
                        <span className="flex flex-wrap items-center gap-1.5 font-medium">
                          <TeamLogo apiId={g.home_api_id} name={g.home} size={16} /> {g.home}
                          <span className="text-muted-foreground">×</span>
                          <TeamLogo apiId={g.away_api_id} name={g.away} size={16} /> {g.away}
                        </span>
                        <span className="text-muted-foreground block text-[11px] md:hidden">
                          {g.out.home + g.doubtful.home > 0 || g.out.away + g.doubtful.away > 0
                            ? `desfalques: ${g.out.home + g.doubtful.home} × ${g.out.away + g.doubtful.away}`
                            : "sem desfalques informados"}
                          {g.lineup ? " · escalação ✓" : ""}
                        </span>
                      </td>
                      <td className="hidden px-2 py-2 text-xs md:table-cell">
                        {absences(g.out.home, g.doubtful.home)} <span className="text-muted-foreground">×</span>{" "}
                        {absences(g.out.away, g.doubtful.away)}
                      </td>
                      <td
                        className={cn(
                          "hidden px-2 py-2 text-xs sm:table-cell",
                          g.lineup ? "text-up" : "text-muted-foreground",
                        )}
                      >
                        {g.lineup ? "saiu ✓" : "aguardando"}
                      </td>
                      <td className="text-muted-foreground hidden px-3 py-2 text-right text-xs tabular-nums sm:table-cell">
                        {g.notes || "–"}
                      </td>
                    </tr>
                    {expanded && (
                      <tr className="bg-muted/30 border-b">
                        <td colSpan={6} className="p-3">
                          <MatchNews matchId={g.match_id} showOpen />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-muted-foreground text-[11px]">
        Desfalques atualizados a cada 6 horas pela API-Football
        {d.injuries_at ? ` (última vez ${when(d.injuries_at)})` : ""}. Toque num jogo para ver quem está fora, o titular
        habitual que ficou de fora quando a escalação sai e as notas.
      </p>
    </div>
  );
}

export default function NewsPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Newspaper}
        title="Notícias e escalações"
        summary="Quem não joga nos próximos jogos: desfalques, escalação e notas, só como contexto."
        about={
          <>
            <b>Pelos dados:</b> lesões e suspensões vêm da API-Football (fonte licenciada) a cada 6 horas, e o titular
            habitual fora aparece quando a escalação oficial sai. <b>Pela web:</b> &quot;Pesquisar com o Claude&quot;
            busca o que falta (rodízio, técnico, provável escalação) e registra cada fato com o link da fonte; custa
            alguns centavos de dólar e entra no orçamento do mês. Suas notas são grátis. Nada daqui entra nos modelos ou
            no Agente de Risco: a estratégia de desfalques foi testada e reprovada, porque o mercado já embute a
            escalação.
          </>
        }
      />
      <Suspense fallback={<LoadingState rows={6} />}>
        <NewsBoard />
      </Suspense>
    </div>
  );
}
