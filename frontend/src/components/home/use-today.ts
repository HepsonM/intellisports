"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { TodayView } from "@/lib/games";

/** Os jogos de hoje com a agenda das decisões e o dia anterior: uma consulta só, dividida entre os blocos da Hoje. */
export function useToday() {
  return useQuery({
    queryKey: ["games", "today"],
    queryFn: () => api<TodayView>("/api/games/today"),
    refetchInterval: 60_000,
    retry: 3,
  });
}

/** Relógio que anda sozinho (para "há X min" e "em X min"), sem ler a hora durante o render. */
export function useClock(every = 30_000) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0);
    const id = setInterval(tick, every);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, [every]);
  return now;
}

/** "há 40 s", "há 3 min", "há 2 h". */
export function ago(iso: string | number, now: number | null) {
  if (now === null) return "";
  const t = typeof iso === "number" ? iso : Date.parse(iso);
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 60) return `há ${s} s`;
  if (s < 3600) return `há ${Math.round(s / 60)} min`;
  return `há ${Math.round(s / 3600)} h`;
}

/** "em 25 min", "em 2 h 10" ou "" quando já passou. */
export function inTime(iso: string, now: number | null) {
  if (now === null) return "";
  const m = Math.round((Date.parse(iso) - now) / 60_000);
  if (m <= 0) return "";
  if (m < 60) return `em ${m} min`;
  const h = Math.floor(m / 60);
  return `em ${h} h${m % 60 ? ` ${String(m % 60).padStart(2, "0")}` : ""}`;
}
