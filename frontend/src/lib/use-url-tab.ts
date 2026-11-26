"use client";

import { useRouter, useSearchParams } from "next/navigation";

/**
 * Aba atual guardada na URL (`?aba=`): o link abre direto na aba certa e o "voltar" do navegador não perde o lugar.
 * A página que usa precisa estar dentro de um <Suspense> (exigência do useSearchParams).
 */
export function useUrlTab<T extends string>(path: string, tabs: readonly T[], fallback: T) {
  const router = useRouter();
  const params = useSearchParams();
  const raw = params.get("aba");
  const tab = raw !== null && (tabs as readonly string[]).includes(raw) ? (raw as T) : fallback;
  const setTab = (value: unknown) => router.replace(`${path}?aba=${String(value)}`, { scroll: false });
  return [tab, setTab] as const;
}
