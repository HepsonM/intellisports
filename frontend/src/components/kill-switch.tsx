"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { OctagonX, Play } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Bankroll } from "@/lib/types";

export const BANKROLL_KEY = ["bankroll"] as const;

export function useBankroll() {
  return useQuery({
    queryKey: BANKROLL_KEY,
    queryFn: () => api<Bankroll>("/api/betting/bankroll"),
    refetchInterval: 60_000,
  });
}

/**
 * "Parar tudo" (kill switch), sempre visível no topo. Parar é um clique; retomar pede confirmação,
 * porque parar deve ser fácil e voltar, deliberado.
 */
export function KillSwitch({ compact = false }: { compact?: boolean }) {
  const client = useQueryClient();
  const bankroll = useBankroll();
  const [confirming, setConfirming] = useState(false);
  const toggle = useMutation({
    mutationFn: (active: boolean) =>
      api<Bankroll>("/api/betting/bankroll/kill-switch", { method: "POST", body: { active } }),
    onSuccess: (data) => {
      client.setQueryData(BANKROLL_KEY, data);
      if (data.kill_switch) toast.warning("Tudo parado", { description: "Nenhuma aposta no papel até você retomar." });
      else toast.success("Retomado", { description: "As apostas no papel voltam a passar pelo Agente de Risco." });
      client.invalidateQueries({ queryKey: ["signals"] });
      setConfirming(false);
    },
    onError: (e) => toast.error('Não foi possível mudar o "Parar tudo"', { description: e.message }),
  });

  // Regra 4: o botão nunca some. Sem o estado da banca (carregando ou falha da API), parar continua possível:
  // o pedido de parar não depende do estado anterior.
  if (!bankroll.data?.kill_switch) {
    const unknown = !bankroll.data;
    return (
      <Button
        variant="destructive"
        className={compact ? "h-9 px-3" : "h-11"}
        aria-label="Parar tudo: para todas as apostas no papel na hora"
        onClick={() => toggle.mutate(true)}
        disabled={toggle.isPending}
        title={
          unknown
            ? "Estado da banca ainda desconhecido; parar funciona mesmo assim"
            : "Para todas as apostas no papel na hora"
        }
      >
        <OctagonX aria-hidden="true" />
        {compact ? (
          <>
            <span className="sm:hidden">Parar</span>
            <span className="hidden sm:inline">Parar tudo</span>
          </>
        ) : (
          "Parar tudo"
        )}
        {unknown && <span className="size-1.5 rounded-full bg-current opacity-60" aria-label="estado desconhecido" />}
      </Button>
    );
  }
  return (
    <div className="flex items-center gap-2" role="status">
      <span className="bg-down/15 text-down rounded-full px-3 py-1 text-xs font-semibold whitespace-nowrap">
        Tudo parado
      </span>
      {confirming ? (
        <>
          <Button
            variant="outline"
            className={compact ? "h-9" : "h-11"}
            onClick={() => toggle.mutate(false)}
            disabled={toggle.isPending}
          >
            Confirmar retomada
          </Button>
          <Button variant="ghost" className={compact ? "h-9" : "h-11"} onClick={() => setConfirming(false)}>
            Cancelar
          </Button>
        </>
      ) : (
        <Button variant="outline" className={compact ? "h-9" : "h-11"} onClick={() => setConfirming(true)}>
          <Play aria-hidden="true" /> Retomar
        </Button>
      )}
    </div>
  );
}
