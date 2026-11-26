"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ShieldHalf } from "lucide-react";

import { PageHeader } from "@/components/patterns/page-header";
import { HelpChannels } from "@/components/help-channels";
import { ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, formatDateTime } from "@/lib/api";
import type { Pause } from "@/lib/types";

function PauseCard() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["pause"], queryFn: () => api<Pause>("/api/responsible/pause") });
  const [days, setDays] = useState("7");
  const [confirming, setConfirming] = useState(false);
  const pause = useMutation({
    mutationFn: () => api<Pause>("/api/responsible/pause", { method: "POST", body: { days: Number(days) } }),
    onSuccess: (data) => {
      setConfirming(false);
      queryClient.setQueryData(["pause"], data);
    },
  });

  const n = Number(days);
  const valid = Number.isInteger(n) && query.data !== undefined && n >= query.data.min_days && n <= query.data.max_days;

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <Term id="pausa-voluntaria">Pausa voluntária</Term>
        </CardTitle>
        <CardDescription>
          Trava o registro de apostas, mesmo no papel, pelo número de dias que você escolher. A pausa pode ser
          estendida, mas <strong>não pode ser encurtada nem cancelada</strong> antes do prazo: é assim que ela protege
          uma decisão tomada com a cabeça fria.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {query.isPending && <LoadingState />}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {query.data?.paused && query.data.paused_until && (
          <p>
            Pausa ativa até <strong>{formatDateTime(query.data.paused_until)}</strong> (horário de Brasília).
          </p>
        )}
        {query.data && (
          <form
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (confirming) pause.mutate();
              else setConfirming(true);
            }}
          >
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="pause-days">
                {query.data.paused ? "Estender a pausa para (dias a partir de agora)" : "Dias de pausa"}
              </Label>
              <Input
                id="pause-days"
                inputMode="numeric"
                className="h-11 max-w-32"
                value={days}
                onChange={(e) => {
                  setDays(e.target.value.trim());
                  setConfirming(false);
                }}
              />
              <p className="text-muted-foreground text-sm">
                De {query.data.min_days} a {query.data.max_days} dias.
              </p>
            </div>
            {confirming && (
              <p role="alert" className="text-sm">
                Confirma? Até o fim do prazo não será possível desfazer.
              </p>
            )}
            {pause.isError && <ErrorState message={pause.error.message} />}
            <div className="flex gap-2">
              <Button type="submit" className="h-11 px-5" disabled={!valid || pause.isPending}>
                {confirming ? "Sim, pausar" : "Pausar"}
              </Button>
              {confirming && (
                <Button type="button" variant="outline" className="h-11" onClick={() => setConfirming(false)}>
                  Cancelar
                </Button>
              )}
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}

export default function ResponsiblePage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={ShieldHalf}
        title="Jogo responsável"
        summary="Onde pedir ajuda, pausa voluntária e as regras fixas do sistema."
        about={
          <>
            Este é um laboratório de estudo com banca fictícia. Mesmo sem dinheiro, ele treina hábitos: por isso as
            regras abaixo valem desde o primeiro dia.
          </>
        }
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Onde pedir ajuda</CardTitle>
            <CardDescription>Se apostar deixou de ser estudo ou diversão, procure apoio. É gratuito.</CardDescription>
          </CardHeader>
          <CardContent>
            <HelpChannels />
          </CardContent>
        </Card>
        <PauseCard />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Regras fixas do sistema</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="text-muted-foreground flex list-disc flex-col gap-1.5 pl-5">
            <li>Somente banca fictícia. Não existe integração com casas de apostas.</li>
            <li>
              Proibido <Term id="martingale">martingale</Term>, &quot;recuperar perdas&quot; ou aumentar a aposta depois
              de perder.
            </li>
            <li>Pausa obrigatória depois de atingir o limite de perda do dia (a partir da Fase 5).</li>
            <li>
              Nada de sequências de vitórias, rankings, &quot;dica quente&quot; ou contagem regressiva para o jogo.
            </li>
            <li>Sem links, logos ou códigos de afiliado de casas de apostas.</li>
            <li>Resultado sempre mostrado ao lado da margem paga às casas no período.</li>
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
