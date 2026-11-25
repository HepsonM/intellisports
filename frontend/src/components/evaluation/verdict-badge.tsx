import type { VerdictStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const LABELS: Record<VerdictStatus, { label: string; className: string }> = {
  aprovado: { label: "Aprovado", className: "bg-accent-soft text-primary" },
  reprovado: { label: "Reprovado", className: "text-down border-down/40 border" },
  inconclusivo: { label: "Inconclusivo", className: "text-muted-foreground border" },
  controle: { label: "Controle", className: "text-muted-foreground border" },
};

export function VerdictBadge({ status }: { status: VerdictStatus | null }) {
  if (!status) return <span className="text-muted-foreground">Ainda não rodou</span>;
  const { label, className } = LABELS[status];
  return <span className={cn("inline-flex rounded-full px-2.5 py-1 text-xs font-semibold", className)}>{label}</span>;
}
