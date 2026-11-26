import { Info, Scale, TriangleAlert } from "lucide-react";

import { cn } from "@/lib/utils";

const TONES = {
  info: { icon: Info, className: "border-border bg-muted/40" },
  honest: { icon: Scale, className: "border-primary/30 bg-primary/5" }, // avisos de honestidade (regra 8)
  warning: { icon: TriangleAlert, className: "border-warning/40 bg-warning/8" },
} as const;

/** Aviso curto com ícone, para o que hoje fica escondido em parágrafos longos. */
export function Callout({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: keyof typeof TONES;
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}) {
  const spec = TONES[tone];
  const Icon = spec.icon;
  return (
    <div className={cn("flex gap-2.5 rounded-xl border p-3 text-sm", spec.className, className)}>
      <Icon
        className={cn("mt-0.5 size-4 shrink-0", tone === "warning" ? "text-warning" : "text-primary")}
        aria-hidden="true"
      />
      <div className="min-w-0">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className="text-muted-foreground leading-relaxed">{children}</div>}
      </div>
    </div>
  );
}
