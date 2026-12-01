"use client";

import { Scale } from "lucide-react";
import Link from "next/link";

import { Term } from "@/components/term";

/** O que já foi testado e o que sobrou: Elo, Dixon-Coles, meta-modelo e modelos de gols reprovados; casa lenta em
 * estudo. Mora em Estudos (antes ficava na Hoje). */
export function VerdictCard() {
  return (
    <section className="bg-card flex flex-col gap-2 rounded-xl border p-4">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <Scale className="text-primary size-4" aria-hidden="true" /> Veredito honesto até agora
      </h2>
      <p className="text-muted-foreground text-xs leading-relaxed">
        Nenhum modelo próprio venceu a <Term id="odd-fechamento">odd de fechamento</Term> da Pinnacle: Elo, Dixon-Coles,
        meta-modelo e os modelos de gols por time foram reprovados no histórico. O único efeito real até agora é a{" "}
        <b className="text-foreground">casa lenta</b>: casas comuns demoram a copiar a Pinnacle (CLV de +1,77% nas
        temporadas reservadas), em estudo daqui para frente. A maioria dos apostadores perde por causa da{" "}
        <Term id="margem">margem</Term>.
      </p>
      <Link href="/estudos/historico" className="text-primary text-xs hover:underline">
        Ver o que já foi testado ›
      </Link>
    </section>
  );
}
