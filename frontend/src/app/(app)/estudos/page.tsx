"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, FlaskConical, Lock } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { NExplainer } from "@/components/studies/n-explainer";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { dayMonth, fullDate, type Study, type StudiesView } from "@/lib/studies";
import { cn } from "@/lib/utils";

const ABOUT = (
  <>
    Cada estudo é uma pergunta com a regra lacrada antes do primeiro jogo: quantos jogos olhar, o que conta como
    aprovado e quando parar. Depois disso, nada muda. O total fica escondido até a resposta, para ninguém parar quando o
    placar parcial agrada (nem desistir quando desagrada). O lacre (código) prova que o texto não foi mexido.
  </>
);

const STEPS = [
  ["1. Em teste", "O estudo anota sozinho, pela regra lacrada, até juntar a amostra combinada."],
  ["2. Resposta", "Na quantidade combinada, o critério registrado aprova ou reprova. Sem negociar."],
  ["3. Sinais", "Só um estudo aprovado gera sinais, com odd, tamanho e motivo."],
  ["4. Banca fictícia", "O sinal vira aposta no papel, sempre sob o Agente de Risco."],
];

const STATUS_CLASS: Record<Study["status"], string> = {
  fitting: "text-muted-foreground",
  calibrating: "text-muted-foreground",
  collecting: "text-muted-foreground",
  late: "border-warning text-warning",
  ready: "border-primary text-primary",
};

function StudyCard({ s }: { s: Study }) {
  const pct = s.target ? Math.min(100, (s.done / s.target) * 100) : 0;
  return (
    <article className="bg-card flex flex-col gap-3 rounded-xl border p-4">
      <div className="flex items-start justify-between gap-2">
        <h2 className="text-sm leading-snug font-semibold">{s.question_plain}</h2>
        <span
          className={cn(
            "shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-semibold",
            s.verdict === "rejected" ? "border-down/60 text-down" : STATUS_CLASS[s.status],
          )}
        >
          {s.status_label}
        </span>
      </div>
      {s.why_plain && (
        <p className="text-muted-foreground text-xs leading-relaxed">
          <b className="text-foreground font-medium">Por que importa:</b> {s.why_plain}
        </p>
      )}
      <div className="mt-auto flex flex-col gap-1">
        <div
          className="bg-muted h-2 overflow-hidden rounded-full"
          role="progressbar"
          aria-valuenow={s.done}
          aria-valuemin={0}
          aria-valuemax={s.target}
          aria-label={`${s.done} de ${s.target} ${s.unit}`}
        >
          <div className="bg-primary h-full" style={{ width: `${pct}%` }} />
        </div>
        <p className="text-muted-foreground flex flex-wrap justify-between gap-x-3 text-xs">
          <span className="tabular-nums">
            <b className="text-foreground">{s.done}</b> de {s.target} {s.unit}
            {s.rate_per_day ? ` · ~${s.rate_per_day.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}/dia` : ""}
          </span>
          <span>
            {s.ready ? "resposta pronta" : s.eta ? `resposta ~${dayMonth(s.eta)}` : "sem previsão ainda"}
            {s.deadline ? ` (prazo ${fullDate(s.deadline)})` : ""}
          </span>
        </p>
      </div>
      {s.verdict ? (
        <p
          className={cn(
            "rounded-lg border px-3 py-2 text-xs leading-relaxed",
            s.verdict === "approved" ? "border-up/40 bg-up/10" : "border-down/40 bg-down/10",
          )}
        >
          <b>
            {s.verdict === "approved"
              ? "✅ Aprovado."
              : s.verdict === "rejected"
                ? "❌ Reprovado."
                : "➖ Inconclusivo."}
          </b>{" "}
          {s.verdict_summary}
        </p>
      ) : (
        s.judged_by_plain && (
          <p className="text-xs leading-relaxed">
            <b className="font-medium">Será julgado por:</b> {s.judged_by_plain}
          </p>
        )
      )}
      <div className="flex items-center justify-between gap-2 border-t pt-2 text-xs">
        <span className="text-muted-foreground flex items-center gap-1">
          {s.ready ? (
            "Resultado aberto e congelado"
          ) : (
            <>
              <Lock className="size-3.5" aria-hidden="true" /> Resultado lacrado até a resposta
            </>
          )}
        </span>
        <Link href={s.detail_href} className="text-primary hover:underline">
          Como é julgado ›
        </Link>
      </div>
    </article>
  );
}

export default function StudiesPage() {
  const [steps, setSteps] = useState(false);
  const query = useQuery({
    queryKey: ["observation", "studies"],
    queryFn: () => api<StudiesView>("/api/observation/studies"),
    refetchInterval: 300_000,
  });
  const data = query.data;
  const all = (data?.studies ?? [])
    .filter((s) => s.key !== "observation")
    .sort((a, b) => (a.eta ?? "9999").localeCompare(b.eta ?? "9999"));
  // Estudos com resposta saem da lista "em teste" e ficam embaixo, com o veredito (19/12/2026).
  const list = all.filter((s) => !s.ready);
  const answered = all.filter((s) => s.ready);
  const observation = data?.studies.find((s) => s.key === "observation");
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={FlaskConical}
        title="Estudos em teste"
        summary="O que está sendo testado agora e quando sai cada resposta."
        about={ABOUT}
      />
      {query.isPending && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-60 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <div className="border-primary/40 bg-primary/5 flex flex-col gap-1 rounded-xl border px-3 py-2 text-sm">
            <p>
              <b>Nenhuma ideia venceu o mercado até agora.</b> {list.length} em teste
              {data.next_answer ? `; a próxima resposta sai por volta de ${dayMonth(data.next_answer.eta)}` : ""}.{" "}
              <Link href="/estudos/historico" className="text-primary text-xs hover:underline">
                Ver o que já foi testado ›
              </Link>
            </p>
            <NExplainer n={data.trials_in_n} breakdown={data.breakdown} />
          </div>
          {list.length === 0 ? (
            <EmptyState title="Nenhum estudo em teste">A observação no papel ainda não começou.</EmptyState>
          ) : (
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {list.map((s) => (
                <StudyCard key={s.key} s={s} />
              ))}
            </div>
          )}
          {answered.length > 0 && (
            <section className="flex flex-col gap-2">
              <h2 className="text-sm font-semibold">Respondidos ({answered.length})</h2>
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {answered.map((s) => (
                  <StudyCard key={s.key} s={s} />
                ))}
              </div>
            </section>
          )}
          {observation && (
            <p className="text-muted-foreground text-xs">
              Observação no papel (apostas e palpites): dia {observation.done} de {observation.target}; relatório a
              partir de 23/02/2027. Os números estão em{" "}
              <Link href="/banca" className="text-primary hover:underline">
                Resultados › Banca e palpites
              </Link>
              .
            </p>
          )}
          <section className="bg-card rounded-xl border">
            <button
              type="button"
              onClick={() => setSteps((v) => !v)}
              aria-expanded={steps}
              className="flex w-full items-center gap-2 p-4 text-left text-sm font-semibold"
            >
              {steps ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />} Como um estudo vira
              sinal
            </button>
            {steps && (
              <ol className="grid gap-3 border-t p-4 text-sm md:grid-cols-4">
                {STEPS.map(([title, text]) => (
                  <li key={title} className="flex flex-col gap-1">
                    <b>{title}</b>
                    <span className="text-muted-foreground text-xs">{text}</span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </>
      )}
    </div>
  );
}
