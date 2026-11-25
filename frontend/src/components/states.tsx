import { AlertTriangle, Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";

export function LoadingState({ label = "Carregando..." }: { label?: string }) {
  return (
    <div role="status" className="text-muted-foreground flex items-center gap-2 py-8">
      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
      {label}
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

export function EmptyState({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed p-6 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="text-muted-foreground mt-1 text-sm">{children}</div>}
    </div>
  );
}
