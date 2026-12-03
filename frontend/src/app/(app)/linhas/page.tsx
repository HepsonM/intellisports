"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { LoadingState } from "@/components/states";

/** Tela antiga: o detalhe de um jogo é o Pré-jogo da página dele; a lista virou Jogos da semana (02/12/2026).
 * Redireciona no navegador, dentro de um Suspense: ler os parâmetros no servidor fora dele quebra o build (Next 16). */
function Go() {
  const params = useSearchParams();
  const router = useRouter();
  useEffect(() => {
    const id = params.get("id");
    const market = params.get("m");
    router.replace(id ? `/jogo?id=${id}&aba=pre${market ? `&m=${market}` : ""}` : "/mercados");
  }, [params, router]);
  return <LoadingState />;
}

export default function Page() {
  return (
    <Suspense fallback={<LoadingState />}>
      <Go />
    </Suspense>
  );
}
