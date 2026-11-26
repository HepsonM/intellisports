import { ChevronDown } from "lucide-react";

import { cn } from "@/lib/utils";

/**
 * Cabeçalho padrão das telas: ícone, título, uma linha de resumo, ações à direita e, recolhido em "Sobre esta tela",
 * o texto mais longo (o que a tela mede e os avisos de honestidade).
 */
export function PageHeader({
  icon: Icon,
  title,
  summary,
  about,
  actions,
  meta,
  className,
}: {
  icon?: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  title: string;
  summary?: React.ReactNode;
  about?: React.ReactNode;
  actions?: React.ReactNode;
  meta?: React.ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("flex flex-col gap-2", className)}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="font-heading flex items-center gap-2 text-2xl font-semibold tracking-tight sm:text-[1.75rem]">
            {Icon && <Icon className="text-primary size-6 shrink-0" aria-hidden={true} />}
            <span className="truncate">{title}</span>
          </h1>
          {summary && <p className="text-muted-foreground mt-1 text-sm">{summary}</p>}
        </div>
        {(actions || meta) && (
          <div className="flex flex-wrap items-center gap-2">
            {meta && <span className="text-muted-foreground text-xs">{meta}</span>}
            {actions}
          </div>
        )}
      </div>
      {about && (
        <details className="group text-sm">
          <summary className="text-muted-foreground hover:text-foreground inline-flex min-h-8 cursor-pointer list-none items-center gap-1 text-xs font-medium">
            Sobre esta tela
            <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="text-muted-foreground mt-1 max-w-3xl leading-relaxed">{about}</div>
        </details>
      )}
    </header>
  );
}
