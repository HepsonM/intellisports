"use client";

import { useQuery } from "@tanstack/react-query";
import { History } from "lucide-react";
import Link from "next/link";

import { VerdictCard } from "@/components/home/verdict-card";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { NExplainer } from "@/components/studies/n-explainer";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { fullDate, type HistoryView, type Tested } from "@/lib/studies";
import { cn } from "@/lib/utils";

const VERDICT: Record<string, { label: string; className: string }> = {
  reprovado: { label: "Reprovado", className: "border-down/60 text-down" },
  aprovado: { label: "Aprovado", className: "border-up/60 text-up" },
  inconclusivo: { label: "Inconclusivo", className: "text-muted-foreground" },
  controle: { label: "Controle", className: "text-muted-foreground" },
  desligadas: { label: "Arquivo", className: "text-muted-foreground" },
};

function Row({ t }: { t: Tested }) {
  const v = VERDICT[t.verdict] ?? { label: t.verdict, className: "text-muted-foreground" };
  return (
    <li className="flex flex-col gap-1 py-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <div className="flex min-w-0 flex-col gap-0.5">
        <Link href={t.href} className="text-sm font-medium hover:underline">
          {t.name}
        </Link>
        {t.lesson && <p className="text-muted-foreground text-xs leading-relaxed">Lição: {t.lesson}</p>}
        <p className="text-muted-foreground text-[11px]">
          {t.kind === "control"
            ? "controle: mede o motor, fora da conta de ideias"
            : `testado em ${fullDate(t.tested_at)}`}
        </p>
      </div>
      <span className={cn("w-fit shrink-0 rounded-full border px-2 py-0.5 text-xs font-semibold", v.className)}>
        {v.label}
      </span>
    </li>
  );
}

export default function TestedPage() {
  const query = useQuery({
    queryKey: ["observation", "history"],
    queryFn: () => api<HistoryView>("/api/observation/history"),
  });
  const data = query.data;
  const ideas = data?.items.filter((t) => t.kind !== "control") ?? [];
  const controls = data?.items.filter((t) => t.kind === "control") ?? [];
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={History}
        title="Já testados"
        summary="O que já foi testado, o que reprovou e o que se aprendeu com cada um."
        about={
          <>
            Cada teste foi registrado antes de rodar e julgado em temporadas que o modelo não tinha visto. Os controles
            (sempre no favorito, na zebra, ao acaso) não são ideias: medem o próprio motor, para provar que ele não
            inventa lucro. Os números de cada teste estão no detalhe.
          </>
        }
      />
      <VerdictCard />
      {query.isPending && <Skeleton className="h-96 rounded-xl" />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <p className="text-sm">
            <NExplainer n={data.trials_in_n} breakdown={data.breakdown} />
          </p>
          {ideas.length === 0 ? (
            <EmptyState title="Nenhum teste ainda" />
          ) : (
            <section className="bg-card rounded-xl border px-4">
              <ul className="divide-y">
                {ideas.map((t) => (
                  <Row key={t.id} t={t} />
                ))}
              </ul>
            </section>
          )}
          {controls.length > 0 && (
            <section className="flex flex-col gap-2">
              <h2 className="text-sm font-semibold">Controles: o motor não inventa lucro</h2>
              <div className="bg-card rounded-xl border px-4">
                <ul className="divide-y">
                  {controls.map((t) => (
                    <Row key={t.id} t={t} />
                  ))}
                </ul>
              </div>
            </section>
          )}
          <p className="text-muted-foreground text-xs">
            Para especialistas:{" "}
            <Link href="/avaliacao" className="text-primary hover:underline">
              os testes com todos os números
            </Link>{" "}
            e{" "}
            <Link href="/diario-pre" className="text-primary hover:underline">
              como o modelo está sendo calibrado
            </Link>
            .
          </p>
        </>
      )}
    </div>
  );
}
