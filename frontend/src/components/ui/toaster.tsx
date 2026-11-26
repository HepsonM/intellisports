"use client";

import { Toaster as Sonner } from "sonner";

import { usePrefs } from "@/lib/stores";

/** Avisos curtos de ação (calendário atualizado, regra registrada, replay...). Anunciados ao leitor de tela. */
export function Toaster() {
  const theme = usePrefs((s) => s.theme);
  return (
    <Sonner
      theme={theme}
      position="bottom-right"
      closeButton
      duration={5000}
      toastOptions={{
        classNames: {
          toast: "!bg-popover !text-popover-foreground !border-border !rounded-xl",
          description: "!text-muted-foreground",
        },
      }}
    />
  );
}
