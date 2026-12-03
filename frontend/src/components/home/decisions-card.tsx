"use client";

import { Clock } from "lucide-react";
import Link from "next/link";

import { inTime, useClock, useToday } from "@/components/home/use-today";
import { Skeleton } from "@/components/ui/skeleton";
import { kickoffTime, type Moment } from "@/lib/games";
import { cn } from "@/lib/utils";

const STATE: Record<Moment["state"], string> = {
  done: "feito",
  running: "acontecendo agora",
  next: "",
  late: "atrasada",
  missed: "não saiu",
  none: "não decide",
};

function MomentText({ m, now }: { m: Moment; now: number | null }) {
  const approx = m.key === "lineup" || m.key === "props" ? "~" : "";
  const eta = m.state === "next" ? inTime(m.at, now) : "";
  return (
    <span>
      <span className="font-semibold tabular-nums">
        {approx}
        {kickoffTime(m.at)}
      </span>{" "}
      {m.label}
      {m.home && (
        <>
          {" — "}
          <Link href={`/jogo?id=${m.match_id}`} className="hover:underline">
            {m.home} × {m.away}
          </Link>
        </>
      )}
      {eta && <span className="text-muted-foreground"> · {eta}</span>}
      {STATE[m.state] && (
        <span className={cn(m.state === "late" ? "text-warning" : "text-muted-foreground")}> · {STATE[m.state]}</span>
      )}
    </span>
  );
}

/** O que o sistema vai decidir hoje e quando, pelas regras fixas. Descritivo: diz o que acontece, não o que apostar. */
export function DecisionsCard() {
  const query = useToday();
  const now = useClock();
  if (query.isPending) return <Skeleton className="h-28 rounded-xl" />;
  if (!query.data) return null;
  const { agenda } = query.data;
  const next = agenda.next[0];
  const rest = agenda.later.filter((m) => m !== next && !(next && m.key === next.key && m.match_id === next.match_id));
  const c = agenda.counts;
  return (
    <section
      className="bg-card flex flex-col gap-2 rounded-xl border p-4 text-sm"
      aria-label="Decisões do sistema hoje"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold">
          <Clock className="text-primary size-4" aria-hidden="true" /> Decisões do sistema hoje
        </h2>
        <span className="text-muted-foreground text-[11px]">descritivo, não é recomendação</span>
      </div>
      {next ? (
        <p>
          <span className="text-muted-foreground mr-1.5 inline-block w-16 text-xs">Próxima</span>
          <MomentText m={next} now={now} />
        </p>
      ) : (
        <p className="text-muted-foreground">
          Nenhuma decisão pendente hoje: os jogos do dia já começaram ou acabaram.
        </p>
      )}
      {rest.length > 0 && (
        <div className="flex gap-1.5">
          <span className="text-muted-foreground w-16 shrink-0 text-xs leading-5">Depois</span>
          <ul className="flex flex-col gap-0.5 text-xs leading-5">
            {rest.slice(0, 5).map((m) => (
              <li key={`${m.match_id}-${m.key}`}>
                <MomentText m={m} now={now} />
              </li>
            ))}
            {rest.length > 5 && <li className="text-muted-foreground">e mais {rest.length - 5} momento(s)</li>}
          </ul>
        </div>
      )}
      <p className="text-xs">
        <span className="text-muted-foreground mr-1.5 inline-block w-16">Registradas</span>
        Diário {c.journal} · Estudos {c.study} <span className="text-muted-foreground">(lacradas)</span> · Múltiplas{" "}
        {c.multiple}
        <Link href="/entradas" className="text-primary ml-2 hover:underline">
          anotações ›
        </Link>
      </p>
      {agenda.waiting.length > 0 && (
        <p className="text-xs">
          <span className="text-muted-foreground mr-1.5 inline-block w-16">Esperando</span>
          {agenda.waiting.map((w, i) => (
            <span key={`${w.match_id}-${w.label}`} className={cn(w.state === "late" && "text-warning")}>
              {i > 0 && " · "}
              {w.label.toLowerCase()} de {w.home} × {w.away}
              {w.state === "late" ? " (atrasada)" : ""}
            </span>
          ))}
        </p>
      )}
      <p className="text-muted-foreground border-t pt-2 text-[11px] leading-relaxed">
        Horários das regras fixas: o Diário pré-live e os estudos de linhas congelam a decisão 70 min antes do apito; a
        escalação é buscada a cada 5 min a partir de 50 min antes (costuma sair entre 20 e 40 min antes); o estudo dos
        chutes do jogador decide com ela. Se algo atrasar, aparece aqui como &quot;atrasada&quot;.
      </p>
    </section>
  );
}
