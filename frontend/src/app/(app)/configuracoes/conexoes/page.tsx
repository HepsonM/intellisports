"use client";

import { KeyRound } from "lucide-react";

import { PageHeader } from "@/components/patterns/page-header";
import { DataConnection, useConnections } from "@/components/data-connection";
import { ErrorState, LoadingState } from "@/components/states";

export default function ConnectionsPage() {
  const connections = useConnections();
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={KeyRound}
        title="Conexões"
        summary="Chaves das fontes de dados e do Claude, guardadas criptografadas."
        about={
          <>
            Só fontes de dados e a API do Claude. Nenhuma integração com casas de apostas: o sistema é de estudo, com
            banca fictícia, e as apostas de quota fixa estão proibidas no Brasil desde a MP 1.394/2026.
          </>
        }
      />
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
