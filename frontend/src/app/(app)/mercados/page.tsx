"use client";

import { BadgePercent } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { LoadingState } from "@/components/states";
import { WeekBoard } from "@/components/week/week-board";

// Redesenho de 02/12/2026 (opção B): uma prévia da semana em passos, sem odds nem "acima da folga" (a lista mostrava o
// modelo sem a calibração e destacava diferenças exageradas). As abas antigas ("O que esperar" e "Últimos jogos dos
// times") viraram as colunas e o "saiu em X de 10" de cada jogo; o detalhe de um jogo é o Pré-jogo da página dele.
function MarketsPage() {
  const params = useSearchParams();
  const router = useRouter();
  const id = params.get("id");
  useEffect(() => {
    // Endereço antigo do detalhe (/mercados?id=&m=): agora é o Pré-jogo da página do jogo.
    if (id) router.replace(`/jogo?id=${id}&aba=pre${params.get("m") ? `&m=${params.get("m")}` : ""}`);
  }, [id, params, router]);
  if (id) return <LoadingState />;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={BadgePercent}
        title="Jogos da semana"
        summary="Os jogos dos próximos 7 dias lado a lado: o que se espera de cada um e o contexto, para escolher qual abrir."
        about={
          <>
            Escolha o dia e a competição. Cada jogo mostra gols, cartões, escanteios e chutes no gol esperados contra a
            média da liga, o árbitro com os cartões por jogo dele, o que cada time ainda disputa, os dias de descanso e
            se a escalação saiu. Tudo do nosso banco, sem gastar requisição, e sem odds: o preço da casa fica no
            Pré-jogo de cada jogo. Nenhum modelo provou vantagem sobre a casa: nada aqui é recomendação.
          </>
        }
      />
      <WeekBoard />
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
