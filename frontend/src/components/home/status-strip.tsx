"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { useBankroll } from "@/components/kill-switch";
import { api, formatBrl } from "@/lib/api";
import type { SignalsView } from "@/lib/types";

/** Uma linha curta no topo da Hoje: nenhum modelo provou vantagem e a banca fictícia (parada sem modelo aprovado).
 * O andamento e as datas dos estudos ficam em Estudos. */
export function StatusStrip() {
  const bank = useBankroll();
  const signals = useQuery({ queryKey: ["signals"], queryFn: () => api<SignalsView>("/api/betting/signals") });
  const approved = signals.data?.components.length ?? 0;
  return (
    <p className="border-primary/40 bg-primary/5 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-xl border px-3 py-2 text-sm">
      <b>Nenhum modelo provou vantagem sobre a casa.</b>
      <span className="text-muted-foreground">Nada aqui é recomendação.</span>
      <span className="text-muted-foreground">·</span>
      <Link href="/banca" className="hover:underline">
        Banca fictícia {bank.data ? formatBrl(bank.data.balance) : "…"}
        {approved === 0 ? ", parada" : ""} ›
      </Link>
      <span className="text-muted-foreground">·</span>
      <Link href="/estudos" className="hover:underline">
        Estudos ›
      </Link>
    </p>
  );
}
