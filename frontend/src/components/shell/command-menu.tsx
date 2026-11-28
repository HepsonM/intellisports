"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import { Bell, Contrast, Moon, OctagonX, Radio, Search, Sun } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { TeamLogo } from "@/components/explore/parts";
import { BANKROLL_KEY } from "@/components/kill-switch";
import { api } from "@/lib/api";
import type { ClubItem } from "@/lib/explore";
import { LEAGUE_NAMES } from "@/lib/football";
import { NAV_GROUPS } from "@/lib/nav";
import { usePrefs } from "@/lib/stores";
import type { Bankroll, LiveBoard } from "@/lib/types";

const ITEM =
  "flex min-h-10 cursor-pointer items-center gap-2.5 rounded-md px-2.5 text-sm outline-none data-[selected=true]:bg-muted";
const GROUP =
  "[&_[cmdk-group-heading]]:text-muted-foreground [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase";

/**
 * Busca e atalhos (Ctrl+K / ⌘K): ir para qualquer tela, achar um jogo ao vivo pelo time, abrir as regras, trocar o
 * tema e "Parar tudo". Retomar depois de parar continua só pelo botão, com confirmação (parar é fácil; voltar,
 * deliberado).
 */
export function CommandMenu() {
  const router = useRouter();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const clubs = useQuery({
    queryKey: ["explore", "search", search.trim().toLowerCase()],
    queryFn: () => api<ClubItem[]>(`/api/explore/search?q=${encodeURIComponent(search.trim())}`),
    enabled: open && search.trim().length >= 2,
    staleTime: 60_000,
  });
  const { theme, toggleTheme, toggleColorblind } = usePrefs();
  const board = useQuery({
    queryKey: ["live-board"],
    queryFn: () => api<LiveBoard>("/api/live/board"),
    enabled: open,
  });
  const stop = useMutation({
    mutationFn: () => api<Bankroll>("/api/betting/bankroll/kill-switch", { method: "POST", body: { active: true } }),
    onSuccess: (data) => {
      client.setQueryData(BANKROLL_KEY, data);
      toast.warning("Tudo parado", { description: "Nenhuma aposta no papel até você retomar." });
    },
    onError: (e) => toast.error('Não foi possível "Parar tudo"', { description: e.message }),
  });

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        setOpen((v) => !v);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function run(action: () => void) {
    setOpen(false);
    setSearch("");
    action();
  }

  const live = (board.data?.rows ?? []).filter((r) => r.status !== "finished");

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger
        aria-label="Buscar telas, jogos e ações (Ctrl+K)"
        className="text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-ring/50 inline-flex h-9 items-center gap-2 rounded-lg border px-2.5 text-sm outline-none focus-visible:ring-3"
      >
        <Search className="size-4" aria-hidden="true" />
        <span className="hidden md:inline">Buscar</span>
        <kbd className="bg-muted hidden rounded px-1.5 text-[10px] font-medium md:inline">Ctrl K</kbd>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/50 transition-opacity data-[ending-style]:opacity-0 data-[starting-style]:opacity-0" />
        <Dialog.Popup className="bg-popover text-popover-foreground fixed top-[12vh] left-1/2 z-50 w-[min(92vw,560px)] -translate-x-1/2 overflow-hidden rounded-xl border shadow-2xl transition-[opacity,scale] data-[ending-style]:scale-95 data-[ending-style]:opacity-0 data-[starting-style]:scale-95 data-[starting-style]:opacity-0">
          <Dialog.Title className="sr-only">Buscar</Dialog.Title>
          <Command label="Buscar telas, jogos e ações" loop>
            <div className="flex items-center gap-2 border-b px-3">
              <Search className="text-muted-foreground size-4" aria-hidden="true" />
              <Command.Input
                autoFocus
                value={search}
                onValueChange={setSearch}
                placeholder="Tela, time ou ação..."
                className="h-12 w-full bg-transparent text-sm outline-none"
              />
            </div>
            <Command.List className="max-h-[60vh] overflow-y-auto p-1.5">
              <Command.Empty className="text-muted-foreground px-3 py-6 text-center text-sm">
                Nada encontrado.
              </Command.Empty>
              {live.length > 0 && (
                <Command.Group heading="Jogos de agora" className={GROUP}>
                  {live.slice(0, 30).map((r) => (
                    <Command.Item
                      key={r.match_id}
                      value={`jogo ${r.home} ${r.away} ${LEAGUE_NAMES[r.league] ?? r.league}`}
                      onSelect={() => run(() => router.push(`/jogo?id=${r.match_id}&aba=aovivo`))}
                      className={ITEM}
                    >
                      <Radio className="text-primary size-4" aria-hidden="true" />
                      <span className="truncate">
                        {r.home} {r.status === "live" ? `${r.home_goals ?? 0} × ${r.away_goals ?? 0}` : "×"} {r.away}
                      </span>
                      <span className="text-muted-foreground ml-auto shrink-0 text-xs">
                        {r.status === "live" ? `${r.minute ?? "–"}'` : "em breve"}
                      </span>
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
              {(clubs.data ?? []).length > 0 && (
                <Command.Group heading="Clubes" className={GROUP}>
                  {clubs.data!.map((c) => (
                    <Command.Item
                      key={c.id}
                      value={`clube ${c.name} ${search}`}
                      onSelect={() => run(() => router.push(`/clubes?id=${c.id}`))}
                      className={ITEM}
                    >
                      <TeamLogo apiId={c.api_id} name={c.name} size={18} />
                      {c.name}
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
              {NAV_GROUPS.map((group) => (
                <Command.Group key={group.title} heading={group.title} className={GROUP}>
                  {group.items.map((item) => {
                    const Icon = item.icon;
                    return (
                      <Command.Item
                        key={item.href}
                        value={`tela ${item.label}`}
                        onSelect={() => run(() => router.push(item.href))}
                        className={ITEM}
                      >
                        <Icon className="size-4" />
                        {item.label}
                      </Command.Item>
                    );
                  })}
                </Command.Group>
              ))}
              <Command.Group heading="Ações" className={GROUP}>
                <Command.Item
                  value="buscar jogador perfil"
                  onSelect={() => run(() => router.push("/jogadores"))}
                  className={ITEM}
                >
                  <Search className="size-4" aria-hidden="true" />
                  Buscar jogador
                </Command.Item>
                <Command.Item
                  value="regras de alerta nova regra"
                  onSelect={() => run(() => router.push("/ao-vivo/regras"))}
                  className={ITEM}
                >
                  <Bell className="size-4" aria-hidden="true" />
                  Regras de alerta
                </Command.Item>
                <Command.Item value="tema claro escuro" onSelect={() => run(toggleTheme)} className={ITEM}>
                  {theme === "dark" ? (
                    <Sun className="size-4" aria-hidden="true" />
                  ) : (
                    <Moon className="size-4" aria-hidden="true" />
                  )}
                  {theme === "dark" ? "Usar tema claro" : "Usar tema escuro"}
                </Command.Item>
                <Command.Item value="cores daltonismo" onSelect={() => run(toggleColorblind)} className={ITEM}>
                  <Contrast className="size-4" aria-hidden="true" />
                  Cores para daltonismo
                </Command.Item>
                <Command.Item
                  value="parar tudo kill switch"
                  onSelect={() => run(() => stop.mutate())}
                  className={`${ITEM} text-down`}
                >
                  <OctagonX className="size-4" aria-hidden="true" />
                  Parar tudo
                </Command.Item>
              </Command.Group>
            </Command.List>
          </Command>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
