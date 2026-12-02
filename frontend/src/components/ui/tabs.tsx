"use client";

import { Tabs as BaseTabs } from "@base-ui/react/tabs";

import { cn } from "@/lib/utils";

/** Abas acessíveis (setas do teclado, foco e painel ligado à aba), sobre o Base UI. */
export const Tabs = BaseTabs.Root;

export function TabsList({ className, ...props }: React.ComponentProps<typeof BaseTabs.List>) {
  return (
    <BaseTabs.List
      className={cn(
        "relative flex max-w-full [scrollbar-width:none] gap-1 overflow-x-auto border-b [&::-webkit-scrollbar]:hidden",
        className,
      )}
      {...props}
    />
  );
}

export function TabsTab({ className, ...props }: React.ComponentProps<typeof BaseTabs.Tab>) {
  return (
    <BaseTabs.Tab
      className={cn(
        "text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 relative min-h-11 shrink-0 cursor-pointer px-3 text-sm font-medium whitespace-nowrap transition-colors outline-none focus-visible:ring-3",
        // O Base UI marca a aba ativa com `data-active` (antes, `data-selected`): os dois valem.
        "data-[active]:text-foreground data-[active]:after:bg-primary data-[selected]:text-foreground data-[selected]:after:bg-primary after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-transparent",
        className,
      )}
      {...props}
    />
  );
}

export function TabsPanel({ className, ...props }: React.ComponentProps<typeof BaseTabs.Panel>) {
  return (
    <BaseTabs.Panel
      className={cn("motion-safe:animate-in motion-safe:fade-in-0 pt-4 outline-none", className)}
      {...props}
    />
  );
}
