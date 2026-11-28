"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Database, LayoutDashboard, NotebookPen, Radio, Scale, Wallet } from "lucide-react";
import Link from "next/link";

import { FixturesCard } from "@/components/fixtures-card";
import { useBankroll } from "@/components/kill-switch";
import { ProtocolsCard } from "@/components/protocols-card";
import { Callout } from "@/components/patterns/callout";
import { StatusBadge } from "@/components/entries/entry-parts";
import { EmptyState, ErrorState } from "@/components/states";
import { StatusStrip } from "@/components/status-strip";
import { Term } from "@/components/term";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { api, formatBrl } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import { type EntriesResponse, todayBrasilia } from "@/lib/entries";
import type { Connection, LiveBoard, Onboarding } from "@/lib/types";

function SeeAll({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="text-primary inline-flex items-center gap-1 text-sm font-medium hover:underline">
      {children} <ArrowRight className="size-4" aria-hidden="true" />
    </Link>
  );
}

/** Os jogos com mais pressão agora (mesma consulta do quadro ao vivo: o cache é compartilhado). */
function LiveNow() {
  const query = useQuery({
    queryKey: ["live-board"],
    queryFn: () => api<LiveBoard>("/api/live/board"),
    refetchInterval: 30_000,
  });
  const live = (query.data?.rows ?? [])
    .filter((r) => r.status === "live")
    .sort(
      (a, b) =>
        Math.max(...(b.pressure_now ?? [0, 0])) - Math.max(...(a.pressure_now ?? [0, 0])) ||
        (a.minute ?? 0) - (b.minute ?? 0),
    );
  return (
    <Card className="lg:col-span-2">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Radio className="text-primary size-4" aria-hidden="true" /> Ao vivo agora
          </CardTitle>
          <CardDescription>
            {live.length ? `${live.length} jogo(s) rolando, os de mais pressão primeiro.` : "Jogos das 11 competições."}
          </CardDescription>
        </div>
        <SeeAll href="/ao-vivo">Ver todos</SeeAll>
      </CardHeader>
      <CardContent>
        {query.isPending && (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        )}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {query.data && live.length === 0 && (
          <EmptyState icon={Radio} title="Nenhum jogo rolando agora">
            {query.data.rows.some((r) => r.status === "scheduled")
              ? "Há jogos começando nas próximas horas: veja em Ao vivo."
              : "Os jogos das competições coletadas aparecem aqui assim que começam."}
          </EmptyState>
        )}
        {live.length > 0 && (
          <ul className="divide-y">
            {live.slice(0, 5).map((r) => {
              const p = r.pressure_now ?? [0, 0];
              return (
                <li key={r.match_id}>
                  <Link
                    href={`/jogo?id=${r.match_id}&aba=aovivo`}
                    className="hover:bg-muted/50 grid grid-cols-[3rem_1fr_5rem] items-center gap-3 rounded-lg px-1 py-2 text-sm"
                  >
                    <span className="text-primary text-xs font-semibold tabular-nums">
                      {r.period === "HT" ? "Int" : `${r.minute ?? "–"}'`}
                    </span>
                    <span className="min-w-0">
                      <span className="flex justify-between gap-2">
                        <span className="truncate">{r.home}</span>
                        <span key={`h${r.home_goals}`} className="flash px-0.5 font-semibold tabular-nums">
                          {r.home_goals ?? "–"}
                        </span>
                      </span>
                      <span className="flex justify-between gap-2">
                        <span className="truncate">{r.away}</span>
                        <span key={`a${r.away_goals}`} className="flash px-0.5 font-semibold tabular-nums">
                          {r.away_goals ?? "–"}
                        </span>
                      </span>
                      <span className="text-muted-foreground text-[11px]">{LEAGUE_NAMES[r.league] ?? r.league}</span>
                    </span>
                    <span className="flex flex-col gap-1.5" aria-label={`Pressão ${p[0]} contra ${p[1]}`}>
                      {(["home", "away"] as const).map((side, i) => (
                        <span key={side} className="bg-muted h-1.5 overflow-hidden rounded-full">
                          <span
                            className={`block h-full rounded-full transition-[width] duration-500 ${side === "home" ? "bg-home" : "bg-away"}`}
                            style={{ width: `${Math.min(100, p[i])}%` }}
                          />
                        </span>
                      ))}
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

/** As entradas de hoje (estudos, diário de valor, apostas no papel...), as mais recentes primeiro. */
function RecentEntries() {
  const today = todayBrasilia();
  const query = useQuery({
    queryKey: ["entries", "painel", today],
    queryFn: () => api<EntriesResponse>(`/api/entries?date_from=${today}&date_to=${today}`),
    refetchInterval: 60_000,
    retry: 3,
  });
  const entries = query.data?.entries.slice(0, 6) ?? [];
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          <NotebookPen className="text-primary size-4" aria-hidden="true" /> Entradas de hoje
        </CardTitle>
        <SeeAll href="/entradas?periodo=hoje">Todas</SeeAll>
      </CardHeader>
      <CardContent>
        {query.isPending && (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-10" />
            ))}
          </div>
        )}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {query.data && entries.length === 0 && (
          <EmptyState title="Nenhuma entrada hoje">
            As entradas são decididas até 70 minutos antes do apito de cada jogo com preço.
          </EmptyState>
        )}
        {entries.length > 0 && (
          <ul className="flex flex-col gap-2">
            {entries.map((e) => (
              <li key={e.id}>
                <Link
                  href={`/jogo?id=${e.match_id}&aba=entradas`}
                  className="hover:bg-muted -mx-2 flex items-start justify-between gap-2 rounded-lg px-2 py-1 text-sm"
                >
                  <span className="min-w-0">
                    <span className="block truncate font-medium">
                      {e.market_label}: {e.selection_label}
                      {e.odd ? ` a ${e.odd.toFixed(2).replace(".", ",")}` : ""}
                    </span>
                    <span className="text-muted-foreground block truncate text-xs">
                      {e.home} × {e.away} · {e.study_name ?? e.origin_label}
                    </span>
                  </span>
                  <StatusBadge entry={e} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function BankrollCard() {
  const query = useBankroll();
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          <Wallet className="text-primary size-4" aria-hidden="true" /> <Term id="banca-ficticia">Banca fictícia</Term>
        </CardTitle>
        <SeeAll href="/banca">Banca</SeeAll>
      </CardHeader>
      <CardContent className="flex flex-col gap-1">
        {query.isPending && <Skeleton className="h-16" />}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {query.data && (
          <>
            <p className="font-heading text-3xl font-semibold tabular-nums">{formatBrl(query.data.balance)}</p>
            <p className="text-muted-foreground text-sm">
              Inicial {formatBrl(query.data.initial)} · {query.data.open_bets} aberta(s) ·{" "}
              {query.data.can_bet ? "Agente de Risco liberado" : "Agente de Risco bloqueando"}
            </p>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function VerdictCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Scale className="text-primary size-4" aria-hidden="true" /> Veredito honesto
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 text-sm">
        <Callout tone="honest" title="Até agora, nenhum valor provado.">
          Elo, Dixon-Coles e o meta-modelo erram mais que a <Term id="odd-fechamento">odd de fechamento</Term> sem{" "}
          <Term id="margem">margem</Term>; o contexto da tabela não se repetiu; as 4 regras pré-live foram reprovadas em
          10 temporadas; as regras de alerta ao vivo foram desligadas por não terem critério de valor. Os modelos de
          cartões, chutes no gol e escanteios por time estão em teste pré-registrado. O que não prova valor fica
          desligado.
        </Callout>
        <SeeAll href="/avaliacao">Ver os testes</SeeAll>
      </CardContent>
    </Card>
  );
}

/** Onboarding e fontes só aparecem quando há algo pendente. */
function Pending() {
  const onboarding = useQuery({ queryKey: ["onboarding"], queryFn: () => api<Onboarding>("/api/onboarding") });
  const sources = useQuery({ queryKey: ["connections"], queryFn: () => api<Connection[]>("/api/connections") });
  const plan = useQuery({
    queryKey: ["api-football-plan"],
    queryFn: () =>
      api<{ plan: string | null; end: string | null; days_left: number | null; paid: boolean | null; warn: boolean }>(
        "/api/live/plan",
      ),
  });
  const planWarn = plan.data?.warn ?? false;
  const steps = onboarding.data?.steps ?? [];
  const done = steps.filter((s) => s.completed).length;
  const broken = (sources.data ?? []).filter((c) => c.provider !== "anthropic" && c.status !== "connected");
  const showOnboarding = onboarding.data && onboarding.data.progress_pct < 100;
  if (!showOnboarding && broken.length === 0 && !planWarn) return null;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {showOnboarding && (
        <Card>
          <CardHeader>
            <CardTitle>Começando do zero</CardTitle>
            <CardDescription>
              {done} de {steps.length} passos concluídos.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <Progress value={onboarding.data.progress_pct} aria-label={`Progresso: ${onboarding.data.progress_pct}%`} />
            <SeeAll href="/onboarding">Continuar</SeeAll>
          </CardContent>
        </Card>
      )}
      {planWarn && plan.data && (
        <Card className="border-warning/50">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Database className="text-warning size-4" aria-hidden="true" />
              {plan.data.paid === false
                ? "API-Football no plano grátis"
                : `API-Football ${plan.data.plan ?? ""} vence em ${plan.data.days_left} dia(s)`}
            </CardTitle>
            <CardDescription>
              {plan.data.paid === false
                ? "Sem o plano pago, o coletor acompanha um jogo por vez e os protocolos (pressão v2, escanteio 10', pressão × odd) quase param de crescer."
                : "A assinatura não renova sozinha. Sem ela, o coletor volta a um jogo por vez e os protocolos quase param de crescer."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <SeeAll href="/configuracoes/conexoes">Conexões</SeeAll>
          </CardContent>
        </Card>
      )}
      {broken.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Database className="text-warning size-4" aria-hidden="true" /> Fontes com pendência
            </CardTitle>
            <CardDescription>{broken.map((c) => c.provider).join(", ")}</CardDescription>
          </CardHeader>
          <CardContent>
            <SeeAll href="/configuracoes/conexoes">Conexões</SeeAll>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function DashboardPage() {
  return (
    <div className="flex flex-col gap-4">
      <header>
        <h1 className="font-heading flex items-center gap-2 text-2xl font-semibold tracking-tight sm:text-[1.75rem]">
          <LayoutDashboard className="text-primary size-6" aria-hidden="true" /> Painel
        </h1>
        <p className="text-muted-foreground text-sm">O que está acontecendo agora e como está o estudo.</p>
      </header>
      <StatusStrip />
      <div className="grid gap-4 lg:grid-cols-3">
        <LiveNow />
        <RecentEntries />
      </div>
      <ProtocolsCard />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <FixturesCard />
        </div>
        <div className="flex flex-col gap-4">
          <BankrollCard />
          <VerdictCard />
        </div>
      </div>
      <Pending />
    </div>
  );
}
