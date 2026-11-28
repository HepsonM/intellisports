"use client";

import { BadgePercent } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Frequencies } from "@/components/markets/frequencies";
import { MultiplesBoard, MultiplesBoardAbout } from "@/components/markets/multiples-board";
import { Projections, ProjectionsAbout } from "@/components/markets/projections";
import { ValueBoard, ValueBoardAbout } from "@/components/markets/value-board";
import { PageHeader } from "@/components/patterns/page-header";
import { LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { cn } from "@/lib/utils";

const FREQUENCIES_ABOUT = (
  <>
    Em quantos dos últimos jogos de cada time o mercado saiu: os 10 últimos em casa do mandante e os 10 últimos fora do
    visitante. Embaixo, a odd &quot;justa&quot; pela frequência e, quando há foto de odds, o mercado sem{" "}
    <Term id="margem">margem</Term>.
  </>
);

const TABS = [
  {
    key: "diferencas",
    label: "Diferenças",
    summary: "Onde o modelo passa da casa sem margem, em todos os jogos da semana.",
    about: ValueBoardAbout,
  },
  {
    key: "projecoes",
    label: "Projeções",
    summary: "Projeção do modelo × preço da casa, mercado a mercado, com o histórico dos times.",
    about: ProjectionsAbout,
  },
  {
    key: "multiplas",
    label: "Múltiplas",
    summary: "Múltiplas de 2 ou 3 jogos próximos que pagam acima da odd justa do modelo.",
    about: MultiplesBoardAbout,
  },
  {
    key: "frequencias",
    label: "Frequências",
    summary: "Quantas vezes cada mercado saiu nos últimos jogos de cada time.",
    about: FREQUENCIES_ABOUT,
  },
] as const;

function MarketsPage() {
  const router = useRouter();
  const params = useSearchParams();
  const tab = TABS.find((t) => t.key === params.get("aba")) ?? TABS[0];
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={BadgePercent}
        title="Mercados"
        summary="O que os modelos veem nos próximos jogos: opinião do modelo hoje, não prova (a prova fica em Provas)."
        about={tab.about}
      />
      <div className="flex gap-1 overflow-x-auto border-b" role="tablist" aria-label="Mercados">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab.key === t.key}
            onClick={() => router.replace(`/mercados?aba=${t.key}`, { scroll: false })}
            className={cn(
              "-mb-px shrink-0 border-b-2 px-3 py-2 text-sm",
              tab.key === t.key ? "border-primary font-semibold" : "text-muted-foreground border-transparent",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      <p className="text-muted-foreground -mt-2 text-xs">{tab.summary}</p>
      {tab.key === "diferencas" && <ValueBoard />}
      {tab.key === "projecoes" && <Projections />}
      {tab.key === "multiplas" && <MultiplesBoard />}
      {tab.key === "frequencias" && <Frequencies />}
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<LoadingState />}>
      <MarketsPage />
    </Suspense>
  );
}
