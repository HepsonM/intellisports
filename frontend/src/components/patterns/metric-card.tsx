import Link from "next/link";

import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const TONES = {
  neutral: "",
  up: "text-up",
  down: "text-down",
  warning: "text-warning",
  primary: "text-primary",
} as const;

export type MetricTone = keyof typeof TONES;

/** Cartão de número: rótulo, valor grande, dica opcional e, com `href`, leva à tela do detalhe. */
export function MetricCard({
  label,
  value,
  hint,
  tone = "neutral",
  href,
  size = "md",
  loading = false,
  children,
  className,
}: {
  label: React.ReactNode;
  value?: React.ReactNode;
  hint?: React.ReactNode;
  tone?: MetricTone;
  href?: string;
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  children?: React.ReactNode;
  className?: string;
}) {
  const body = (
    <>
      <span className="text-muted-foreground text-xs font-medium">{label}</span>
      {loading ? (
        <Skeleton className={cn("mt-1", size === "lg" ? "h-8 w-28" : "h-6 w-20")} />
      ) : (
        <span
          className={cn(
            "font-heading font-semibold tracking-tight tabular-nums",
            size === "lg" ? "text-3xl" : size === "md" ? "text-2xl" : "text-lg",
            TONES[tone],
          )}
        >
          {value}
        </span>
      )}
      {hint && !loading && <span className="text-muted-foreground text-xs">{hint}</span>}
      {children}
    </>
  );
  const classes = cn("bg-card flex min-w-0 flex-col gap-0.5 rounded-xl border p-3", className);
  if (href) {
    return (
      <Link href={href} className={cn(classes, "hover:border-primary/60 hover:bg-surface-2 transition-colors")}>
        {body}
      </Link>
    );
  }
  return <div className={classes}>{body}</div>;
}
