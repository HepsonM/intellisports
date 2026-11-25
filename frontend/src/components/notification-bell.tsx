"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { api, formatDateTime } from "@/lib/api";
import type { NotificationsView } from "@/lib/types";
import { cn } from "@/lib/utils";

export const NOTIFICATIONS_KEY = ["notifications"] as const;

/** Sininho: últimas notificações, marcar como lidas e, se ligado, aviso do navegador para as novas. */
export function NotificationBell() {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const seen = useRef<number | null>(null);
  const query = useQuery({
    queryKey: NOTIFICATIONS_KEY,
    queryFn: () => api<NotificationsView>("/api/notifications"),
    refetchInterval: 30_000,
  });
  const readAll = useMutation({
    mutationFn: () => api<NotificationsView>("/api/notifications/read-all", { method: "POST" }),
    onSuccess: (data) => client.setQueryData(NOTIFICATIONS_KEY, data),
  });

  // Aviso do navegador só para notificações novas desde a última busca (nunca para as antigas ao abrir a página).
  useEffect(() => {
    const data = query.data;
    if (!data) return;
    const newest = data.items[0]?.id ?? 0;
    if (seen.current !== null && data.browser && typeof window !== "undefined" && "Notification" in window) {
      const fresh = data.items.filter((n) => n.id > (seen.current ?? 0) && !n.read);
      if (window.Notification.permission === "granted")
        for (const n of fresh.slice(0, 3)) new window.Notification(n.title, { body: n.body });
    }
    seen.current = Math.max(seen.current ?? 0, newest);
  }, [query.data]);

  const data = query.data;
  if (!data) return null;
  return (
    <div className="relative">
      <Button
        variant="ghost"
        size="icon-lg"
        aria-label={`Notificações${data.unread ? `: ${data.unread} não lida(s)` : ""}`}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <Bell aria-hidden="true" />
        {data.unread > 0 && (
          <span className="bg-down absolute top-1 right-1 min-w-4 rounded-full px-1 text-[10px] leading-4 font-bold text-white">
            {data.unread > 9 ? "9+" : data.unread}
          </span>
        )}
      </Button>
      {open && (
        <div
          role="dialog"
          aria-label="Notificações"
          className="bg-popover absolute right-0 z-50 mt-2 flex max-h-[70vh] w-[min(24rem,90vw)] flex-col rounded-xl border shadow-lg"
        >
          <div className="flex items-center justify-between border-b p-3">
            <p className="font-medium">Notificações</p>
            <div className="flex gap-1">
              <Button variant="ghost" className="h-9 text-xs" onClick={() => readAll.mutate()} disabled={!data.unread}>
                Marcar como lidas
              </Button>
              <Link
                href="/configuracoes/notificacoes"
                onClick={() => setOpen(false)}
                className="text-primary flex h-9 items-center px-2 text-xs underline-offset-4 hover:underline"
              >
                Ajustes
              </Link>
            </div>
          </div>
          <ul className="flex-1 divide-y overflow-y-auto">
            {data.items.length === 0 && <li className="text-muted-foreground p-4 text-sm">Nada por aqui ainda.</li>}
            {data.items.map((n) => (
              <li key={n.id} className={cn("p-3 text-sm", !n.read && "bg-accent-soft/30")}>
                <Link href={n.link ?? "/"} onClick={() => setOpen(false)} className="flex flex-col gap-0.5">
                  <span className="font-medium">{n.title}</span>
                  {n.body && <span className="text-muted-foreground text-xs">{n.body}</span>}
                  <span className="text-muted-foreground text-[11px]">{formatDateTime(n.created_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
