"use client";

import { Dialog } from "@base-ui/react/dialog";
import { Contrast, LogOut, Menu as MenuIcon, Moon, Sun, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { NavGroups, useLiveCount } from "@/components/shell/nav-links";
import { api } from "@/lib/api";
import { MOBILE_PRIMARY, SECTIONS, UTILITY, currentSection } from "@/lib/nav";
import { useAuth, usePrefs } from "@/lib/stores";
import { cn } from "@/lib/utils";

/** Barra inferior do celular: as quatro telas principais e "Mais" (painel de baixo com o resto). */
export function BottomNav() {
  const pathname = usePathname();
  const router = useRouter();
  const liveCount = useLiveCount();
  const [open, setOpen] = useState(false);
  const { theme, colorblind, toggleTheme, toggleColorblind } = usePrefs();
  const items = MOBILE_PRIMARY.map((key) => SECTIONS.find((s) => s.key === key)!);
  const here = currentSection(pathname);
  const moreActive = !items.some((s) => s.key === here?.key);

  async function logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    useAuth.getState().setAccessToken(null);
    router.replace("/login");
  }

  const tab = "relative flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium";
  return (
    <nav
      aria-label="Principal"
      className="bg-rail/95 supports-[backdrop-filter]:bg-rail/80 fixed inset-x-0 bottom-0 z-40 flex border-t pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden"
    >
      {items.map((item) => {
        const active = here?.key === item.key;
        const Icon = item.icon;
        return (
          <Link
            key={item.key}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(tab, active ? "text-primary" : "text-muted-foreground")}
          >
            <Icon className="size-5" />
            {item.short ?? item.label}
            {item.badge === "live" && liveCount > 0 && (
              <span className="bg-primary text-primary-foreground absolute top-1.5 left-1/2 ml-2 rounded-full px-1.5 text-[10px] leading-4 font-semibold">
                {liveCount}
              </span>
            )}
          </Link>
        );
      })}
      <Dialog.Root open={open} onOpenChange={setOpen}>
        <Dialog.Trigger className={cn(tab, moreActive ? "text-primary" : "text-muted-foreground")}>
          <MenuIcon className="size-5" aria-hidden="true" />
          Mais
        </Dialog.Trigger>
        <Dialog.Portal>
          <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/50 transition-opacity data-[ending-style]:opacity-0 data-[starting-style]:opacity-0" />
          <Dialog.Popup className="bg-popover text-popover-foreground fixed inset-x-0 bottom-0 z-50 max-h-[85vh] overflow-y-auto rounded-t-2xl border-t p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] transition-transform data-[ending-style]:translate-y-full data-[starting-style]:translate-y-full">
            <div className="mb-3 flex items-center justify-between">
              <Dialog.Title className="font-heading text-lg font-semibold">Mais</Dialog.Title>
              <Dialog.Close
                aria-label="Fechar"
                className="hover:bg-muted inline-flex size-10 items-center justify-center rounded-full"
              >
                <X className="size-5" aria-hidden="true" />
              </Dialog.Close>
            </div>
            <NavGroups onNavigate={() => setOpen(false)} skip={MOBILE_PRIMARY} />
            <div className="mt-3 border-t pt-3">
              <NavGroups onNavigate={() => setOpen(false)} sections={UTILITY} />
            </div>
            <div className="mt-4 flex flex-col gap-0.5 border-t pt-3">
              <button
                type="button"
                onClick={toggleTheme}
                className="hover:bg-muted flex min-h-11 items-center gap-3 rounded-lg px-2.5 text-sm"
              >
                {theme === "dark" ? (
                  <Sun className="size-[18px]" aria-hidden="true" />
                ) : (
                  <Moon className="size-[18px]" aria-hidden="true" />
                )}
                {theme === "dark" ? "Tema claro" : "Tema escuro"}
              </button>
              <button
                type="button"
                onClick={toggleColorblind}
                aria-pressed={colorblind}
                className="hover:bg-muted flex min-h-11 items-center gap-3 rounded-lg px-2.5 text-sm"
              >
                <Contrast className="size-[18px]" aria-hidden="true" />
                Cores para daltonismo
                <span className="text-muted-foreground ml-auto text-xs">{colorblind ? "ligado" : "desligado"}</span>
              </button>
              <button
                type="button"
                onClick={logout}
                className="hover:bg-muted flex min-h-11 items-center gap-3 rounded-lg px-2.5 text-sm"
              >
                <LogOut className="size-[18px]" aria-hidden="true" />
                Sair
              </button>
            </div>
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
    </nav>
  );
}
