"use client";

import { DataConnection, useConnections } from "@/components/data-connection";
import { ErrorState, LoadingState } from "@/components/states";

export default function ConnectionsPage() {
  const connections = useConnections();
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-heading text-2xl font-semibold">Conexões</h1>
        <p className="text-muted-foreground">
          Só fontes de dados e a API do Claude. Nenhuma integração com casas de apostas: o sistema é de estudo, com
          banca fictícia, e as apostas de quota fixa estão proibidas no Brasil desde a MP 1.394/2026.
        </p>
      </div>
      {connections.isPending && <LoadingState />}
      {connections.isError && <ErrorState message={connections.error.message} onRetry={() => connections.refetch()} />}
      {connections.data && (
        <div className="grid gap-4 lg:grid-cols-2">
          {connections.data.map((c) => (
            <DataConnection key={c.provider} provider={c.provider} />
          ))}
        </div>
      )}
    </div>
  );
}
