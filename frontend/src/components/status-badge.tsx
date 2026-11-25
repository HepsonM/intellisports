import type { ConnectionStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const LABELS: Record<ConnectionStatus, { label: string; className: string; mark: string }> = {
  connected: { label: "Conectado", className: "bg-up/15 text-up", mark: "●" },
  error: { label: "Erro", className: "bg-down/15 text-down", mark: "▲" },
  not_tested: { label: "Não testado", className: "bg-muted text-foreground", mark: "○" },
  not_configured: { label: "Não configurado", className: "bg-muted text-muted-foreground", mark: "–" },
};

/** O símbolo repete a informação da cor, para quem não distingue as cores. */
export function StatusBadge({ status }: { status: ConnectionStatus }) {
  const { label, className, mark } = LABELS[status];
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold", className)}>
      <span aria-hidden="true">{mark}</span>
      {label}
    </span>
  );
}
