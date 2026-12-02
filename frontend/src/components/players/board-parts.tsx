"use client";

import { cn } from "@/lib/utils";

/** Peças comuns da tela Jogadores (abas Jogos e Explorar), 01/12/2026. */

export const BOARD_STATS = [
  { key: "shots", label: "Chutes" },
  { key: "shots_on", label: "Chutes no gol" },
  { key: "fouls_committed", label: "Faltas cometidas" },
  { key: "fouls_drawn", label: "Faltas sofridas" },
  { key: "tackles", label: "Desarmes" },
  { key: "saves", label: "Defesas" },
  { key: "yellow", label: "Cartão amarelo" },
  { key: "goals", label: "Gols" },
  { key: "assists", label: "Assistências" },
] as const;
export type StatKey = (typeof BOARD_STATS)[number]["key"];
export const RARE_STATS = new Set<string>(["yellow", "goals", "assists"]);

export const POSITIONS = [
  { value: "all", label: "Todas" },
  { value: "F", label: "Atacantes" },
  { value: "M", label: "Meias" },
  { value: "D", label: "Defensores" },
  { value: "G", label: "Goleiros" },
] as const;
export const POS_SHORT: Record<string, string> = { F: "ATA", M: "MEI", D: "DEF", G: "GOL" };

export const num = (v: number | null | undefined, d = 1) =>
  v === null || v === undefined ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: d });
export const pct = (v: number) => `${Math.round(v * 100)}%`;
/** Linha "1.5" → "2+" (N ou mais). */
export const lineShort = (line: number) => `${Math.floor(line) + 1}+`;

/**
 * Mini barras dos últimos jogos (mais antigo à esquerda). Cinza claro = entrou do banco; traço = a fonte não mediu.
 * A linha tracejada marca a linha escolhida (ex.: 2+), só para ler quantas vezes ele chegou lá.
 */
export function FormBars({
  values,
  starters,
  line,
  className,
}: {
  values: (number | null)[];
  starters?: boolean[];
  line?: number;
  className?: string;
}) {
  const measured = values.filter((v): v is number => v !== null);
  const max = Math.max(1, ...measured, line !== undefined ? Math.floor(line) + 1 : 0);
  const label = values.map((v) => (v === null ? "não medido" : String(v))).join(", ");
  return (
    <div
      className={cn("relative flex h-7 w-24 shrink-0 items-end gap-px", className)}
      role="img"
      aria-label={`Últimos jogos: ${label}`}
    >
      {line !== undefined && (
        <span
          className="border-muted-foreground/50 pointer-events-none absolute inset-x-0 border-t border-dashed"
          style={{ bottom: `${((Math.floor(line) + 1) / max) * 100}%` }}
          aria-hidden="true"
        />
      )}
      {values.map((v, i) => (
        <span
          key={i}
          className={cn(
            "flex-1 rounded-t-sm",
            v === null ? "bg-muted h-px" : starters && !starters[i] ? "bg-muted-foreground/35" : "bg-primary/60",
          )}
          style={v === null ? undefined : { height: `${Math.max(v ? (v / max) * 100 : 0, v ? 8 : 3)}%` }}
          title={v === null ? "não medido" : String(v)}
        />
      ))}
    </div>
  );
}

/** "6 de 10" a partir da forma: quantas vezes passou da linha nos jogos medidos. */
export function hitText(values: (number | null)[], line: number) {
  const measured = values.filter((v): v is number => v !== null);
  if (!measured.length) return "–";
  return `${measured.filter((v) => v > line).length} de ${measured.length}`;
}

export const RARE_NOTE =
  "Evento raro: no histórico, o modelo exagera as chances mais altas (quando diz 30%, sai uns 20%). Leia com cuidado.";
export const NOT_A_TIP =
  "É estudo, não dica: ordenar só organiza a lista, e nenhuma odd aparece aqui. O modelo de jogadores é calibrado no histórico, mas ainda não provou valor contra a casa (o teste está em Estudos).";
