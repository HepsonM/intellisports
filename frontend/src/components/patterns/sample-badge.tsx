import { cn } from "@/lib/utils";

/**
 * Tamanho da amostra diante do mínimo para levar a sério (regra 8, honestidade): abaixo do mínimo, em âmbar, com o
 * aviso de que é ruído; no mínimo ou acima, discreto.
 */
export function SampleBadge({
  n,
  min,
  unit = "entradas",
  className,
}: {
  n: number;
  min: number;
  unit?: string;
  className?: string;
}) {
  const enough = n >= min;
  return (
    <span
      title={
        enough ? `Amostra mínima atingida (${min} ${unit})` : `Abaixo de ${min} ${unit}, o resultado ainda é ruído`
      }
      className={cn(
        "inline-flex h-5 items-center rounded-full border px-1.5 text-[11px] font-medium whitespace-nowrap tabular-nums",
        enough ? "text-muted-foreground border-border" : "text-warning border-warning/40 bg-warning/10",
        className,
      )}
    >
      {n} de {min}
      {enough ? " ✓" : ""}
    </span>
  );
}
