"use client";

import { BookOpen, Search } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { GLOSSARY } from "@/lib/glossary";

/** Sem acentos e em minúsculas, para "credito" achar "crédito". */
function fold(text: string) {
  return text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();
}

const SORTED = [...GLOSSARY].sort((a, b) => a.term.localeCompare(b.term, "pt-BR"));

export default function LearningPage() {
  const [query, setQuery] = useState("");
  const q = fold(query.trim());
  const shown = q ? SORTED.filter((e) => fold(`${e.term} ${e.definition}`).includes(q)) : SORTED;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={BookOpen}
        title="Aprendizado"
        summary="O glossário de todos os termos usados no sistema."
        about={
          <>
            Os termos sublinhados nas telas trazem você até aqui. As explicações do Professor ficam em cada aposta (na
            Banca) e no resumo da semana.
          </>
        }
      />
      <Card>
        <CardHeader>
          <CardTitle>Glossário</CardTitle>
          <CardDescription>
            {q ? `${shown.length} de ${SORTED.length} termos` : `${SORTED.length} termos`}.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <label className="relative block max-w-md">
            <span className="sr-only">Buscar no glossário</span>
            <Search
              className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
              aria-hidden="true"
            />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Buscar termo ou explicação (ex.: margem, Kelly, CLV)"
              className="bg-background focus-visible:ring-ring/50 min-h-11 w-full rounded-lg border pr-3 pl-9 text-sm outline-none focus-visible:ring-3"
            />
          </label>
          {shown.length === 0 ? (
            <EmptyState title="Nenhum termo encontrado">Tente outra palavra.</EmptyState>
          ) : (
            <dl className="grid gap-x-8 gap-y-4 md:grid-cols-2">
              {shown.map((entry) => (
                <div key={entry.id} id={entry.id} className="target:bg-accent-soft scroll-mt-24 rounded-lg p-2">
                  <dt className="font-semibold">{entry.term}</dt>
                  <dd className="text-muted-foreground">{entry.definition}</dd>
                </div>
              ))}
            </dl>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
