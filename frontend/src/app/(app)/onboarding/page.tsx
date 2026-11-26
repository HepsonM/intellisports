"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, GraduationCap, Lock } from "lucide-react";
import { useCallback, useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { LOCKED_SUMMARY, STEP_CONTENT } from "@/components/onboarding/steps";
import { ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { api } from "@/lib/api";
import type { Onboarding } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function OnboardingPage() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["onboarding"], queryFn: () => api<Onboarding>("/api/onboarding") });
  const [ready, setReady] = useState<Record<number, boolean>>({});
  const stepId = query.data?.current_step;
  // Estável entre renderizações: os passos chamam onReady dentro de efeitos.
  const onReady = useCallback(
    (value: boolean) => {
      if (stepId !== undefined) setReady((prev) => (prev[stepId] === value ? prev : { ...prev, [stepId]: value }));
    },
    [stepId],
  );

  const setData = (data: Onboarding) => queryClient.setQueryData(["onboarding"], data);
  const move = useMutation({
    mutationFn: (step: number) => api<Onboarding>("/api/onboarding/current", { method: "PUT", body: { step } }),
    onSuccess: setData,
  });
  const complete = useMutation({
    mutationFn: (step: number) => api<Onboarding>(`/api/onboarding/steps/${step}/complete`, { method: "POST" }),
    onSuccess: setData,
  });

  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;

  const { steps, current_step, progress_pct } = query.data;
  const step = steps.find((s) => s.id === current_step) ?? steps[0];
  const Content = STEP_CONTENT[step.id];
  const canComplete = step.available && !step.completed && (ready[step.id] ?? false);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <PageHeader
          icon={GraduationCap}
          title="Começando do zero"
          summary="Do “nunca apostei” a ler um sinal, o tamanho da aposta e o CLV."
          about={
            <>
              De &quot;nunca apostei&quot; até &quot;sei ler um sinal, o tamanho da aposta e o CLV&quot;. Os passos
              bloqueados são liberados à medida que as fases ficam prontas.
            </>
          }
        />
        <Progress value={progress_pct} aria-label={`Progresso: ${progress_pct}%`} />
        <p className="text-muted-foreground text-sm">
          {steps.filter((s) => s.completed).length} de {steps.length} passos concluídos ({progress_pct}%)
        </p>
      </div>

      {/* No celular, os passos viram uma faixa que rola para o lado; a partir do md, uma lista ao lado do conteúdo. */}
      <div className="flex flex-col gap-4 md:flex-row md:items-start">
        <nav
          aria-label="Passos"
          className="-mx-1 flex [scrollbar-width:none] gap-1 overflow-x-auto px-1 pb-1 md:mx-0 md:w-64 md:shrink-0 md:flex-col md:overflow-visible md:p-0"
        >
          {steps.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => move.mutate(s.id)}
              aria-current={s.id === step.id ? "step" : undefined}
              className={cn(
                "flex min-h-11 shrink-0 items-center gap-3 rounded-lg px-3 text-left text-sm md:shrink",
                s.id === step.id ? "bg-card font-semibold" : "text-muted-foreground hover:text-foreground",
              )}
            >
              <span
                className={cn(
                  "flex size-6 shrink-0 items-center justify-center rounded-full text-xs",
                  s.completed ? "bg-up text-background" : "bg-muted text-foreground",
                )}
                aria-hidden="true"
              >
                {s.completed ? <Check className="size-3.5" /> : s.available ? s.id : <Lock className="size-3" />}
              </span>
              <span className={cn("whitespace-nowrap md:whitespace-normal", s.id !== step.id && "max-md:sr-only")}>
                {s.title}
                {s.completed && <span className="sr-only"> (concluído)</span>}
                {!s.available && <span className="block text-xs">Fase {s.phase}</span>}
              </span>
            </button>
          ))}
        </nav>

        <Card className="min-w-0 flex-1">
          <CardContent className="flex flex-col gap-6">
            <div>
              <p className="text-muted-foreground text-sm">
                Passo {step.id} de {steps.length}
              </p>
              <h2 className="font-heading text-2xl font-semibold">{step.title}</h2>
            </div>

            {step.available && Content ? (
              <Content key={step.id} onReady={onReady} />
            ) : (
              <div className="flex flex-col gap-2 rounded-xl border border-dashed p-6">
                <p className="flex items-center gap-2 font-medium">
                  <Lock className="size-4" aria-hidden="true" /> Este passo chega na Fase {step.phase}.
                </p>
                <p className="text-muted-foreground">{LOCKED_SUMMARY[step.id]}</p>
              </div>
            )}

            {complete.isError && <ErrorState message={complete.error.message} />}

            <div className="flex flex-wrap items-center gap-2 border-t pt-4">
              <Button
                variant="outline"
                className="h-11"
                disabled={step.id === 1}
                onClick={() => move.mutate(step.id - 1)}
              >
                Voltar
              </Button>
              {step.completed ? (
                <span className="text-up flex items-center gap-1">
                  <Check className="size-4" aria-hidden="true" /> Passo concluído
                </span>
              ) : (
                step.available && (
                  <Button
                    className="h-11 px-5 font-semibold"
                    disabled={!canComplete || complete.isPending}
                    onClick={() => complete.mutate(step.id)}
                  >
                    Concluir e avançar
                  </Button>
                )
              )}
              {step.id < steps.length && (
                <Button variant="ghost" className="ml-auto h-11" onClick={() => move.mutate(step.id + 1)}>
                  Próximo passo
                </Button>
              )}
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
