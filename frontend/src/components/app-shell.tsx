"use client";

import { Contrast, LogOut, Menu, Moon, Sun, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { KillSwitch } from "@/components/kill-switch";
import { NotificationBell } from "@/components/notification-bell";
import { ResponsibleBanner } from "@/components/responsible-banner";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useAuth, usePrefs } from "@/lib/stores";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Painel" },
  { href: "/ao-vivo", label: "Ao vivo" },
  { href: "/diario", label: "Diário de entradas" },
  { href: "/frequencias", label: "Frequências" },
  { href: "/apostas", label: "Sinais e apostas" },
  { href: "/banca", label: "Banca" },
  { href: "/observacao", label: "Observação" },
  { href: "/noticias", label: "Notícias" },
  { href: "/dados", label: "Dados" },
  { href: "/avaliacao", label: "Avaliação" },
  { href: "/onboarding", label: "Começando do zero" },
  { href: "/aprendizado", label: "Aprendizado" },
  { href: "/jogo-responsavel", label: "Jogo responsável" },
  { href: "/configuracoes/conexoes", label: "Conexões" },
  { href: "/configuracoes/notificacoes", label: "Notificações" },
  { href: "/configuracoes/seguranca", label: "Segurança" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, colorblind, toggleTheme, toggleColorblind } = usePrefs();
  const [menuOpen, setMenuOpen] = useState(false);

  async function logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    useAuth.getState().setAccessToken(null);
    router.replace("/login");
  }

  return (
    <div className="flex min-h-full flex-1 flex-col">
      <header className="bg-rail flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2 sm:px-5">
        <Link href="/" className="font-heading text-xl font-semibold">
          Intelli<span className="text-primary">Sports</span>
          <span className="text-muted-foreground">.AI</span>
        </Link>
        {/* No celular e em telas médias, o menu abre num botão; em telas largas, fica à vista. */}
        <Button
          variant="outline"
          className="h-11 xl:hidden"
          onClick={() => setMenuOpen((v) => !v)}
          aria-expanded={menuOpen}
          aria-controls="menu-principal"
        >
          {menuOpen ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />} Menu
        </Button>
        <nav
          id="menu-principal"
          aria-label="Principal"
          className={cn(
            "order-last w-full grid-cols-2 gap-1 sm:grid-cols-3 xl:order-none xl:flex xl:w-auto xl:flex-wrap",
            menuOpen ? "grid" : "hidden xl:flex",
          )}
        >
          {NAV.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMenuOpen(false)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex min-h-11 items-center rounded-lg px-3 text-sm font-medium",
                  active ? "bg-card text-foreground" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <span className="bg-accent-soft text-primary rounded-full px-3 py-1 text-xs font-semibold">
            Banca fictícia
          </span>
          <KillSwitch />
          <NotificationBell />
          <Button
            variant="ghost"
            size="icon-lg"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Usar tema claro" : "Usar tema escuro"}
          >
            {theme === "dark" ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
          </Button>
          <Button
            variant="ghost"
            size="icon-lg"
            onClick={toggleColorblind}
            aria-pressed={colorblind}
            aria-label="Cores para daltonismo (azul e laranja)"
          >
            <Contrast aria-hidden="true" />
          </Button>
          <Button variant="ghost" size="icon-lg" onClick={logout} aria-label="Sair">
            <LogOut aria-hidden="true" />
          </Button>
        </div>
      </header>
      <ResponsibleBanner />
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-5">{children}</main>
    </div>
  );
}
