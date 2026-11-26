"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { NOTIFICATIONS_KEY } from "@/components/notification-bell";
import { ErrorState, LoadingState } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { NotificationsView } from "@/lib/types";

export default function NotificationSettingsPage() {
  const client = useQueryClient();
  const [message, setMessage] = useState<string | null>(null);
  const query = useQuery({ queryKey: NOTIFICATIONS_KEY, queryFn: () => api<NotificationsView>("/api/notifications") });
  const save = useMutation({
    mutationFn: (body: { muted_kinds: string[]; browser: boolean }) =>
      api<NotificationsView>("/api/notifications/settings", { method: "PUT", body }),
    onSuccess: (data) => {
      client.setQueryData(NOTIFICATIONS_KEY, data);
      setMessage("Salvo.");
    },
    onError: (e) => setMessage(e.message),
  });

  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const data = query.data;
  const muted = data.kinds.filter((k) => k.muted).map((k) => k.id);

  async function toggleBrowser(on: boolean) {
    setMessage(null);
    if (on && typeof window !== "undefined" && "Notification" in window) {
      const permission = await window.Notification.requestPermission();
      if (permission !== "granted") {
        setMessage("O navegador não deu permissão. Libere as notificações deste site nas configurações dele.");
        return;
      }
    }
    save.mutate({ muted_kinds: muted, browser: on });
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={Bell}
        title="Notificações"
        summary="O que o sininho avisa. Só do que já aconteceu."
        about={
          <>
            O sininho no topo mostra o que aconteceu: alertas ao vivo, apostas no papel, vetos e pausas do Agente de
            Risco, componentes desligados. Nenhuma notificação avisa de &quot;oportunidade&quot;: só do que já
            aconteceu.
          </>
        }
      />
      <Card>
        <CardHeader>
          <CardTitle>O que avisar</CardTitle>
          <CardDescription>Desmarque o que não quiser receber.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          {data.kinds.map((k) => (
            <label key={k.id} className="flex min-h-11 items-start gap-3 rounded-lg border p-3 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 size-4"
                checked={!k.muted}
                disabled={save.isPending}
                onChange={(e) =>
                  save.mutate({
                    muted_kinds: e.target.checked ? muted.filter((m) => m !== k.id) : [...muted, k.id],
                    browser: data.browser,
                  })
                }
              />
              <span>
                <span className="font-medium">{k.label}</span>
                <span className="text-muted-foreground block text-xs">{k.explain}</span>
              </span>
            </label>
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Aviso do navegador</CardTitle>
          <CardDescription>
            Mostra um aviso do sistema operacional quando chega notificação nova, enquanto a aba do IntelliSports
            estiver aberta. Telegram e WhatsApp podem entrar depois, lendo as mesmas notificações.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          <label className="flex min-h-11 items-center gap-3 text-sm">
            <input
              type="checkbox"
              className="size-4"
              checked={data.browser}
              disabled={save.isPending}
              onChange={(e) => toggleBrowser(e.target.checked)}
            />
            Avisar pelo navegador
          </label>
          {message && (
            <p role="status" className="text-muted-foreground text-sm">
              {message}
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
