"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, RefreshCw } from "lucide-react";
import { useState } from "react";

import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime } from "@/lib/api";
import { LEAGUE_NAMES, LEAGUE_ORDER } from "@/lib/football";
import type { Fixture, FixturesResponse, FixtureStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const TZ = "America/Sao_Paulo";
const DAYS = 3;

const STATUS_LABELS: Record<FixtureStatus, string> = {
  scheduled: "",
  live: "Ao vivo",
  finished: "Encerrado",
  postponed: "Adiado",
  cancelled: "Cancelado",
};

const dayKey = (iso: string) => new Date(iso).toLocaleDateString("en-CA", { timeZone: TZ });
const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: TZ });

function dayTitle(key: string, today: string, tomorrow: string) {
  const label = new Date(`${key}T12:00:00Z`).toLocaleDateString("pt-BR", {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  });
  if (key === today) return `Hoje, ${label}`;
  if (key === tomorrow) return `Amanhã, ${label}`;
  return label.charAt(0).toUpperCase() + label.slice(1);
}

function FixtureRow({ fixture }: { fixture: Fixture }) {
  const hasScore = fixture.home_goals !== null && fixture.away_goals !== null;
  const status = STATUS_LABELS[fixture.status];
  return (
    <li className="grid grid-cols-[3.5rem_1fr_auto] items-center gap-3 py-2">
      <span className="text-muted-foreground text-sm tabular-nums">{time(fixture.kickoff_utc)}</span>
      <span className="min-w-0 text-sm">
        <span className="font-medium">{fixture.home}</span>
        <span className="text-muted-foreground"> × </span>
        <span className="font-medium">{fixture.away}</span>
      </span>
      <span className="flex items-center gap-2 text-sm">
        {hasScore && (
          <span className="font-semibold tabular-nums">
            {fixture.home_goals}–{fixture.away_goals}
          </span>
        )}
        {status && (
          <span
            className={cn(
              "rounded-full px-2 py-0.5 text-xs font-semibold",
              fixture.status === "live" ? "bg-accent-soft text-primary" : "text-muted-foreground border",
            )}
          >
            {status}
          </span>
        )}
      </span>
    </li>
  );
}

export function FixturesCard() {
  const client = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["fixtures", DAYS],
    queryFn: () => api<FixturesResponse>(`/api/fixtures?days=${DAYS}`),
    refetchInterval: 5 * 60 * 1000,
  });
  const sync = useMutation({
    mutationFn: () => api<{ league: string; unmatched_teams: string[] }[]>("/api/fixtures/sync", { method: "POST" }),
    onSuccess: (result) => {
      const unmatched = result.flatMap((r) => r.unmatched_teams);
      setNotice(
        unmatched.length
          ? `Calendário atualizado. Times sem correspondência no histórico: ${unmatched.join(", ")}.`
          : "Calendário atualizado.",
      );
      client.invalidateQueries({ queryKey: ["fixtures"] });
    },
    onError: (error) => setNotice(error.message),
  });

  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else if (query.data.fixtures.length === 0)
    body = (
      <EmptyState title={`Nenhum jogo das 5 ligas nos próximos ${DAYS} dias`}>
        {query.data.last_sync_at
          ? "Pode ser pausa para seleções. Atualize o calendário se achar que falta algo."
          : "O calendário ainda não foi baixado. Use o botão Atualizar calendário."}
      </EmptyState>
    );
  else {
    // A janela da API começa à meia-noite de hoje em Brasília.
    const start = new Date(query.data.window_start);
    const today = dayKey(start.toISOString());
    const tomorrow = dayKey(new Date(start.getTime() + 86_400_000).toISOString());
    const days = new Map<string, Fixture[]>();
    for (const f of query.data.fixtures)
      days.set(dayKey(f.kickoff_utc), [...(days.get(dayKey(f.kickoff_utc)) ?? []), f]);
    body = (
      <div className="flex flex-col gap-5">
        {[...days.entries()].map(([key, fixtures]) => (
          <section key={key} aria-label={dayTitle(key, today, tomorrow)}>
            <h3 className="font-heading mb-2 font-semibold">{dayTitle(key, today, tomorrow)}</h3>
            <div className="flex flex-col gap-3">
              {LEAGUE_ORDER.map((league) => {
                const items = fixtures.filter((f) => f.league === league);
                if (!items.length) return null;
                return (
                  <div key={league}>
                    <p className="text-primary text-xs font-semibold tracking-wide uppercase">
                      {LEAGUE_NAMES[league]}
                      {items[0].matchday ? ` · rodada ${items[0].matchday}` : ""}
                    </p>
                    <ul className="divide-y">
                      {items.map((f) => (
                        <FixtureRow key={f.id} fixture={f} />
                      ))}
                    </ul>
                  </div>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <CalendarDays className="text-primary size-4" aria-hidden="true" /> Jogos de hoje e dos próximos dias
        </CardTitle>
        <CardDescription>
          Horários de Brasília. Calendário do football-data.org
          {query.data?.last_sync_at ? `, atualizado em ${formatDateTime(query.data.last_sync_at)}` : ""}. O placar chega
          com atraso no plano grátis. As odds atuais ficam em Sinais e apostas.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="outline" className="h-11" onClick={() => sync.mutate()} disabled={sync.isPending}>
            <RefreshCw className={cn(sync.isPending && "animate-spin")} aria-hidden="true" />
            {sync.isPending ? "Atualizando..." : "Atualizar calendário"}
          </Button>
          {notice && (
            <p role="status" className="text-muted-foreground text-sm">
              {notice}
            </p>
          )}
        </div>
        {body}
      </CardContent>
    </Card>
  );
}
