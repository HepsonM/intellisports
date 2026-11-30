"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Route } from "lucide-react";

import { studyEta } from "@/components/home/side-cards";
import type { ProtocolProgress } from "@/components/protocols-card";
import { api } from "@/lib/api";
import type { SignalsView } from "@/lib/types";
import { cn } from "@/lib/utils";

const STAGES = [
  { title: "1. Em teste", text: "Estudos e Diário fazem entradas simuladas de 1 unidade, fora da banca." },
  { title: "2. Resultado", text: "Na quantidade combinada antes, o critério registrado aprova ou reprova." },
  { title: "3. Sinais", text: "Só um estudo aprovado gera sinais, com odd, tamanho e motivo." },
  { title: "4. Banca fictícia", text: "O sinal vira aposta no papel, sempre sob o Agente de Risco." },
];

const date = (d: Date) =>
  d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "America/Sao_Paulo" });

/** Caminho até a banca, completo: as quatro etapas, onde cada estudo está, o ritmo e a data prevista. */
export function PathToBank({ studies }: { studies: ProtocolProgress[] }) {
  const signals = useQuery({ queryKey: ["signals"], queryFn: () => api<SignalsView>("/api/betting/signals") });
  const approved = signals.data?.components.length ?? 0;
  const list = studies.filter((s) => s.key !== "observation");
  const testing = list.filter((s) => !s.ready).length;
  const counts = [testing, list.filter((s) => s.ready).length, approved, approved ? 1 : 0];
  return (
    <section className="bg-card flex flex-col gap-4 rounded-xl border p-4">
      <h2 className="flex items-center gap-2 font-semibold">
        <Route className="text-primary size-4" aria-hidden="true" /> Caminho até a banca
      </h2>
      <ol className="grid gap-2 md:grid-cols-4">
        {STAGES.map((s, i) => (
          <li
            key={s.title}
            className={cn("relative flex flex-col gap-1 rounded-lg border p-3", counts[i] > 0 && "border-primary/60")}
          >
            <span className="text-sm font-semibold">
              {s.title} <span className="text-muted-foreground font-normal tabular-nums">({counts[i]})</span>
            </span>
            <span className="text-muted-foreground text-xs">{s.text}</span>
            {i < STAGES.length - 1 && (
              <ArrowRight
                className="text-muted-foreground absolute top-1/2 -right-3 hidden size-4 -translate-y-1/2 md:block"
                aria-hidden="true"
              />
            )}
          </li>
        ))}
      </ol>
      {!approved && (
        <p className="bg-muted/50 rounded-lg p-3 text-sm">
          A banca está parada porque nenhum estudo foi aprovado. Se nenhum provar vantagem, ela não começa: isso é o
          sistema funcionando, não um defeito.
        </p>
      )}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] text-sm">
          <thead className="text-muted-foreground text-[11px]">
            <tr className="border-b text-left">
              <th className="py-2 pr-3 font-medium">Estudo</th>
              <th className="py-2 pr-3 font-medium">Andamento</th>
              <th className="py-2 pr-3 font-medium">Ritmo</th>
              <th className="py-2 font-medium">Resultado previsto</th>
            </tr>
          </thead>
          <tbody>
            {list.map((s) => {
              const { rate, eta } = studyEta(s);
              const pct = s.target ? Math.min(100, (s.done / s.target) * 100) : 0;
              return (
                <tr key={s.key} className="border-b last:border-0">
                  <td className="py-2 pr-3">{s.name}</td>
                  <td className="py-2 pr-3">
                    <div className="flex items-center gap-2">
                      <div className="bg-muted h-1.5 w-28 overflow-hidden rounded-full">
                        <div className="bg-primary h-full" style={{ width: `${pct}%` }} />
                      </div>
                      <span className="text-muted-foreground text-xs tabular-nums">
                        {s.done} de {s.target}
                      </span>
                    </div>
                  </td>
                  <td className="text-muted-foreground py-2 pr-3 text-xs tabular-nums">
                    {rate ? `~${rate.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}/dia` : "–"}
                    {s.rate_basis && <span className="block text-[10px]">{s.rate_basis}</span>}
                  </td>
                  <td className="py-2 text-xs">
                    {s.ready ? "resultado pronto" : eta ? `~${date(eta)}` : "começou agora, sem previsão ainda"}
                    {!s.ready && s.late && s.deadline && (
                      <span className="text-warning block text-[10px]">
                        neste ritmo, passa do prazo ({s.deadline.split("-").reverse().join("/")})
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="text-muted-foreground grid gap-2 text-xs md:grid-cols-2">
        <p>
          <b className="text-foreground">Se for aprovado:</b> o estudo passa a gerar sinais, que vão para Sinais e
          palpites (ou são aprovados sozinhos no Modo Automático), sempre sob o Agente de Risco; o monitor desliga se o
          CLV ficar negativo.
        </p>
        <p>
          <b className="text-foreground">Se for reprovado:</b> é desligado e fica no registro e no N. Ajustar e tentar
          de novo exige um pré-registro novo, que também soma no N.
        </p>
      </div>
      <p className="text-muted-foreground text-[11px]">
        A previsão é pelo ritmo desde o registro de cada estudo e muda com a quantidade de jogos (pausas de seleções,
        fim de temporada).
      </p>
    </section>
  );
}
