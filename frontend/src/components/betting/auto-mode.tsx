"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { useState } from "react";

import { BANKROLL_KEY, useBankroll } from "@/components/kill-switch";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import type { Bankroll, ComponentState } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Modo Automático (no papel) e o estado de cada componente em operação, com o monitor de drift. */
export function AutoModeCard() {
  const client = useQueryClient();
  const bankroll = useBankroll();
  const [confirming, setConfirming] = useState(false);
  const components = useQuery({
    queryKey: ["components"],
    queryFn: () => api<ComponentState[]>("/api/betting/components"),
  });
  const toggle = useMutation({
    mutationFn: (active: boolean) =>
      api<Bankroll>("/api/betting/bankroll/auto-mode", { method: "POST", body: { active } }),
    onSuccess: (data) => {
      client.setQueryData(BANKROLL_KEY, data);
      client.invalidateQueries({ queryKey: ["notifications"] });
      setConfirming(false);
    },
  });
  const reenable = useMutation({
    mutationFn: (id: string) => api(`/api/betting/components/${id}/reenable`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["components"] }),
  });
  const on = bankroll.data?.auto_mode ?? false;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bot className="text-primary size-4" aria-hidden="true" /> Modo Automático (no papel)
        </CardTitle>
        <CardDescription>
          Ligado, aprova sozinho os <Term id="sinal">sinais</Term> pendentes, cada um pelo Agente de Risco, com o mesmo
          tamanho, os mesmos vetos e o mesmo &quot;Parar tudo&quot;. Ele não coleta odds nem gera sinais sozinho (isso
          gasta créditos e continua no seu clique) e nunca sai do papel.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <span
            className={cn(
              "rounded-full px-3 py-1 text-xs font-semibold",
              on ? "bg-accent-soft text-primary" : "border",
            )}
          >
            {on ? "Ligado" : "Desligado"}
          </span>
          {on ? (
            <Button variant="outline" className="h-11" onClick={() => toggle.mutate(false)} disabled={toggle.isPending}>
              Desligar
            </Button>
          ) : confirming ? (
            <>
              <Button className="h-11" onClick={() => toggle.mutate(true)} disabled={toggle.isPending}>
                Confirmar: ligar
              </Button>
              <Button variant="ghost" className="h-11" onClick={() => setConfirming(false)}>
                Cancelar
              </Button>
            </>
          ) : (
            <Button variant="outline" className="h-11" onClick={() => setConfirming(true)}>
              Ligar
            </Button>
          )}
        </div>
        <div className="text-sm">
          <p className="font-medium">Componentes em operação</p>
          {components.data && components.data.length === 0 && (
            <p className="text-muted-foreground">
              Nenhum componente aprovado no Avaliador: ligado ou não, o Modo Automático não tem o que aprovar. É a regra
              6.
            </p>
          )}
          <ul className="mt-1 flex flex-col gap-2">
            {components.data?.map((c) => (
              <li key={c.trial_id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-3">
                <span>
                  <strong>{c.name}</strong> ·{" "}
                  <span className={c.status === "disabled" ? "text-down" : "text-up"}>
                    {c.status === "disabled" ? "desligado pelo monitor" : "ligado"}
                  </span>
                  <span className="text-muted-foreground block text-xs">
                    {c.checked_at
                      ? `Última verificação ${formatDateTime(c.checked_at)}: ${c.bets_with_closing ?? 0} aposta(s) com fechamento` +
                        (c.mean_clv !== null ? `, CLV médio ${formatPct(c.mean_clv, 2)}` : "")
                      : "Ainda não verificado."}
                  </span>
                </span>
                {c.status === "disabled" && (
                  <Button variant="outline" className="h-11" onClick={() => reenable.mutate(c.trial_id)}>
                    Religar
                  </Button>
                )}
              </li>
            ))}
          </ul>
          <p className="text-muted-foreground mt-2 text-xs">
            Monitor de drift: uma vez por dia, olha o <Term id="clv">CLV</Term> das últimas apostas no papel de cada
            componente. Com 30 ou mais apostas com fechamento, CLV médio negativo em duas verificações seguidas desliga
            o componente, e ele só volta se você religar.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
