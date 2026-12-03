"use client";

import { useQuery } from "@tanstack/react-query";
import { Database, House } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { DecisionsCard } from "@/components/home/decisions-card";
import { HealthBanner } from "@/components/home/health-banner";
import { StatusStrip } from "@/components/home/status-strip";
import { TodayGames } from "@/components/home/today-games";
import { ago, useClock, useToday } from "@/components/home/use-today";
import { YesterdayCard } from "@/components/home/yesterday-card";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { dayTitle } from "@/lib/games";
import type { Connection, Onboarding } from "@/lib/types";

function SeeAll({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="text-primary text-xs hover:underline">
      {children} ›
    </Link>
  );
}

/** Onboarding, plano da API-Football e fontes: só aparecem quando há algo pendente. */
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
    <div className="grid gap-3 md:grid-cols-3">
      {showOnboarding && (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Começando do zero</CardTitle>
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
            <CardTitle className="flex items-center gap-2 text-sm">
              <Database className="text-warning size-4" aria-hidden="true" />
              {plan.data.paid === false
                ? "API-Football no plano grátis"
                : `API-Football ${plan.data.plan ?? ""} vence em ${plan.data.days_left} dia(s)`}
            </CardTitle>
            <CardDescription>
              A assinatura não renova sozinha. Sem ela, o coletor volta a um jogo por vez e os estudos ao vivo quase
              param de crescer.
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
            <CardTitle className="flex items-center gap-2 text-sm">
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

/** A data de hoje e "atualizado há X": leem o relógio, então ficam no cliente e dentro de Suspense. */
function TodayLabel() {
  const today = useToday();
  const now = useClock();
  return (
    <>
      {today.data ? dayTitle(today.data.generated_at) : "Hoje"}
      {today.dataUpdatedAt > 0 && now !== null ? ` · atualizado ${ago(today.dataUpdatedAt, now)}` : ""}
    </>
  );
}

export default function HomePage() {
  return (
    <div className="flex flex-col gap-4">
      <header>
        <h1 className="font-heading flex items-center gap-2 text-2xl font-semibold tracking-tight sm:text-[1.75rem]">
          <House className="text-primary size-6" aria-hidden="true" /> Hoje
        </h1>
        <p className="text-muted-foreground text-sm">
          <Suspense fallback="Hoje">
            <TodayLabel />
          </Suspense>
        </p>
      </header>
      <StatusStrip />
      <HealthBanner />
      <Pending />
      <DecisionsCard />
      <Suspense fallback={<Skeleton className="h-96 rounded-xl" />}>
        <TodayGames />
      </Suspense>
      <YesterdayCard />
    </div>
  );
}
