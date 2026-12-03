"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ChevronDown, ChevronRight } from "lucide-react";
import Link from "next/link";
import { Fragment, useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { Delta, num, SortHead, when } from "@/components/competitions/common";
import { TeamLogo } from "@/components/explore/parts";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Jogos da semana (redesenho de 02/12/2026, opção B): vários jogos lado a lado, sem odd. */

type Expected = { value: number | null; league: number | null };
type Game = {
  match_id: number;
  kickoff: string;
  status: string;
  day: number;
  league: { code: string; name: string; country: string; order: number };
  home: string;
  away: string;
  home_api_id: number | null;
  away_api_id: number | null;
  expected: Partial<Record<Stat, Expected>>;
  referee: { name: string; games: number; cards: number | null; league: number | null } | null;
  stakes: { home: string | null; away: string | null } | null;
  rest: { home: number | null; away: number | null };
  lineup: boolean;
};
type Week = { days: { offset: number; date: string; games: number }[]; games: Game[] };
type Freq = { hits: number; games: number };
type Frequencies = {
  lines: Record<string, number>;
  home: Record<string, Freq>;
  away: Record<string, Freq>;
};

const STATS = [
  { key: "goals", label: "Gols", hint: "pelo mercado" },
  { key: "cards", label: "Cartões", hint: "modelo" },
  { key: "corners", label: "Escanteios", hint: "modelo" },
  { key: "shots_on", label: "Chutes no gol", hint: "modelo" },
] as const;
type Stat = (typeof STATS)[number]["key"];
type Sort = "time" | Stat;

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

function Value({ e }: { e: Expected | undefined }) {
  if (!e || e.value === null) return <span className="text-muted-foreground">–</span>;
  return (
    <span className="tabular-nums">
      <span className="font-semibold">{num(e.value, 1)}</span>
      <span className="block text-[11px] leading-tight">
        <Delta value={e.value} base={e.league} digits={1} />
      </span>
    </span>
  );
}

/** Começo de temporada: "em aberto" dos dois lados não diz nada e só polui. */
function bothOpen(g: Game) {
  return Boolean(g.stakes?.home?.startsWith("em aberto") && g.stakes?.away?.startsWith("em aberto"));
}

function context(g: Game) {
  const parts: string[] = [];
  if (g.referee) {
    parts.push(
      g.referee.games
        ? `árbitro ${g.referee.name} (${num(g.referee.cards, 1)} cartões/jogo; liga ${num(g.referee.league, 1)})`
        : `árbitro ${g.referee.name} (sem histórico na liga)`,
    );
  }
  if (g.rest.home !== null || g.rest.away !== null)
    parts.push(`descanso ${g.rest.home ?? "–"} × ${g.rest.away ?? "–"} dias`);
  return parts.join(" · ");
}

function FrequencyPanel({ g }: { g: Game }) {
  const query = useQuery({
    queryKey: ["week", "freq", g.match_id],
    queryFn: () => api<Frequencies>(`/api/explore/week/${g.match_id}/frequencies`),
    staleTime: 600_000,
  });
  if (query.isPending) return <LoadingState rows={2} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const f = query.data;
  const rows = [
    { key: "goals", label: `Mais de ${num(f.lines.goals, 1)} gols` },
    { key: "btts", label: "Ambos marcam" },
    ...STATS.filter((s) => s.key !== "goals" && f.lines[s.key] !== undefined).map((s) => ({
      key: s.key,
      label: `Mais de ${num(f.lines[s.key], 1)} ${s.label.toLowerCase()}`,
    })),
  ];
  const cell = (x: Freq | undefined) =>
    x && x.games ? (
      <span className={cn("tabular-nums", x.games < 6 && "text-muted-foreground")}>
        {x.hits} de {x.games}
      </span>
    ) : (
      "–"
    );
  return (
    <div className="flex flex-col gap-1.5">
      <table className="w-full max-w-xl text-xs">
        <thead className="text-muted-foreground">
          <tr className="text-left">
            <th className="py-1 font-normal">Nos últimos jogos, o total do jogo passou de…</th>
            <th className="text-right font-normal">{g.home} em casa</th>
            <th className="text-right font-normal">{g.away} fora</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className="border-t">
              <td className="py-1">{r.label}</td>
              <td className="text-right">{cell(f.home[r.key])}</td>
              <td className="text-right">{cell(f.away[r.key])}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-muted-foreground text-[11px]">
        A linha é a média da liga arredondada para baixo + 0,5. Com 10 jogos, a margem de erro é de uns ±30 pontos;
        abaixo de 6 jogos, o número fica apagado. É o passado, não uma chance.
      </p>
    </div>
  );
}

export function WeekBoard() {
  const [day, setDay] = useState<number | "all" | null>(null);
  const [league, setLeague] = useState("all");
  const [sort, setSort] = useState<Sort>("time");
  const [open, setOpen] = useState<number | null>(null);
  const query = useQuery({
    queryKey: ["week"],
    queryFn: () => api<Week>("/api/explore/week"),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
  if (query.isPending) return <LoadingState rows={8} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  if (!d.games.length)
    return (
      <EmptyState icon={CalendarDays} title="Nenhum jogo projetado nos próximos 7 dias">
        As projeções são calculadas a cada 6 horas para os jogos da agenda.
      </EmptyState>
    );
  // A semana começa em amanhã: hoje já tem a sua tela (Hoje), com escalação e decisões do sistema.
  const firstDay =
    d.days.find((x) => x.games > 0 && x.offset >= 1)?.offset ?? d.days.find((x) => x.games > 0)?.offset ?? 0;
  const activeDay = day ?? firstDay;
  const inDay = d.games.filter((g) => activeDay === "all" || g.day === activeDay);
  const leagues = [...new Map(inDay.map((g) => [g.league.code, g.league])).values()].sort(
    (a, b) => a.order - b.order || a.name.localeCompare(b.name),
  );
  const activeLeague = leagues.some((l) => l.code === league) ? league : "all";
  const shown = inDay.filter((g) => activeLeague === "all" || g.league.code === activeLeague);
  const rows = [...shown].sort((a, b) =>
    sort === "time"
      ? a.kickoff.localeCompare(b.kickoff)
      : (b.expected[sort]?.value ?? -1) - (a.expected[sort]?.value ?? -1),
  );
  const top = (stat: Stat) =>
    [...shown]
      .filter((g) => g.expected[stat]?.value !== null && g.expected[stat]?.value !== undefined)
      .sort((a, b) => (b.expected[stat]!.value ?? 0) - (a.expected[stat]!.value ?? 0))
      .slice(0, 3);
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
        {d.days.some((x) => x.offset === 0 && x.games > 0) && (
          <Link href="/" className="text-primary text-xs hover:underline">
            Os jogos de hoje, com escalação e as decisões do sistema, estão em Hoje ›
          </Link>
        )}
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
      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">
          Onde o modelo espera mais
          <span className="text-muted-foreground font-normal"> · neste recorte, sem odd</span>
        </h3>
        <div className="flex [scrollbar-width:none] gap-2 overflow-x-auto pb-1 sm:grid sm:grid-cols-3 sm:overflow-visible">
          {(["cards", "corners", "shots_on"] as const).map((stat) => (
            <div key={stat} className="bg-card w-64 shrink-0 rounded-xl border p-3 sm:w-auto">
              <p className="text-muted-foreground mb-1 text-[11px] font-semibold tracking-wide uppercase">
                {STATS.find((s) => s.key === stat)?.label}
              </p>
              <ol className="flex flex-col gap-1">
                {top(stat).map((g) => (
                  <li key={g.match_id}>
                    <Link
                      href={`/jogo?id=${g.match_id}&aba=pre&m=${stat}`}
                      className="hover:bg-muted flex items-center gap-2 rounded-md px-1 py-0.5 text-sm"
                    >
                      <span className="min-w-0 flex-1 truncate">
                        {g.home} × {g.away}
                      </span>
                      <span className="tabular-nums">
                        <b>{num(g.expected[stat]?.value, 1)}</b>
                        <span className="text-muted-foreground text-[11px]">
                          {" "}
                          (liga {num(g.expected[stat]?.league, 1)})
                        </span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </div>
        <p className="text-muted-foreground text-[11px]">
          Maior número esperado, não sugestão: nenhum modelo de contagem provou valor contra a casa (os testes estão em
          Estudos).
        </p>
      </section>
      <Step n={3} title={`Jogos (${rows.length})`}>
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full text-sm sm:min-w-[720px]">
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b text-left">
                <th className="w-6" />
                <SortHead k="time" label="Hora" sort={sort} onSort={setSort} className="pl-1" />
                <th className="px-2 py-2 font-normal">Jogo</th>
                {STATS.map((s) => (
                  <SortHead
                    key={s.key}
                    k={s.key}
                    label={s.label}
                    sort={sort}
                    onSort={setSort}
                    className="hidden text-right sm:table-cell"
                  />
                ))}
                <th className="px-3 py-2 font-normal" />
              </tr>
            </thead>
            <tbody>
              {rows.map((g) => {
                const expanded = open === g.match_id;
                return (
                  <Fragment key={g.match_id}>
                    <tr className="border-b align-top">
                      <td className="py-2 pl-2">
                        <button
                          type="button"
                          onClick={() => setOpen(expanded ? null : g.match_id)}
                          aria-label={expanded ? "Fechar os últimos jogos" : "Ver os últimos jogos"}
                          className="hover:bg-muted rounded p-0.5"
                        >
                          {expanded ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                        </button>
                      </td>
                      <td className="text-muted-foreground py-2 pl-1 text-xs whitespace-nowrap tabular-nums">
                        {g.status === "live" ? (
                          <span className="text-down font-semibold">ao vivo</span>
                        ) : (
                          when(g.kickoff)
                        )}
                        <span className="block text-[11px]">{g.league.name}</span>
                      </td>
                      <td className="max-w-80 px-2 py-2">
                        <span className="flex items-center gap-1.5 font-medium">
                          <TeamLogo apiId={g.home_api_id} name={g.home} size={16} />
                          <span className="truncate">{g.home}</span>
                          <span className="text-muted-foreground">×</span>
                          <TeamLogo apiId={g.away_api_id} name={g.away} size={16} />
                          <span className="truncate">{g.away}</span>
                        </span>
                        <span className="text-muted-foreground block text-[11px]">{context(g)}</span>
                        {g.stakes && (g.stakes.home || g.stakes.away) && !bothOpen(g) && (
                          <span className="text-muted-foreground block text-[11px]">
                            disputa: {g.stakes.home ?? "–"} × {g.stakes.away ?? "–"}
                          </span>
                        )}
                        <span className="mt-1 flex flex-wrap gap-x-3 text-xs sm:hidden">
                          {STATS.map((s) => (
                            <span key={s.key} className="tabular-nums">
                              <span className="text-muted-foreground">{s.label}</span>{" "}
                              <b>{num(g.expected[s.key]?.value, 1)}</b>
                            </span>
                          ))}
                        </span>
                        <span className={cn("block text-[11px]", g.lineup ? "text-up" : "text-muted-foreground")}>
                          escalação: {g.lineup ? "confirmada ✓" : "aguardando"}
                        </span>
                      </td>
                      {STATS.map((s) => (
                        <td key={s.key} className="hidden px-2 py-2 text-right sm:table-cell">
                          <Value e={g.expected[s.key]} />
                        </td>
                      ))}
                      <td className="px-3 py-2 text-right">
                        <Link
                          href={`/jogo?id=${g.match_id}&aba=pre`}
                          className="text-primary text-xs whitespace-nowrap hover:underline"
                        >
                          abrir ›
                        </Link>
                      </td>
                    </tr>
                    {expanded && (
                      <tr className="bg-muted/30 border-b">
                        <td />
                        <td colSpan={STATS.length + 3} className="px-2 py-2">
                          <FrequencyPanel g={g} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Step>
      <ChartGuide title="Como ler">
        <p>
          Cada número é o total esperado no jogo (os dois times somados) e a seta compara com a média da liga.{" "}
          <b>Cartões, escanteios e chutes no gol</b> vêm dos nossos modelos de contagem (calibrados no histórico; nenhum
          provou valor contra a casa). <b>Gols</b> (aparecem ~48 h antes do jogo, quando chegam as odds) vêm do próprio
          mercado, sem a margem: o nosso modelo de gols foi reprovado. Toque no cabeçalho para ordenar; na seta ▸, veja
          quantas vezes o total passou da linha nos últimos jogos dos dois times. Odds e a escada de linhas ficam no
          Pré-jogo de cada jogo. É descrição, não sinal.
        </p>
      </ChartGuide>
    </div>
  );
}
