"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { OctagonX, Play } from "lucide-react";
import { useState } from "react";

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
export function KillSwitch() {
  const client = useQueryClient();
  const bankroll = useBankroll();
  const [confirming, setConfirming] = useState(false);
  const toggle = useMutation({
    mutationFn: (active: boolean) =>
      api<Bankroll>("/api/betting/bankroll/kill-switch", { method: "POST", body: { active } }),
    onSuccess: (data) => {
      client.setQueryData(BANKROLL_KEY, data);
      client.invalidateQueries({ queryKey: ["signals"] });
      setConfirming(false);
    },
  });

  if (!bankroll.data) return null;
  if (!bankroll.data.kill_switch) {
    return (
      <Button
        variant="destructive"
        className="h-11"
        onClick={() => toggle.mutate(true)}
        disabled={toggle.isPending}
        title="Para todas as apostas no papel na hora"
      >
        <OctagonX aria-hidden="true" /> Parar tudo
      </Button>
    );
  }
  return (
    <div className="flex items-center gap-2" role="status">
      <span className="bg-down/15 text-down rounded-full px-3 py-1 text-xs font-semibold">Tudo parado</span>
      {confirming ? (
        <>
          <Button variant="outline" className="h-11" onClick={() => toggle.mutate(false)} disabled={toggle.isPending}>
            Confirmar retomada
          </Button>
          <Button variant="ghost" className="h-11" onClick={() => setConfirming(false)}>
            Cancelar
          </Button>
        </>
      ) : (
        <Button variant="outline" className="h-11" onClick={() => setConfirming(true)}>
          <Play aria-hidden="true" /> Retomar
        </Button>
      )}
    </div>
  );
}
