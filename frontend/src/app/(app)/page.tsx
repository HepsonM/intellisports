"use client";

import { useQuery } from "@tanstack/react-query";
import { Database, LineChart, Wallet } from "lucide-react";
import Link from "next/link";

import { FixturesCard } from "@/components/fixtures-card";
import { StatusStrip } from "@/components/status-strip";
import { useBankroll } from "@/components/kill-switch";
import { ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { api, formatBrl } from "@/lib/api";
import type { Connection, Onboarding } from "@/lib/types";

function OnboardingCard() {
  const query = useQuery({ queryKey: ["onboarding"], queryFn: () => api<Onboarding>("/api/onboarding") });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const done = query.data.steps.filter((s) => s.completed).length;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Começando do zero</CardTitle>
        <CardDescription>
          {done} de {query.data.steps.length} passos concluídos.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <Progress value={query.data.progress_pct} aria-label={`Progresso: ${query.data.progress_pct}%`} />
        <Link href="/onboarding" className="text-primary text-sm font-medium underline underline-offset-4">
          Continuar o onboarding
        </Link>
      </CardContent>
    </Card>
  );
}

function SourcesCard() {
  const query = useQuery({ queryKey: ["connections"], queryFn: () => api<Connection[]>("/api/connections") });
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const data = query.data.filter((c) => c.provider !== "anthropic");
  const connected = data.filter((c) => c.status === "connected").length;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Database className="text-primary size-4" aria-hidden="true" /> Fontes de dados
        </CardTitle>
        <CardDescription>
          {connected} de {data.length} conectadas e testadas.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Link href="/configuracoes/conexoes" className="text-primary text-sm font-medium underline underline-offset-4">
          Gerenciar conexões
        </Link>
      </CardContent>
    </Card>
  );
}

function BankrollCard() {
  const query = useBankroll();
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const b = query.data;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Wallet className="text-primary size-4" aria-hidden="true" /> <Term id="banca-ficticia">Banca fictícia</Term>
        </CardTitle>
        <CardDescription>
          {b.can_bet ? "Agente de Risco liberado." : "Agente de Risco bloqueando apostas novas."} {b.open_bets}{" "}
          aposta(s) aberta(s), {b.settled_bets} liquidada(s).
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <p className="font-heading text-3xl font-semibold tabular-nums">{formatBrl(b.balance)}</p>
        <p className="text-muted-foreground text-sm">
          Inicial {formatBrl(b.initial)} · lucro {formatBrl(b.profit)}
        </p>
        <Link href="/banca" className="text-primary text-sm font-medium underline underline-offset-4">
          Abrir a banca
        </Link>
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-heading text-2xl font-semibold">Painel</h1>
        <p className="text-muted-foreground">
          Jogos do dia, probabilidades do modelo contra o mercado e a <Term id="banca-ficticia">banca fictícia</Term>.
          As áreas aparecem à medida que as fases ficam prontas.
        </p>
      </div>
      <StatusStrip />
      <div className="grid gap-4 md:grid-cols-2">
        <OnboardingCard />
        <SourcesCard />
      </div>
      <FixturesCard />
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <LineChart className="text-primary size-4" aria-hidden="true" /> Modelo × mercado
            </CardTitle>
          </CardHeader>
          <CardContent className="text-muted-foreground flex flex-col gap-2 text-sm">
            <p>
              <strong className="text-foreground">Até agora, nenhum valor.</strong> Elo e Dixon-Coles erram mais que a{" "}
              <Term id="odd-fechamento">odd de fechamento</Term> sem <Term id="margem">margem</Term>; o contexto da
              tabela não se repetiu fora da amostra; e o meta-modelo (mercado + modelos) empatou com o mercado de sexta,
              com CLV negativo onde apostou. Por isso não há sinais: o que não prova valor fica desligado.
            </p>
            <Link href="/avaliacao" className="text-primary font-medium underline underline-offset-4">
              Ver os testes na Avaliação
            </Link>
          </CardContent>
        </Card>
        <BankrollCard />
      </div>
    </div>
  );
}
