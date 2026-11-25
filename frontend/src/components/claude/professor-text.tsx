import { GraduationCap } from "lucide-react";

import { formatDateTime, formatUsd } from "@/lib/api";
import type { ProfessorNote } from "@/lib/types";

/** Texto do Professor: título, parágrafos e, no rodapé, modelo e custo (transparência do orçamento). */
export function ProfessorText({ note }: { note: ProfessorNote }) {
  const [title, ...paragraphs] = note.text.split(/\n\s*\n/);
  return (
    <article className="bg-accent-soft/40 flex flex-col gap-2 rounded-xl border p-4 text-sm leading-relaxed">
      <h4 className="font-heading flex items-center gap-2 font-semibold">
        <GraduationCap className="text-primary size-4" aria-hidden="true" /> {title}
      </h4>
      {paragraphs.map((p, i) => (
        <p key={i}>{p}</p>
      ))}
      <p className="text-muted-foreground text-xs">
        Professor (Claude) · {formatDateTime(note.created_at)} · custo {formatUsd(note.cost_usd, 4)}. Texto gerado a
        partir dos números calculados pelo sistema; o Claude não decide apostas.
      </p>
    </article>
  );
}
