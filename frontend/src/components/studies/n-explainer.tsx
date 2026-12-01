"use client";

import { useState } from "react";

import type { StudiesView } from "@/lib/studies";

/** "Já testamos N ideias", com a explicação em leigo e de onde vem o número (sem esconder o rigor). */
export function NExplainer({ n, breakdown }: { n: number; breakdown: StudiesView["breakdown"] }) {
  const [open, setOpen] = useState(false);
  return (
    <span>
      Já testamos <b>{n} ideias</b>{" "}
      <button type="button" onClick={() => setOpen((v) => !v)} className="text-primary text-xs hover:underline">
        ({open ? "fechar" : "o que é isso?"})
      </button>
      {open && (
        <span className="text-muted-foreground mt-2 block text-xs leading-relaxed">
          Se {n} pessoas jogam uma moeda 5 vezes, alguma tira 5 caras por pura sorte. Quanto mais ideias testamos, maior
          a chance de uma &quot;dar certo&quot; por acaso. Por isso a prova exigida de qualquer achado cresce com esse
          número (o nome técnico é Sharpe deflacionado). Toda ideia conta: {breakdown.tests} testes no histórico,{" "}
          {breakdown.rules} regras de alerta, {breakdown.protocols} estudos registrados e {breakdown.explorations}{" "}
          variações exploradas.
        </span>
      )}
    </span>
  );
}
