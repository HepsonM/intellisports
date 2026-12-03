"use client";

import { ChevronDown, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useToday } from "@/components/home/use-today";
import type { TodayView } from "@/lib/games";
import { cn } from "@/lib/utils";

const units = (x: number) => `${x > 0 ? "+" : ""}${x.toFixed(2).replace(".", ",")} u`;

function Origin({ title, d }: { title: string; d: TodayView["yesterday"]["journal"] }) {
  if (d.total === 0) return null;
  return (
    <div className="flex flex-col gap-1">
      <p className="text-xs">
        <b>{title}:</b> {d.total} anotaç{d.total === 1 ? "ão" : "ões"}
        {d.settled > 0 && (
          <>
            {" "}
            · acertou {d.wins} de {d.settled}{" "}
            <span className="text-muted-foreground">(a casa esperava {String(d.expected_wins).replace(".", ",")})</span>{" "}
            · <span className={cn(d.units > 0 ? "text-up" : d.units < 0 ? "text-down" : "")}>{units(d.units)}</span>
          </>
        )}
        {d.pending > 0 && <span className="text-muted-foreground"> · {d.pending} aguardando o fim</span>}
      </p>
      <ul className="text-muted-foreground flex flex-col gap-0.5 pl-3 text-[11px]">
        {d.items.map((e) => (
          <li key={e.id}>
            <Link href={`/jogo?id=${e.match_id}`} className="hover:underline">
              {e.home} × {e.away}
            </Link>{" "}
            · {e.market_label}: {e.selection_label}
            {e.odd ? ` a ${e.odd.toFixed(2).replace(".", ",")}` : ""}
            {e.result_text ? ` · ${e.result_text}` : ""}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** O dia anterior, recolhido: só o Diário e as Múltiplas (descritivos, resultado à mostra). Estudos só em contagem,
 * porque o resultado deles fica lacrado até a regra de parada. */
export function YesterdayCard() {
  const [open, setOpen] = useState(false);
  const query = useToday();
  const y = query.data?.yesterday;
  if (!y) return null;
  const total = y.journal.total + y.multiple.total + y.studies;
  return (
    <section className="bg-card rounded-xl border text-sm">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left"
      >
        {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        <span className="font-semibold">Ontem</span>
        <span className="text-muted-foreground text-xs">
          {total === 0
            ? "nenhuma anotação"
            : `Diário ${y.journal.total} · Múltiplas ${y.multiple.total} · Estudos ${y.studies} (lacradas)`}
        </span>
      </button>
      {open && (
        <div className="flex flex-col gap-3 border-t px-4 py-3">
          {y.journal.total + y.multiple.total === 0 && (
            <p className="text-muted-foreground text-xs">Nenhuma anotação do Diário ou de múltipla ontem.</p>
          )}
          <Origin title="Diário pré-live" d={y.journal} />
          <Origin title="Múltiplas" d={y.multiple} />
          {y.studies > 0 && (
            <p className="text-muted-foreground text-xs">
              Estudos: {y.studies} entradas registradas. O resultado delas só abre na regra de parada de cada estudo.
            </p>
          )}
          <p className="text-muted-foreground text-[11px]">
            Um dia não prova nada: o acerto contra o que a casa esperava só diz algo com centenas de anotações.{" "}
            <Link href="/resultados" className="text-primary hover:underline">
              Resultados ›
            </Link>
          </p>
        </div>
      )}
    </section>
  );
}
