"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Info, XCircle } from "lucide-react";
import { useState } from "react";

import { ErrorState, LoadingState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, formatDateTime } from "@/lib/api";
import type { Connection, ConnectionTest } from "@/lib/types";

const FIELD_LABELS: Record<string, string> = {
  api_token: "Token da API",
  api_key: "Chave da API",
  instance_id: "ID da instância",
  to: "Destino (seu número com DDI e DDD, ou o id do grupo)",
};
const TOKEN = /^[A-Za-z0-9_-]{16,128}$/;
const ANTHROPIC_KEY = /^sk-ant-[A-Za-z0-9_-]{20,250}$/;
const STEVO_KEY = /^stevo_sk_[A-Za-z0-9_-]{8,200}$/;
const UUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;
const WHATSAPP_TO = /^(\d{10,15}|\d{10,30}(-\d{6,15})?@g\.us)$/;

export function useConnections() {
  return useQuery({ queryKey: ["connections"], queryFn: () => api<Connection[]>("/api/connections") });
}

function validate(provider: string, field: string, value: string): string | null {
  if (!value) return "Preencha este campo.";
  if (provider === "stevo") {
    if (field === "instance_id") {
      return UUID.test(value) ? null : "Use o ID (código) da instância na Stevo, não o nome.";
    }
    if (field === "to") {
      return WHATSAPP_TO.test(value) ? null : "Seu número só com dígitos, com DDI e DDD (ex.: 5511999999999).";
    }
    return STEVO_KEY.test(value) ? null : "Cole a chave inteira: ela começa com stevo_sk_ e não tem espaços.";
  }
  if (provider === "anthropic") {
    return ANTHROPIC_KEY.test(value) ? null : "Cole a chave inteira: ela começa com sk-ant- e não tem espaços.";
  }
  return TOKEN.test(value) ? null : "A chave tem só letras, números, hífen ou sublinhado, sem espaços.";
}

function TestResult({ result }: { result: ConnectionTest }) {
  if (!result.ok) {
    return (
      <Alert variant="destructive">
        <XCircle aria-hidden="true" />
        <AlertTitle>Não conectou</AlertTitle>
        <AlertDescription>{result.message}</AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert>
      <CheckCircle2 aria-hidden="true" className="text-up" />
      <AlertTitle>{result.message}</AlertTitle>
      {Object.keys(result.facts).length > 0 && (
        <AlertDescription>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            {Object.entries(result.facts).map(([label, value]) => (
              <div key={label} className="contents">
                <dt>{label}</dt>
                <dd className="text-foreground font-medium">{value}</dd>
              </div>
            ))}
          </dl>
        </AlertDescription>
      )}
    </Alert>
  );
}

/** Cadastro mascarado e teste de uma integração (fonte de dados ou API do Claude). */
export function DataConnection({ provider, onConnected }: { provider: string; onConnected?: () => void }) {
  const queryClient = useQueryClient();
  const connections = useConnections();
  const connection = connections.data?.find((c) => c.provider === provider);
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [result, setResult] = useState<ConnectionTest | null>(null);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["connections"] });

  const save = useMutation({
    mutationFn: (body: Record<string, string>) =>
      api<Connection>(`/api/connections/${provider}`, { method: "PUT", body: { values: body } }),
    onSuccess: () => {
      setValues({});
      setEditing(false);
      setResult(null);
      return invalidate();
    },
  });
  const test = useMutation({
    mutationFn: () => api<ConnectionTest>(`/api/connections/${provider}/test`, { method: "POST" }),
    onSuccess: (data) => {
      setResult(data);
      if (data.ok) onConnected?.();
      return invalidate();
    },
  });
  const remove = useMutation({
    mutationFn: () => api<void>(`/api/connections/${provider}`, { method: "DELETE" }),
    onSuccess: () => {
      setResult(null);
      return invalidate();
    },
  });

  if (connections.isPending) return <LoadingState />;
  if (connections.isError || !connection)
    return (
      <ErrorState
        message={connections.error?.message ?? "Integração indisponível."}
        onRetry={() => connections.refetch()}
      />
    );

  const configured = connection.source !== null;
  const showForm = editing || !configured;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = Object.fromEntries(connection!.fields.map((f) => [f, (values[f] ?? "").trim()]));
    const problem = connection!.fields.map((f) => validate(provider, f, trimmed[f])).find(Boolean) ?? null;
    setFieldError(problem);
    if (!problem) save.mutate(trimmed);
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-3">
          {connection.name} <StatusBadge status={connection.status} />
        </CardTitle>
        <CardDescription>{connection.description}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {connection.source === "env" && <span>Chave lida do arquivo .env</span>}
          {connection.last_tested_at && <span>Último teste: {formatDateTime(connection.last_tested_at)}</span>}
        </div>

        {configured && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            {Object.entries(connection.masked).map(([field, masked]) => (
              <div key={field} className="contents">
                <dt className="text-muted-foreground">{FIELD_LABELS[field] ?? field}</dt>
                <dd className="font-mono">{masked}</dd>
              </div>
            ))}
          </dl>
        )}

        {showForm && (
          <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
            <p className="text-muted-foreground text-sm">
              A chave é guardada criptografada e nunca volta a aparecer inteira, nem nos logs.
            </p>
            {connection.fields.map((field) => (
              <div key={field} className="flex flex-col gap-1.5">
                <Label htmlFor={`${provider}-${field}`}>{FIELD_LABELS[field] ?? field}</Label>
                <Input
                  id={`${provider}-${field}`}
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  className="h-11 font-mono"
                  value={values[field] ?? ""}
                  onChange={(e) => setValues((prev) => ({ ...prev, [field]: e.target.value }))}
                />
              </div>
            ))}
            {fieldError && <p className="text-down text-sm">{fieldError}</p>}
            {save.isError && <ErrorState message={save.error.message} />}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={save.isPending} className="h-11 px-5 font-semibold">
                {save.isPending ? "Salvando..." : "Salvar chave"}
              </Button>
              {editing && (
                <Button type="button" variant="outline" className="h-11" onClick={() => setEditing(false)}>
                  Cancelar
                </Button>
              )}
            </div>
          </form>
        )}

        {configured && !editing && (
          <div className="flex flex-wrap gap-2">
            {connection.testable && (
              <Button onClick={() => test.mutate()} disabled={test.isPending} className="h-11 px-5 font-semibold">
                {test.isPending ? "Testando..." : "Testar conexão"}
              </Button>
            )}
            <Button variant="outline" className="h-11" onClick={() => setEditing(true)}>
              Trocar chave
            </Button>
            {connection.source === "database" && (
              <Button variant="outline" className="h-11" onClick={() => remove.mutate()} disabled={remove.isPending}>
                Remover
              </Button>
            )}
          </div>
        )}

        {connection.notice && (
          <p className="text-muted-foreground flex items-start gap-2 text-sm">
            <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {connection.notice}
          </p>
        )}
        {test.isError && <ErrorState message={test.error.message} />}
        {result && <TestResult result={result} />}
      </CardContent>
    </Card>
  );
}
