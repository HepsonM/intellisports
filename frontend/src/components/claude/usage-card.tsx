"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Coins } from "lucide-react";
import { useState } from "react";

import { ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { api, formatDateTime, formatUsd } from "@/lib/api";
import type { LlmUsage } from "@/lib/types";
import { cn } from "@/lib/utils";

export const LLM_USAGE_KEY = ["llm-usage"] as const;

const PURPOSES: Record<string, string> = { news: "Notas", research: "Pesquisa na web", professor: "Professor" };

function SettingsForm({ usage }: { usage: LlmUsage }) {
  const client = useQueryClient();
  const [budget, setBudget] = useState(String(usage.monthly_budget_usd));
  const [newsModel, setNewsModel] = useState(usage.news_model);
  const [professorModel, setProfessorModel] = useState(usage.professor_model);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const save = useMutation({
    mutationFn: () =>
      api<LlmUsage>("/api/llm/settings", {
        method: "PUT",
        body: {
          monthly_budget_usd: Number(budget.replace(",", ".")),
          news_model: newsModel,
          professor_model: professorModel,
        },
      }),
    onSuccess: (data) => {
      client.setQueryData(LLM_USAGE_KEY, data);
      setMessage({ ok: true, text: "Salvo." });
    },
    onError: (e) => setMessage({ ok: false, text: e.message }),
  });
  const modelSelect = (value: string, set: (v: string) => void, label: string) => (
    <label className="flex flex-col gap-1 text-sm">
      {label}
      <select
        value={value}
        onChange={(e) => set(e.target.value)}
        className="bg-background min-h-11 rounded-lg border px-3"
      >
        {usage.models.map((m) => (
          <option key={m.id} value={m.id}>
            {m.label} (US$ {m.input.toLocaleString("pt-BR")} / {m.output.toLocaleString("pt-BR")} por milhão de tokens)
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        setMessage(null);
        save.mutate();
      }}
    >
      <label className="flex flex-col gap-1 text-sm">
        Orçamento mensal (US$)
        <input
          inputMode="decimal"
          value={budget}
          onChange={(e) => setBudget(e.target.value)}
          className="bg-background min-h-11 w-32 rounded-lg border px-3 tabular-nums"
        />
        <span className="text-muted-foreground text-xs">
          Maior: mais análises no mês. Menor: o sistema para de chamar o Claude mais cedo. Toda chamada que poderia
          passar do teto é recusada antes de ir à API.
        </span>
      </label>
      {modelSelect(newsModel, setNewsModel, "Modelo das Notícias")}
      {modelSelect(professorModel, setProfessorModel, "Modelo do Professor")}
      <p className="text-muted-foreground text-xs">
        Preços por milhão de tokens (entrada / saída), da tabela da Anthropic de 03/11/2026. O Opus é o mais capaz; o
        Haiku custa cerca de 40 vezes menos e costuma bastar para extrair desfalques de manchetes.
      </p>
      {message && (
        <p role={message.ok ? "status" : "alert"} className={cn("text-sm", !message.ok && "text-down")}>
          {message.text}
        </p>
      )}
      <div>
        <Button type="submit" variant="outline" className="h-11" disabled={save.isPending}>
          Salvar
        </Button>
      </div>
    </form>
  );
}

export function UsageCard() {
  const query = useQuery({ queryKey: LLM_USAGE_KEY, queryFn: () => api<LlmUsage>("/api/llm/usage") });
  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else {
    const u = query.data;
    const used = u.monthly_budget_usd > 0 ? Math.min(100, (u.spent_usd / u.monthly_budget_usd) * 100) : 100;
    body = (
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <p className="font-heading text-2xl font-semibold tabular-nums">
            {formatUsd(u.spent_usd, 4)}{" "}
            <span className="text-muted-foreground text-base font-normal">de {formatUsd(u.monthly_budget_usd)}</span>
          </p>
          <Progress value={used} aria-label={`Orçamento usado: ${used.toFixed(0)}%`} />
          <p className="text-muted-foreground text-xs">
            {u.calls} chamada(s) desde {formatDateTime(u.month_start)}.{" "}
            {Object.entries(u.by_purpose)
              .map(([k, v]) => `${PURPOSES[k] ?? k}: ${formatUsd(v, 4)}`)
              .join(" · ")}
          </p>
        </div>
        {u.recent.length > 0 && (
          <details className="text-sm">
            <summary className="text-muted-foreground min-h-11 cursor-pointer py-2">Últimas chamadas</summary>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-xs">
                <caption className="sr-only">Últimas chamadas ao Claude</caption>
                <thead className="text-muted-foreground">
                  <tr className="border-b">
                    <th scope="col" className="px-2 py-1 text-left">
                      Quando
                    </th>
                    <th scope="col" className="px-2 py-1 text-left">
                      Uso
                    </th>
                    <th scope="col" className="px-2 py-1 text-right">
                      Entrada
                    </th>
                    <th scope="col" className="px-2 py-1 text-right">
                      Saída
                    </th>
                    <th scope="col" className="px-2 py-1 text-right">
                      Custo
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {u.recent.map((r, i) => (
                    <tr key={`${r.at}-${i}`} className="border-b last:border-0">
                      <td className="px-2 py-1">{formatDateTime(r.at)}</td>
                      <td className="px-2 py-1">
                        {PURPOSES[r.purpose] ?? r.purpose}
                        {!r.ok && <span className="text-down"> · falhou ({r.error_code})</span>}
                      </td>
                      <td className="px-2 py-1 text-right tabular-nums">{r.input_tokens.toLocaleString("pt-BR")}</td>
                      <td className="px-2 py-1 text-right tabular-nums">{r.output_tokens.toLocaleString("pt-BR")}</td>
                      <td className="px-2 py-1 text-right tabular-nums">{formatUsd(r.cost_usd, 4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
        <SettingsForm key={`${u.monthly_budget_usd}-${u.news_model}-${u.professor_model}`} usage={u} />
      </div>
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Coins className="text-primary size-4" aria-hidden="true" /> Custo do Claude no mês
        </CardTitle>
        <CardDescription>
          Cada chamada grava os tokens e o custo. Nada roda sozinho: o Claude só é chamado quando você clica.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}
