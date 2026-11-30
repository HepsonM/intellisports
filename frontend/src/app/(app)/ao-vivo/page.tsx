"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bell, Radio, Square } from "lucide-react";
import { Suspense, useState } from "react";

import { Dialog } from "@base-ui/react/dialog";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { LiveBoard } from "@/components/live/live-board";
import { MatchPanel } from "@/components/live/match-panel";
import { PageHeader } from "@/components/patterns/page-header";
import { Skeleton } from "@/components/ui/skeleton";

import { toast } from "sonner";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime } from "@/lib/api";
import { LEAGUE_NAMES } from "@/lib/football";
import type { LiveBoard as LiveBoardData, LiveOverview } from "@/lib/types";
import { useMediaQuery } from "@/lib/use-media-query";

function LivePageContent() {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const overview = useQuery({
    queryKey: ["live-overview"],
    queryFn: () => api<LiveOverview>("/api/live"),
    refetchInterval: 30_000,
  });
  const start = useMutation({
    mutationFn: (matchId: number) => api("/api/live/tracks", { method: "POST", body: { match_id: matchId } }),
    onSuccess: () => {
      toast.success("Acompanhamento iniciado");
      client.invalidateQueries({ queryKey: ["live-overview"] });
    },
    onError: (e) => setError(e.message),
  });
  const stop = useMutation({
    mutationFn: (trackId: number) => api(`/api/live/tracks/${trackId}/stop`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["live-overview"] }),
  });
  const board = useQuery({
    queryKey: ["live-board"],
    queryFn: () => api<LiveBoardData>("/api/live/board"),
    refetchInterval: 30_000,
    placeholderData: keepPreviousData,
  });
  const router = useRouter();
  const params = useSearchParams();
  const wide = useMediaQuery("(min-width: 1280px)");
  const param = params.get("jogo");
  const chosen = param !== null && /^\d+$/.test(param) ? Number(param) : null;
  const data = overview.data;
  const apiTracks = data?.tracks.filter((t) => t.source === "api_football") ?? [];
  const current = apiTracks.find((t) => t.status === "active") ?? apiTracks[0];
  const firstLive = board.data?.rows.find((r) => r.status === "live");
  // Tela larga: lista e jogo lado a lado (sem escolha, abre o primeiro ao vivo). Celular e tablet: o jogo abre num
  // painel em tela cheia só quando escolhido.
  // O acompanhamento antigo (um jogo por vez) só conta se o jogo estiver mesmo ao vivo no quadro: em 29/11 um
  // acompanhamento esquecido como ativo fazia a tela abrir um jogo de ontem ao lado da lista de hoje.
  const trackedLive = board.data?.rows.find((r) => r.status === "live" && r.match_id === current?.match_id);
  const shown =
    chosen ??
    (wide ? ((current?.status === "active" ? trackedLive?.match_id : null) ?? firstLive?.match_id ?? null) : null);
  // Plano grátis: jogos sem coleta automática ainda precisam do botão "Acompanhar" (um por vez).
  const manual = data?.matches.filter((m) => !m.auto_source) ?? [];
  const select = (matchId: number) => router.replace(`/ao-vivo?jogo=${matchId}`, { scroll: false });
  const close = () => router.replace("/ao-vivo", { scroll: false });

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Radio}
        title="Ao vivo"
        summary="Todos os jogos de 11 competições, uma foto por minuto, com xG. Clique num jogo para ver os detalhes."
        actions={
          <Link
            href="/ao-vivo/regras"
            className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-xs"
          >
            <Bell className="size-3.5" aria-hidden="true" /> Regras de alerta (arquivo)
          </Link>
        }
        about={
          <>
            Coletado sozinho pela API-Football Pro (cerca de 1 minuto de atraso). Premier League e Bundesliga também têm
            a Sportmonks grátis, com dados por jogador. A pressão é um índice próprio, ainda em teste (protocolos v1 e
            v2): descreve o jogo, não é sinal de aposta.
          </>
        }
      />
      <div className="grid gap-4 xl:grid-cols-[minmax(380px,520px)_minmax(0,1fr)] xl:items-start">
        <Card className="xl:sticky xl:top-[6.5rem] xl:max-h-[calc(100dvh-8rem)] xl:overflow-y-auto">
          <CardHeader>
            <CardTitle>Jogos agora</CardTitle>
            <CardDescription>Atualiza sozinho a cada 30 segundos.</CardDescription>
          </CardHeader>
          <CardContent>
            {board.isPending && (
              <div className="flex flex-col gap-2">
                {Array.from({ length: 6 }).map((_, i) => (
                  <Skeleton key={i} className="h-14 w-full" />
                ))}
              </div>
            )}
            {board.isError && <ErrorState message={board.error.message} onRetry={() => board.refetch()} />}
            {board.data && <LiveBoard data={board.data} selected={shown} onSelect={select} />}
          </CardContent>
        </Card>
        {wide && (
          <section aria-label="Jogo escolhido" className="min-w-0">
            {shown !== null ? (
              <MatchPanel key={shown} matchId={shown} />
            ) : (
              <EmptyState icon={Radio} title="Nenhum jogo escolhido">
                Escolha um jogo na lista para ver placar, pressão, estatísticas, eventos e escalação.
              </EmptyState>
            )}
          </section>
        )}
      </div>
      {!wide && (
        <Dialog.Root open={shown !== null} onOpenChange={(open) => !open && close()}>
          <Dialog.Portal>
            <Dialog.Popup className="bg-background fixed inset-0 z-50 overflow-y-auto transition-[opacity,translate] data-[ending-style]:translate-y-4 data-[ending-style]:opacity-0 data-[starting-style]:translate-y-4 data-[starting-style]:opacity-0">
              <div className="bg-rail/95 sticky top-0 z-20 flex h-14 items-center gap-2 border-b px-3 backdrop-blur">
                <Dialog.Close
                  aria-label="Voltar para a lista de jogos"
                  className="hover:bg-muted inline-flex size-10 items-center justify-center rounded-full"
                >
                  <ArrowLeft className="size-5" aria-hidden="true" />
                </Dialog.Close>
                <Dialog.Title className="text-sm font-medium">Jogo</Dialog.Title>
              </div>
              <div className="mx-auto max-w-3xl p-3 pb-10">
                {shown !== null && <MatchPanel key={shown} matchId={shown} />}
              </div>
            </Dialog.Popup>
          </Dialog.Portal>
        </Dialog.Root>
      )}
      {(manual.length > 0 || current?.status === "active") && (
        <Card>
          <CardHeader>
            <CardTitle>Acompanhar um jogo (plano grátis)</CardTitle>
            <CardDescription>
              {data?.quota_remaining !== null && data?.quota_remaining !== undefined
                ? `Requisições restantes hoje na API-Football: ${data.quota_remaining} (zera às 21:00 de Brasília). Um jogo inteiro gasta ~60.`
                : "O saldo de requisições aparece depois da primeira coleta."}{" "}
              Status e placar da lista vêm do calendário; atualize-o no Painel se faltar algum jogo.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {overview.isPending && <LoadingState />}
            {overview.isError && <ErrorState message={overview.error.message} onRetry={() => overview.refetch()} />}
            {error && (
              <p role="alert" className="text-down text-sm">
                {error}
              </p>
            )}
            {data && data.matches.length === 0 && (
              <EmptyState title="Nenhum jogo das 5 ligas em andamento agora">
                Dá para acompanhar a partir de 15 minutos antes do apito.
              </EmptyState>
            )}
            {data && data.matches.length > 0 && (
              <ul className="divide-y">
                {manual.map((m) => (
                  <li key={m.match_id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                    <span>
                      <span className="text-muted-foreground mr-2 text-xs">{LEAGUE_NAMES[m.league]}</span>
                      <strong>{m.home}</strong> {m.home_goals ?? ""} × {m.away_goals ?? ""} <strong>{m.away}</strong>
                      <span className="text-muted-foreground ml-2 text-xs">
                        {m.status === "live" ? "ao vivo" : `começa ${formatDateTime(m.kickoff_utc)}`}
                      </span>
                    </span>
                    {m.auto_source ? (
                      <Button
                        variant={shown === m.match_id ? "default" : "outline"}
                        className="h-11"
                        onClick={() => select(m.match_id)}
                      >
                        Ver (automático)
                      </Button>
                    ) : m.tracked ? (
                      <Button variant="ghost" className="h-11" onClick={() => select(m.match_id)}>
                        Acompanhando · ver
                      </Button>
                    ) : (
                      <Button
                        variant="outline"
                        className="h-11"
                        disabled={start.isPending}
                        onClick={() => {
                          setError(null);
                          start.mutate(m.match_id);
                        }}
                      >
                        Acompanhar
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {current && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-3 text-sm">
                <span>
                  {current.status === "active" ? "Acompanhando" : "Último acompanhamento"}:{" "}
                  <strong>
                    {current.home} × {current.away}
                  </strong>{" "}
                  · {current.polls} foto(s)
                  {current.last_polled_at ? ` · última ${formatDateTime(current.last_polled_at)}` : ""}
                  {current.status === "finished" && " · terminou"}
                  {current.error_message && <span className="text-down block text-xs">{current.error_message}</span>}
                </span>
                {current.status === "active" && (
                  <Button
                    variant="outline"
                    className="h-11"
                    onClick={() => stop.mutate(current.id)}
                    disabled={stop.isPending}
                  >
                    <Square aria-hidden="true" /> Parar
                  </Button>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function LivePage() {
  // useSearchParams pede um Suspense em volta (o jogo aberto fica na URL).
  return (
    <Suspense fallback={<LoadingState />}>
      <LivePageContent />
    </Suspense>
  );
}
