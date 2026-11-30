"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { studyEta } from "@/components/home/side-cards";
import { useBankroll } from "@/components/kill-switch";
import type { ProtocolProgress } from "@/components/protocols-card";
import { api, formatBrl } from "@/lib/api";
import type { SignalsView } from "@/lib/types";

type Studies = { trials_in_n: number; studies: ProtocolProgress[] };

const day = (d: Date) =>
  d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", timeZone: "America/Sao_Paulo" });

/** Uma linha no topo da Hoje: nenhum modelo provou vantagem, a banca e por que está parada, e o próximo resultado. */
export function StatusStrip() {
  const bank = useBankroll();
  const studies = useQuery({
    queryKey: ["observation", "studies"],
    queryFn: () => api<Studies>("/api/observation/studies"),
    refetchInterval: 300_000,
  });
  const signals = useQuery({ queryKey: ["signals"], queryFn: () => api<SignalsView>("/api/betting/signals") });
  const list = (studies.data?.studies ?? []).filter((s) => s.key !== "observation");
  const approved = signals.data?.components.length ?? 0;
  const next = list
    .filter((s) => !s.ready)
    .map((s) => ({ s, ...studyEta(s) }))
    .filter((x) => x.eta)
    .sort((a, b) => (a.eta as Date).getTime() - (b.eta as Date).getTime())[0];
  return (
    <p className="border-primary/40 bg-primary/5 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-xl border px-3 py-2 text-sm">
      <b>Nenhum modelo provou vantagem sobre a casa.</b>
      <span className="text-muted-foreground">Nada aqui é recomendação.</span>
      <span className="text-muted-foreground">·</span>
      <Link href="/banca" className="hover:underline">
        Banca fictícia {bank.data ? formatBrl(bank.data.balance) : "…"}
        {approved === 0 ? ", parada" : ""}
      </Link>
      {studies.data && (
        <Link href="/estudos" className="text-muted-foreground hover:underline">
          ({approved} de {list.length} estudos aprovados
          {next ? `; próximo resultado: ${next.s.name}, ~${day(next.eta as Date)}` : ""})
        </Link>
      )}
    </p>
  );
}
