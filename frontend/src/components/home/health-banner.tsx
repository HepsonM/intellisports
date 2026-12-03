"use client";

import { useQuery } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import Link from "next/link";

import { api } from "@/lib/api";

type Problem = { key: string; title: string; body: string; link: string };
type Health = { checked_at: string; problems: Problem[] };

/** Faixa de saúde da coleta: só aparece enquanto houver problema (coletor parado, tarefa falhando, jogo sem fotos,
 * cota acabando). Um buraco na coleta estraga os estudos sem ninguém ver. */
export function HealthBanner() {
  const query = useQuery({
    queryKey: ["observation", "health"],
    queryFn: () => api<Health>("/api/observation/health"),
    refetchInterval: 120_000,
  });
  const problems = query.data?.problems ?? [];
  if (!query.data) return null;
  if (problems.length === 0)
    return (
      <p className="text-muted-foreground flex items-center gap-1.5 text-[11px]">
        <span className="bg-up size-1.5 rounded-full" aria-hidden="true" />
        Coleta ok · verificada às{" "}
        {new Date(query.data.checked_at).toLocaleTimeString("pt-BR", {
          hour: "2-digit",
          minute: "2-digit",
          timeZone: "America/Sao_Paulo",
        })}
      </p>
    );
  return (
    <section
      role="status"
      className="border-warning/60 bg-warning/10 flex flex-col gap-2 rounded-xl border p-3 text-sm"
      aria-label="Saúde da coleta"
    >
      <h2 className="flex items-center gap-2 font-semibold">
        <TriangleAlert className="text-warning size-4" aria-hidden="true" />
        Saúde da coleta: {problems.length === 1 ? "1 problema" : `${problems.length} problemas`}
      </h2>
      <ul className="flex flex-col gap-1.5">
        {problems.map((p) => (
          <li key={p.key}>
            <Link href={p.link} className="hover:underline">
              <span className="font-medium">{p.title}.</span> <span className="text-muted-foreground">{p.body}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
