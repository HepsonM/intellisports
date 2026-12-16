"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ChevronDown, ChevronRight, Lock } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { dayMonth, fullDate, type StudyDetail } from "@/lib/studies";

// Campos do protocolo lacrado, com o nome em leigo (o texto em si vem do registro, sem edição).
const FIELDS: [string, string][] = [
  ["hypothesis", "A hipótese"],
  ["decision", "Como decide cada entrada"],
  ["rule", "A regra"],
  ["model", "O modelo"],
  ["sample", "Amostra"],
  ["criterion", "O que conta como aprovado"],
  ["stop_rule", "Quando para (regra de parada)"],
  ["clv", "Preço contra o fechamento"],
  ["note", "Atenção"],
];

/** A coleta dia a dia (fotos diárias do andamento). */
function ProgressChart({ d }: { d: StudyDetail }) {
  const points = d.progress.filter((p) => p.unit === d.unit);
  if (points.length < 2) {
    return (
      <p className="text-muted-foreground text-xs">
        O gráfico da coleta dia a dia aparece depois de 2 dias de fotos do andamento.
      </p>
    );
  }
  const w = 600;
  const h = 140;
  const max = Math.max(d.target, ...points.map((p) => p.done));
  const x = (i: number) => (i / (points.length - 1)) * w;
  const y = (v: number) => h - 6 - (v / max) * (h - 12);
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.done).toFixed(1)}`).join(" ");
  return (
    <div className="flex flex-col gap-1">
      <svg viewBox={`0 0 ${w} ${h}`} className="h-36 w-full" role="img" aria-label="Coleta dia a dia">
        <line x1={0} x2={w} y1={y(d.target)} y2={y(d.target)} className="stroke-primary" strokeDasharray="4 4" />
        <path d={path} fill="none" className="stroke-foreground" strokeWidth={2} />
      </svg>
      <div className="text-muted-foreground flex justify-between text-[11px]">
        <span>{dayMonth(points[0].day)}</span>
        <span>tracejado = meta de {d.target}</span>
        <span>{dayMonth(points[points.length - 1].day)}</span>
      </div>
    </div>
  );
}

function Content() {
  const key = useSearchParams().get("k") ?? "";
  const [raw, setRaw] = useState(false);
  const query = useQuery({
    queryKey: ["observation", "study", key],
    queryFn: () => api<StudyDetail>(`/api/observation/studies/${encodeURIComponent(key)}`),
    enabled: Boolean(key),
  });
  if (!key) return <EmptyState title="Escolha um estudo na lista" />;
  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  const pct = d.target ? Math.min(100, (d.done / d.target) * 100) : 0;
  const fields = FIELDS.filter(([k]) => d.protocol[k]);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <Link href="/estudos" className="text-primary flex w-fit items-center gap-1 text-sm hover:underline">
          <ArrowLeft className="size-4" aria-hidden="true" /> Em teste
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h1 className="font-heading text-2xl font-semibold tracking-tight">{d.question_plain}</h1>
          <span className="rounded-full border px-2 py-0.5 text-xs font-semibold">{d.status_label}</span>
        </div>
        {d.why_plain && <p className="text-muted-foreground text-sm">Por que importa: {d.why_plain}</p>}
      </div>

      <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
        <h2 className="text-sm font-semibold">Andamento</h2>
        <div className="bg-muted h-2 overflow-hidden rounded-full" aria-hidden="true">
          <div className="bg-primary h-full" style={{ width: `${pct}%` }} />
        </div>
        <p className="text-sm">
          <b>{d.done}</b> de {d.target} {d.unit}
          {d.rate_per_day ? ` · ~${d.rate_per_day.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} por dia` : ""}
          {d.rate_basis ? ` (${d.rate_basis})` : ""}
          {d.detail ? ` · ${d.detail}` : ""}
        </p>
        <p className="text-sm">
          {d.ready
            ? "Resposta pronta."
            : d.eta
              ? `Resposta prevista por volta de ${fullDate(d.eta)}.`
              : "Sem previsão ainda."}
          {d.deadline ? ` Prazo final: ${fullDate(d.deadline)}.` : ""}
          {d.late ? " Neste ritmo, passa do prazo." : ""}
        </p>
        <ProgressChart d={d} />
      </section>

      <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Lock className="size-4" aria-hidden="true" /> A regra lacrada
        </h2>
        {d.judged_by_plain && (
          <p className="text-sm">
            <b>Em uma frase:</b> {d.judged_by_plain}
          </p>
        )}
        <p className="text-muted-foreground text-xs">
          {d.registered_at ? `Lacrada em ${fullDate(d.registered_at)}` : "Lacrada antes do primeiro jogo"}
          {d.protocol_hash ? ` · lacre ${d.protocol_hash.slice(0, 8)}` : ""}. Depois do lacre, nada muda: nem o tamanho,
          nem o critério, nem a regra de parada.
        </p>
        <button
          type="button"
          onClick={() => setRaw((v) => !v)}
          aria-expanded={raw}
          className="text-primary flex w-fit items-center gap-1 text-xs hover:underline"
        >
          {raw ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />} Ver o texto original do
          registro
        </button>
        {raw && (
          <dl className="grid gap-2 text-sm">
            {fields.map(([k, label]) => (
              <div key={k} className="grid gap-0.5 sm:grid-cols-[13rem_1fr] sm:gap-3">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="whitespace-pre-line">{String(d.protocol[k])}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <section className="bg-card flex flex-col gap-2 rounded-xl border p-4 text-sm">
        <h2 className="font-semibold">E depois?</h2>
        <p>
          <b>Se aprovar:</b> vira um componente que gera sinais, sempre sob o Agente de Risco e só na banca fictícia.
        </p>
        <p>
          <b>Se reprovar:</b> fica registrado como mais uma ideia testada, com a lição do porquê. Nada é apagado.
        </p>
        <p className="text-muted-foreground text-xs">
          {d.key === "user_method"
            ? "O resultado de cada entrada aparece no Diário. O placar parcial não muda a regra, o tamanho nem o critério."
            : "O resultado de cada anotação deste estudo também fica lacrado até a resposta: ver o placar parcial convida a parar cedo ou a mudar a regra no meio."}
        </p>
      </section>
    </div>
  );
}

export default function StudyPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <Content />
    </Suspense>
  );
}
