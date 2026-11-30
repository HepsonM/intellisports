"use client";

import { CircleHelp, PanelLeftClose, PanelLeftOpen, Settings } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { KillSwitch } from "@/components/kill-switch";
import { NotificationBell } from "@/components/notification-bell";
import { ResponsibleBanner } from "@/components/responsible-banner";
import { CommandMenu } from "@/components/shell/command-menu";
import { BottomNav } from "@/components/shell/mobile-nav";
import { NavGroups, SectionTabs } from "@/components/shell/nav-links";
import { UserMenu } from "@/components/shell/user-menu";
import { currentItem, currentSection } from "@/lib/nav";
import { usePrefs } from "@/lib/stores";
import { cn } from "@/lib/utils";

function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <Link
      href="/"
      className="font-heading shrink-0 text-xl font-semibold tracking-tight"
      aria-label="IntelliSports.AI, painel"
    >
      {compact ? (
        <>
          I<span className="text-primary">S</span>
        </>
      ) : (
        <>
          Intelli<span className="text-primary">Sports</span>
          <span className="text-muted-foreground">.AI</span>
        </>
      )}
    </Link>
  );
}

/**
 * Casca do app.
 * - Computador (lg+): barra lateral com as telas em grupos (recolhível, escolha salva) e topo fixo.
 * - Celular: topo fixo compacto e barra inferior com as 4 telas principais + "Mais".
 * - O "Parar tudo" fica no topo fixo em todos os tamanhos: nunca sai da tela ao rolar (regra 4).
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const collapsed = usePrefs((s) => s.sidebarCollapsed);
  const toggleSidebar = usePrefs((s) => s.toggleSidebar);
  const here = currentItem(pathname);
  const section = currentSection(pathname);
  const title = section && here && section.label !== here.label ? `${section.label} · ${here.label}` : here?.label;

  return (
    <div className="flex min-h-full flex-1">
      <aside
        className={cn(
          "bg-rail sticky top-0 hidden h-dvh shrink-0 flex-col border-r transition-[width] duration-200 lg:flex",
          collapsed ? "w-16" : "w-60",
        )}
      >
        <div className={cn("flex h-14 items-center border-b", collapsed ? "justify-center" : "px-4")}>
          <Logo compact={collapsed} />
        </div>
        <nav aria-label="Principal" className="flex-1 overflow-y-auto px-2 py-3">
          <NavGroups collapsed={collapsed} />
        </nav>
        <button
          type="button"
          onClick={toggleSidebar}
          aria-label={collapsed ? "Abrir a barra lateral" : "Recolher a barra lateral"}
          className="text-muted-foreground hover:text-foreground flex h-11 items-center justify-center gap-2 border-t text-xs"
        >
          {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
          {!collapsed && "Recolher"}
        </button>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="bg-rail/95 supports-[backdrop-filter]:bg-rail/80 sticky top-0 z-30 border-b backdrop-blur">
          <div className="flex h-14 items-center gap-2 px-3 sm:px-5">
            <div className="lg:hidden">
              <Logo compact />
            </div>
            <p className="min-w-0 truncate text-sm font-medium">{title ?? "IntelliSports.AI"}</p>
            <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
              <span className="bg-accent-soft text-primary hidden rounded-full px-3 py-1 text-xs font-semibold sm:inline">
                Banca fictícia
              </span>
              <CommandMenu />
              <Link
                href="/como-funciona"
                aria-label="Ajuda: como funciona, glossário e jogo responsável"
                title="Ajuda"
                className="hover:bg-muted hidden size-10 items-center justify-center rounded-full border sm:inline-flex"
              >
                <CircleHelp className="size-[18px]" aria-hidden="true" />
              </Link>
              <Link
                href="/dados"
                aria-label="Sistema: dados e coleta, conexões, notificações e segurança"
                title="Sistema"
                className="hover:bg-muted hidden size-10 items-center justify-center rounded-full border sm:inline-flex"
              >
                <Settings className="size-[18px]" aria-hidden="true" />
              </Link>
              <KillSwitch compact />
              <NotificationBell />
              <div className="hidden lg:block">
                <UserMenu />
              </div>
            </div>
          </div>
          <ResponsibleBanner />
        </header>
        <main
          className={cn(
            "mx-auto w-full flex-1 px-3 py-5 pb-24 sm:px-5 lg:pb-8",
            pathname.startsWith("/ao-vivo") ? "max-w-none" : "max-w-[1440px]", // o Ao vivo usa a largura toda
          )}
        >
          <SectionTabs />
          {children}
        </main>
      </div>
      <BottomNav />
    </div>
  );
}
