"use client";

import { BadgePercent } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Frequencies } from "@/components/markets/frequencies";
import { Projections, ProjectionsAbout } from "@/components/markets/projections";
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

// Redesenho de 30/11/2026: saíram "Diferenças" (lista de onde a casa paga mais) e as prévias de "Múltiplas" (bilhete
// pronto): induziam a apostar. As anotações das múltiplas seguem em Resultados.
const TABS = [
  {
    key: "projecoes",
    label: "O que esperar",
    summary: "Gols, escanteios, cartões e chutes esperados em cada jogo, e a chance de cada linha pelo modelo.",
    about: ProjectionsAbout,
  },
  {
    key: "frequencias",
    label: "Últimos jogos dos times",
    summary:
      "Em quantos dos últimos jogos de cada time a linha saiu. Com 5 a 10 jogos, a margem de erro é grande: é contexto, não estimativa.",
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
        title="Jogos da semana"
        summary="O que os dados e os modelos esperam de cada jogo. Nenhum modelo provou vantagem sobre a casa: nada aqui é recomendação."
        about={tab.about}
      />
      <div className="flex gap-1 overflow-x-auto border-b" role="tablist" aria-label="Jogos da semana">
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
      {tab.key === "projecoes" && <Projections />}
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
