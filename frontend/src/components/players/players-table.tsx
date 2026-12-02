"use client";

import Link from "next/link";
import { useState } from "react";

import { cn } from "@/lib/utils";

import { FormBars, lineShort, num, pct, POS_SHORT } from "./board-parts";

/** Uma linha da tabela de jogadores de um jogo (aba Jogos de Jogadores e aba Jogadores da página do jogo). */
export type TableRow = {
  player_id: number;
  name: string;
  position: string;
  side: "home" | "away";
  team: string;
  p_start: number;
  confirmed: boolean | null;
  expected: number;
  lines: Record<string, number>;
  form?: (number | null)[];
  form_starter?: boolean[];
  played?: boolean | null;
  actual?: number | null;
};

type Sort = "expected" | "start" | "name";

/**
 * Tabela única com os dois times (nome do time na cor de cada lado), ordenada pelo esperado na estatística escolhida.
 * Mostra os primeiros `limit` e um botão para ver todos. Ordenar só organiza a lista: não é dica.
 */
export function PlayersTable({
  rows,
  lines,
  finished = false,
  limit = 12,
}: {
  rows: TableRow[];
  lines: number[];
  finished?: boolean;
  limit?: number;
}) {
  const [sort, setSort] = useState<Sort>("expected");
  const [all, setAll] = useState(false);
  const sorted = [...rows].sort((a, b) => {
    if (sort === "name") return a.name.localeCompare(b.name);
    if (sort === "start") return Number(b.confirmed === true) - Number(a.confirmed === true) || b.p_start - a.p_start;
    return b.expected - a.expected || b.p_start - a.p_start;
  });
  const shown = all ? sorted : sorted.slice(0, limit);
  const hasForm = rows.some((r) => r.form && r.form.length);
  const head = (key: Sort, label: string, className?: string) => (
    <th className={cn("pr-3 font-normal", className)}>
      <button
        type="button"
        onClick={() => setSort(key)}
        className={cn("hover:text-foreground", sort === key && "text-foreground font-medium")}
      >
        {label}
        {sort === key ? " ↓" : ""}
      </button>
    </th>
  );
  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[620px] text-sm">
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b text-left">
              {head("name", "Jogador", "py-1.5")}
              {head("start", "Titular?")}
              {head("expected", "Esperado", "text-right")}
              {lines.map((l) => (
                <th key={l} className="pr-3 text-right font-normal">
                  {lineShort(l)}
                </th>
              ))}
              {hasForm && <th className="pr-3 font-normal">Últimos 10</th>}
              {finished && <th className="text-right font-normal">Fez</th>}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr
                key={r.player_id}
                className={cn("border-b last:border-0", r.confirmed === false && "text-muted-foreground")}
              >
                <td className="max-w-64 py-1.5 pr-3">
                  <Link href={`/jogadores?id=${r.player_id}`} className="font-medium hover:underline">
                    {r.name}
                  </Link>
                  <span className={cn("ml-1.5 text-xs", r.side === "home" ? "text-home" : "text-away")}>{r.team}</span>
                  <span className="text-muted-foreground ml-1 text-xs">· {POS_SHORT[r.position] ?? r.position}</span>
                </td>
                <td className="text-muted-foreground pr-3 text-xs whitespace-nowrap tabular-nums">
                  {r.confirmed === true ? (
                    <span className="text-foreground font-semibold">confirmado</span>
                  ) : r.confirmed === false ? (
                    "banco ou fora"
                  ) : (
                    pct(r.p_start)
                  )}
                </td>
                <td className="pr-3 text-right font-semibold tabular-nums">{num(r.expected, 1)}</td>
                {lines.map((l) => (
                  <td key={l} className="pr-3 text-right tabular-nums">
                    {r.lines[String(l)] !== undefined ? pct(r.lines[String(l)]) : "–"}
                  </td>
                ))}
                {hasForm && (
                  <td className="pr-3">
                    {r.form && r.form.length ? <FormBars values={r.form} starters={r.form_starter} /> : null}
                  </td>
                )}
                {finished && (
                  <td className="text-right font-semibold tabular-nums">
                    {r.played === false ? (
                      <span className="text-muted-foreground text-xs font-normal">não jogou</span>
                    ) : (
                      num(r.actual, 0)
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sorted.length > limit && (
        <button type="button" onClick={() => setAll(!all)} className="text-primary w-fit text-xs hover:underline">
          {all ? "Mostrar só os primeiros" : `Ver todos (${sorted.length})`}
        </button>
      )}
    </div>
  );
}
