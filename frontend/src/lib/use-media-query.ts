"use client";

import { useSyncExternalStore } from "react";

/** Se a consulta de mídia vale agora (ex.: "(min-width: 1280px)"). No servidor, `fallback`. */
export function useMediaQuery(query: string, fallback = false) {
  return useSyncExternalStore(
    (notify) => {
      const list = window.matchMedia(query);
      list.addEventListener("change", notify);
      return () => list.removeEventListener("change", notify);
    },
    () => window.matchMedia(query).matches,
    () => fallback,
  );
}
