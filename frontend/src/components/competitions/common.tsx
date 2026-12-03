"use client";

import { cn } from "@/lib/utils";

/** Peças comuns da tela Competições (redesenho de 02/12/2026). */

export const TZ = "America/Sao_Paulo";

export const num = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: d });
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);

/** "qua 02/12 21:30" (Brasília), numa linha só. */
export function when(iso: string) {
  const d = new Date(iso);
  const day = d
    .toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit", timeZone: TZ })
    .replace(".", "")
    .replace(",", "");
  const time = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: TZ });
  return `${day} ${time}`;
}

export function dayShort(isoDate: string) {
  return new Date(`${isoDate}T12:00:00-03:00`)
    .toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" })
    .replace(".", "");
}

/** Cabeçalho de coluna que ordena a tabela ao toque. */
export function SortHead<K extends string>({
  k,
  label,
  sort,
  onSort,
  className,
}: {
  k: K;
  label: string;
  sort: K;
  onSort: (k: K) => void;
  className?: string;
}) {
  return (
    <th className={cn("px-2 py-2 font-normal", className)}>
      <button
        type="button"
        onClick={() => onSort(k)}
        className={cn("hover:text-foreground", sort === k && "text-foreground font-medium")}
      >
        {label}
        {sort === k ? " ↓" : ""}
      </button>
    </th>
  );
}

/** Diferença contra uma referência, sem cor de "bom" ou "ruim": só para cima ou para baixo. */
export function Delta({
  value,
  base,
  digits = 2,
  asPct = false,
}: {
  value: number | null | undefined;
  base: number | null | undefined;
  digits?: number;
  asPct?: boolean;
}) {
  if (value === null || value === undefined || base === null || base === undefined) return null;
  const diff = value - base;
  if (Math.abs(diff) < (asPct ? 0.005 : 0.005)) return <span className="text-muted-foreground">=</span>;
  const text = asPct
    ? `${Math.round(Math.abs(diff) * 100)} pts`
    : Math.abs(diff).toLocaleString("pt-BR", { maximumFractionDigits: digits });
  return (
    <span className="text-muted-foreground">
      {diff > 0 ? "↑" : "↓"} {text}
    </span>
  );
}
