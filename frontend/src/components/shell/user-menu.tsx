"use client";

import { Menu } from "@base-ui/react/menu";
import { Contrast, LogOut, Moon, ShieldCheck, Sun, UserRound } from "lucide-react";
import { useRouter } from "next/navigation";

import { api } from "@/lib/api";
import { useAuth, usePrefs } from "@/lib/stores";

const ITEM =
  "flex min-h-10 cursor-pointer items-center gap-2.5 rounded-md px-2.5 text-sm outline-none data-[highlighted]:bg-muted";

/** Tema, daltonismo, segurança e sair, num menu só (antes eram 3 botões soltos no cabeçalho). */
export function UserMenu() {
  const router = useRouter();
  const { theme, colorblind, toggleTheme, toggleColorblind } = usePrefs();

  async function logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    useAuth.getState().setAccessToken(null);
    router.replace("/login");
  }

  return (
    <Menu.Root>
      <Menu.Trigger
        aria-label="Conta e aparência"
        className="hover:bg-muted focus-visible:ring-ring/50 inline-flex size-10 items-center justify-center rounded-full border outline-none focus-visible:ring-3"
      >
        <UserRound className="size-[18px]" aria-hidden="true" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={8} align="end" className="z-50">
          <Menu.Popup className="bg-popover text-popover-foreground min-w-56 rounded-xl border p-1 shadow-lg outline-none">
            <Menu.Item className={ITEM} onClick={toggleTheme}>
              {theme === "dark" ? (
                <Sun className="size-4" aria-hidden="true" />
              ) : (
                <Moon className="size-4" aria-hidden="true" />
              )}
              {theme === "dark" ? "Tema claro" : "Tema escuro"}
            </Menu.Item>
            <Menu.Item className={ITEM} onClick={toggleColorblind}>
              <Contrast className="size-4" aria-hidden="true" />
              Cores para daltonismo
              <span className="text-muted-foreground ml-auto text-xs">{colorblind ? "ligado" : "desligado"}</span>
            </Menu.Item>
            <Menu.Item className={ITEM} onClick={() => router.push("/configuracoes/seguranca")}>
              <ShieldCheck className="size-4" aria-hidden="true" />
              Segurança e 2FA
            </Menu.Item>
            <div className="bg-border my-1 h-px" />
            <Menu.Item className={ITEM} onClick={logout}>
              <LogOut className="size-4" aria-hidden="true" />
              Sair
            </Menu.Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
