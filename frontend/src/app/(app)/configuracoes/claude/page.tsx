"use client";

import { Sparkles } from "lucide-react";

import { UsageCard } from "@/components/claude/usage-card";
import { PageHeader } from "@/components/patterns/page-header";

/** Custo e modelos do Claude (saiu da tela Notícias em 03/12/2026: é configuração do sistema). */
export default function ClaudeSettingsPage() {
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <PageHeader
        icon={Sparkles}
        title="Claude: custo e modelos"
        summary="Orçamento do mês, quanto já foi gasto e o modelo de cada uso (Notícias e Professor)."
        about={
          <>
            Cada chamada ao Claude é recusada antes de ir à API se o pior caso não couber no orçamento do mês. O Claude
            só organiza fatos e explica: nunca calcula probabilidade nem escolhe aposta.
          </>
        }
      />
      <UsageCard />
    </div>
  );
}
