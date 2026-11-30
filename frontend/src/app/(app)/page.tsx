"use client";

import { useQuery } from "@tanstack/react-query";
import { Database, House, Scale } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { HealthBanner } from "@/components/home/health-banner";
import { BankrollLine, EntriesNowCard, PathToBankCard } from "@/components/home/side-cards";
import { TodayGames } from "@/components/home/today-games";
import { Term } from "@/components/term";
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

function VerdictCard() {
  return (
    <section className="bg-card flex flex-col gap-2 rounded-xl border p-4">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <Scale className="text-primary size-4" aria-hidden="true" /> Veredito honesto
      </h2>
      <p className="text-muted-foreground text-xs leading-relaxed">
        Nenhum modelo próprio venceu a <Term id="odd-fechamento">odd de fechamento</Term> da Pinnacle: Elo, Dixon-Coles,
        meta-modelo e o modelo de gols por time foram reprovados no histórico. O único efeito real até agora é a{" "}
        <b className="text-foreground">casa lenta</b>: casas comuns demoram a copiar a Pinnacle (CLV de +1,77% nas
        temporadas reservadas), em estudo daqui para frente. A maioria dos apostadores perde por causa da{" "}
        <Term id="margem">margem</Term>.
      </p>
      <SeeAll href="/ranking">Ver o ranking das estratégias</SeeAll>
    </section>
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

export default function HomePage() {
  return (
    <div className="flex flex-col gap-4">
      <header>
        <h1 className="font-heading flex items-center gap-2 text-2xl font-semibold tracking-tight sm:text-[1.75rem]">
          <House className="text-primary size-6" aria-hidden="true" /> Hoje
        </h1>
        <p className="text-muted-foreground text-sm">
          {dayTitle(new Date().toISOString())} · os jogos de hoje e o que o sistema anotou em cada um.
        </p>
      </header>
      <p className="border-primary/40 bg-primary/5 rounded-xl border px-3 py-2 text-sm">
        <b>Nenhum modelo provou vantagem sobre a casa até agora.</b>{" "}
        <span className="text-muted-foreground">
          Nada aqui é recomendação: são anotações de estudo, para medir se alguma ideia funciona. Quando um estudo for
          aprovado, ele aparece em Resultados › Sinais e palpites.
        </span>
      </p>
      <HealthBanner />
      <Pending />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Suspense fallback={<Skeleton className="h-96 rounded-xl" />}>
          <TodayGames />
        </Suspense>
        <div className="flex flex-col gap-4">
          <EntriesNowCard />
          <PathToBankCard />
          <BankrollLine />
          <VerdictCard />
        </div>
      </div>
    </div>
  );
}
