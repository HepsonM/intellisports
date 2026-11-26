"use client";

import { ArrowLeft, Bell } from "lucide-react";
import Link from "next/link";

import { RulesCard } from "@/components/live/rules";
import { PageHeader } from "@/components/patterns/page-header";

export default function RulesPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Bell}
        title="Regras de alerta"
        summary="Cada regra avisa quando um jogo bate as condições e mede, contra a odd do momento, o que teria rendido."
        actions={
          <Link
            href="/ao-vivo"
            className="hover:bg-muted inline-flex h-10 items-center gap-2 rounded-lg border px-3 text-sm font-medium"
          >
            <ArrowLeft className="size-4" aria-hidden="true" /> Ao vivo
          </Link>
        }
        about={
          <>
            Registrar uma regra é um pré-registro: ela soma 1 no N de tentativas e não pode ser editada, só desligada. O
            alerta é um aviso para olhar o jogo e vira uma entrada simulada no Diário; não registra aposta e não passa
            pelo Agente de Risco.
          </>
        }
      />
      <RulesCard />
    </div>
  );
}
