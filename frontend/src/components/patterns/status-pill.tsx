import {
  Ban,
  CheckCircle2,
  CircleDashed,
  CircleDot,
  CircleHelp,
  Clock,
  FlaskConical,
  MinusCircle,
  Pause,
  XCircle,
} from "lucide-react";

import { cn } from "@/lib/utils";

type Spec = { label: string; icon: React.ComponentType<{ className?: string }>; tone: string };

// Sempre ícone + texto: a cor nunca é a única pista (acessibilidade e modo daltonismo).
const SPECS: Record<string, Spec> = {
  ganhou: { label: "Ganhou", icon: CheckCircle2, tone: "text-up bg-up/12 border-up/30" },
  "meio ganho": { label: "Meio ganho", icon: CheckCircle2, tone: "text-up bg-up/8 border-up/25" },
  devolvida: { label: "Devolvida", icon: MinusCircle, tone: "text-muted-foreground bg-muted border-border" },
  "meia perda": { label: "Meia perda", icon: XCircle, tone: "text-down bg-down/8 border-down/25" },
  perdeu: { label: "Perdeu", icon: XCircle, tone: "text-down bg-down/12 border-down/30" },
  pendente: { label: "Pendente", icon: Clock, tone: "text-warning bg-warning/10 border-warning/30" },
  "sem odd": { label: "Sem odd", icon: Ban, tone: "text-muted-foreground bg-muted border-border" },
  approved: { label: "Aprovada", icon: CheckCircle2, tone: "text-up bg-up/12 border-up/30" },
  rejected: { label: "Reprovada", icon: XCircle, tone: "text-down bg-down/12 border-down/30" },
  insufficient: {
    label: "Amostra insuficiente",
    icon: CircleHelp,
    tone: "text-muted-foreground bg-muted border-border",
  },
  validating: { label: "Em validação", icon: FlaskConical, tone: "text-warning bg-warning/10 border-warning/30" },
  live: { label: "Ao vivo", icon: CircleDot, tone: "text-primary bg-primary/10 border-primary/30" },
  halftime: { label: "Intervalo", icon: Pause, tone: "text-warning bg-warning/10 border-warning/30" },
  finished: { label: "Encerrado", icon: CheckCircle2, tone: "text-muted-foreground bg-muted border-border" },
  scheduled: { label: "Agendado", icon: CircleDashed, tone: "text-muted-foreground bg-muted border-border" },
};

export function StatusPill({ status, label, className }: { status: string; label?: string; className?: string }) {
  const spec = SPECS[status] ?? {
    label: status,
    icon: CircleHelp,
    tone: "text-muted-foreground bg-muted border-border",
  };
  const Icon = spec.icon;
  return (
    <span
      className={cn(
        "inline-flex h-6 shrink-0 items-center gap-1 rounded-full border px-2 text-xs font-medium whitespace-nowrap",
        spec.tone,
        className,
      )}
    >
      <Icon className="size-3.5" aria-hidden="true" />
      {label ?? spec.label}
    </span>
  );
}
