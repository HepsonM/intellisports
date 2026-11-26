"use client";

import { cn } from "@/lib/utils";

export type ChipOption<T extends string | number> = { value: T; label: React.ReactNode; count?: number };

/** Fichas de escolha única (filtros, formato, ordem), com `aria-pressed` e rolagem lateral no celular. */
export function Chips<T extends string | number>({
  options,
  value,
  onChange,
  label,
  size = "md",
  className,
}: {
  options: ChipOption<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  size?: "sm" | "md";
  className?: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn("flex max-w-full [scrollbar-width:none] gap-1.5 overflow-x-auto pb-0.5", className)}
    >
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={String(o.value)}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(o.value)}
            className={cn(
              "focus-visible:ring-ring/50 inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 whitespace-nowrap transition-colors outline-none focus-visible:ring-3",
              size === "sm" ? "h-8 text-xs" : "h-9 text-sm",
              active ? "bg-primary text-primary-foreground border-primary" : "hover:bg-muted",
            )}
          >
            {o.label}
            {o.count !== undefined && (
              <span
                className={cn(
                  "rounded-full px-1.5 text-[11px] tabular-nums",
                  active ? "bg-primary-foreground/15" : "bg-muted text-muted-foreground",
                )}
              >
                {o.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
