import { AlertTriangle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Carregando: blocos no formato do conteúdo (esqueleto), em vez de um spinner solto. */
export function LoadingState({ label, rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div role="status" className="flex flex-col gap-2 py-2">
      {/* Um texto próprio (ex.: "O Professor está escrevendo...") fica visível; o genérico, só para leitores de tela. */}
      <span className={label ? "text-muted-foreground animate-pulse text-sm" : "sr-only"}>
        {label ?? "Carregando..."}
      </span>
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className={i === 0 ? "h-5 w-2/5" : i % 2 ? "h-10 w-full" : "h-10 w-11/12"} />
      ))}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="border-down/40 flex flex-wrap items-center gap-3 rounded-xl border p-4">
      <AlertTriangle className="text-down size-4" aria-hidden="true" />
      <span>{message}</span>
      {onRetry && (
        <Button variant="outline" onClick={onRetry}>
          Tentar de novo
        </Button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  children,
  icon: Icon,
  action,
}: {
  title: string;
  children?: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }>;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-1 rounded-xl border border-dashed p-6 text-center">
      {Icon && <Icon className="text-muted-foreground mb-1 size-6" aria-hidden="true" />}
      <p className="font-medium">{title}</p>
      {children && <div className="text-muted-foreground text-sm">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
