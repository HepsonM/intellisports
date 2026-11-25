import { CheckCircle2, XCircle } from "lucide-react";

import type { RiskCheck } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Verificações do Agente de Risco: verde passou, vermelho bloqueia. */
export function CheckList({ checks }: { checks: RiskCheck[] }) {
  return (
    <ul className="flex flex-col gap-1.5 text-sm">
      {checks.map((c) => (
        <li key={c.name} className="flex items-start gap-2">
          {c.ok ? (
            <CheckCircle2 className="text-up mt-0.5 size-4 shrink-0" aria-label="ok" />
          ) : (
            <XCircle className="text-down mt-0.5 size-4 shrink-0" aria-label="bloqueio" />
          )}
          <span className={cn(!c.ok && "text-down font-medium")}>{c.detail}</span>
        </li>
      ))}
    </ul>
  );
}
