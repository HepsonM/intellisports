"use client";

import { useQuery } from "@tanstack/react-query";

import { useBankroll } from "@/components/kill-switch";
import { NOTIFICATIONS_KEY } from "@/components/notification-bell";
import { api, formatUsd } from "@/lib/api";
import type { LiveOverview, LlmUsage, NotificationsView, SignalsView, TrialList } from "@/lib/types";
import { MetricCard } from "@/components/patterns/metric-card";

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
      <MetricCard
        size="sm"
        href="/banca"
        label="Agente de Risco"
        value={b ? (b.kill_switch ? "Tudo parado" : b.can_bet ? "Liberado" : "Bloqueando") : "–"}
        hint={b ? `Modo Automático ${b.auto_mode ? "ligado" : "desligado"}` : undefined}
        tone={b ? (b.can_bet && !b.kill_switch ? "up" : "down") : undefined}
      />
      <MetricCard
        size="sm"
        href="/apostas"
        label="Sinais pendentes"
        value={pending === undefined ? "–" : String(pending)}
        hint={signals.data ? `${signals.data.components.length} componente(s) aprovado(s)` : undefined}
      />
      <MetricCard
        size="sm"
        href="/ao-vivo"
        label="Ao vivo"
        value={track ? `${track.home} × ${track.away}` : "Nenhum jogo"}
        hint={
          live.data?.quota_remaining != null
            ? `${live.data.quota_remaining} requisições hoje`
            : "Acompanhe um jogo em andamento"
        }
      />
      <MetricCard
        size="sm"
        href="/avaliacao"
        label="N de tentativas"
        value={trials.data ? String(trials.data.trials_in_n) : "–"}
        hint="Testes, regras de alerta e observação"
      />
      <MetricCard
        size="sm"
        href="/noticias"
        label="Claude no mês"
        value={usage.data ? formatUsd(usage.data.spent_usd) : "–"}
        hint={usage.data ? `de ${formatUsd(usage.data.monthly_budget_usd)}` : undefined}
      />
      <MetricCard
        size="sm"
        href="/configuracoes/notificacoes"
        label="Notificações"
        value={notes.data ? `${notes.data.unread} nova(s)` : "–"}
        hint="O sininho fica no topo"
      />
    </section>
  );
}
