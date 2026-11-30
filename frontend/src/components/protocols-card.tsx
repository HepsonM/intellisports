"use client";

import { useQuery } from "@tanstack/react-query";
import { FlaskConical, Lock } from "lucide-react";
import Link from "next/link";

import { ErrorState } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

export type ProtocolProgress = {
  key: string;
  name: string;
  done: number;
  target: number;
  unit: string;
  detail: string;
  href: string;
  registered_at: string | null;
  code: string | null;
  ready: boolean;
  study_key: string | null;
  hypothesis: string | null;
  // Do servidor (`services/health.py`): ritmo recente pelas fotos diárias do andamento e data prevista.
  deadline?: string | null;
  rate_per_day?: number | null;
  rate_basis?: string | null;
  eta?: string | null;
  late?: boolean;
};

/** Andamento de cada protocolo registrado, sem resultado (ele só aparece na regra de parada). */
export function ProtocolsCard() {
  const query = useQuery({
    queryKey: ["observation", "progress"],
    queryFn: () => api<ProtocolProgress[]>("/api/observation/progress"),
    refetchInterval: 300_000,
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FlaskConical className="text-primary size-4" aria-hidden="true" /> Protocolos em andamento
        </CardTitle>
        <CardDescription className="flex items-start gap-1.5">
          <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          Só o andamento: o total de cada estudo fica guardado até a regra de parada registrada, para ninguém parar
          quando o placar parcial agrada.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {query.isPending && (
          <div className="grid gap-3 md:grid-cols-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-16 rounded-lg" />
            ))}
          </div>
        )}
        {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
        {query.data && query.data.length === 0 && (
          <p className="text-muted-foreground text-sm">A observação ainda não começou.</p>
        )}
        {query.data && query.data.length > 0 && (
          <ul className="grid gap-3 md:grid-cols-2">
            {query.data.map((p) => {
              const pct = p.target ? Math.min(100, (p.done / p.target) * 100) : 0;
              return (
                <li key={p.key}>
                  <Link
                    href={p.href}
                    className="hover:border-primary/60 hover:bg-surface-2 flex flex-col gap-2 rounded-lg border p-3 transition-colors"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-sm font-medium">{p.name}</span>
                      <span
                        className={cn(
                          "shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                          p.ready ? "border-primary text-primary" : "text-muted-foreground",
                        )}
                      >
                        {p.ready ? "resultado pronto" : "coletando"}
                      </span>
                    </div>
                    <div
                      className="bg-muted h-2 overflow-hidden rounded-full"
                      role="progressbar"
                      aria-valuenow={p.done}
                      aria-valuemin={0}
                      aria-valuemax={p.target}
                      aria-label={`${p.name}: ${p.done} de ${p.target} ${p.unit}`}
                    >
                      <div className="bg-primary h-full" style={{ width: `${pct}%` }} />
                    </div>
                    <div className="text-muted-foreground flex flex-wrap justify-between gap-x-3 text-xs">
                      <span className="tabular-nums">
                        <span className="text-foreground font-semibold">{p.done}</span> de {p.target} {p.unit}
                      </span>
                      <span>
                        {p.detail}
                        {p.code ? ` · código ${p.code}` : ""}
                      </span>
                    </div>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
