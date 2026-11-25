"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { useBankroll } from "@/components/kill-switch";
import { NOTIFICATIONS_KEY } from "@/components/notification-bell";
import { api, formatUsd } from "@/lib/api";
import type { LiveOverview, LlmUsage, NotificationsView, SignalsView, TrialList } from "@/lib/types";
import { cn } from "@/lib/utils";

function Tile({
  href,
  label,
  value,
  hint,
  tone,
}: {
  href: string;
  label: string;
  value: string;
  hint?: string;
  tone?: "up" | "down";
}) {
  return (
    <Link href={href} className="hover:border-primary flex flex-col rounded-xl border p-3 transition-colors">
      <span className="text-muted-foreground text-xs">{label}</span>
      <span
        className={cn("font-heading text-lg font-semibold", tone === "up" && "text-up", tone === "down" && "text-down")}
      >
        {value}
      </span>
      {hint && <span className="text-muted-foreground text-xs">{hint}</span>}
    </Link>
  );
}

/** Painel completo: o estado de cada área num relance, cada item levando à sua tela. */
export function StatusStrip() {
  const bankroll = useBankroll();
  const live = useQuery({
    queryKey: ["live-overview"],
    queryFn: () => api<LiveOverview>("/api/live"),
    refetchInterval: 60_000,
  });
  const signals = useQuery({ queryKey: ["signals"], queryFn: () => api<SignalsView>("/api/betting/signals") });
  const usage = useQuery({ queryKey: ["llm-usage"], queryFn: () => api<LlmUsage>("/api/llm/usage") });
  const trials = useQuery({ queryKey: ["trials"], queryFn: () => api<TrialList>("/api/evaluation/trials") });
  const notes = useQuery({ queryKey: NOTIFICATIONS_KEY, queryFn: () => api<NotificationsView>("/api/notifications") });

  const b = bankroll.data;
  const track = live.data?.tracks.find((t) => t.status === "active");
  const pending = signals.data?.signals.filter((s) => s.status === "pending").length;
  return (
    <section aria-label="Resumo do sistema" className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
      <Tile
        href="/banca"
        label="Agente de Risco"
        value={b ? (b.kill_switch ? "Tudo parado" : b.can_bet ? "Liberado" : "Bloqueando") : "–"}
        hint={b ? `Modo Automático ${b.auto_mode ? "ligado" : "desligado"}` : undefined}
        tone={b ? (b.can_bet && !b.kill_switch ? "up" : "down") : undefined}
      />
      <Tile
        href="/apostas"
        label="Sinais pendentes"
        value={pending === undefined ? "–" : String(pending)}
        hint={signals.data ? `${signals.data.components.length} componente(s) aprovado(s)` : undefined}
      />
      <Tile
        href="/ao-vivo"
        label="Ao vivo"
        value={track ? `${track.home} × ${track.away}` : "Nenhum jogo"}
        hint={
          live.data?.quota_remaining != null
            ? `${live.data.quota_remaining} requisições hoje`
            : "Acompanhe um jogo em andamento"
        }
      />
      <Tile
        href="/avaliacao"
        label="N de tentativas"
        value={trials.data ? String(trials.data.trials_in_n) : "–"}
        hint="Testes, regras de alerta e observação"
      />
      <Tile
        href="/noticias"
        label="Claude no mês"
        value={usage.data ? formatUsd(usage.data.spent_usd) : "–"}
        hint={usage.data ? `de ${formatUsd(usage.data.monthly_budget_usd)}` : undefined}
      />
      <Tile
        href="/configuracoes/notificacoes"
        label="Notificações"
        value={notes.data ? `${notes.data.unread} nova(s)` : "–"}
        hint="O sininho fica no topo"
      />
    </section>
  );
}
