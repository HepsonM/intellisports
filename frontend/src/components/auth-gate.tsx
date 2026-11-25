"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/app-shell";
import { LoadingState } from "@/components/states";
import { refreshSession } from "@/lib/api";
import { useAuth } from "@/lib/stores";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const token = useAuth((s) => s.accessToken);

  useEffect(() => {
    if (token) return;
    // Ao recarregar a página o token some da memória: tenta retomar a sessão pelo cookie.
    refreshSession().then((restored) => {
      if (!restored) router.replace("/login");
    });
  }, [token, router]);

  // As páginas são sempre renderizadas, mas ficam ocultas até a sessão ser confirmada.
  return (
    <>
      {!token && <LoadingState label="Verificando sessão..." />}
      <div className={token ? "flex flex-1 flex-col" : "hidden"}>
        <AppShell>{children}</AppShell>
      </div>
    </>
  );
}
