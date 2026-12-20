"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { api } from "@/lib/api";

// Pulso do ao vivo (19/12/2026): a cada 5 s a tela pergunta o maior id de foto e de entrada (consulta mínima) e só
// recarrega a lista, a ficha do jogo e os alertas quando algo mudou. Assim a tela acompanha o coletor em segundos,
// sem baixar a lista inteira o tempo todo.
export function useLivePulse(enabled = true) {
  const client = useQueryClient();
  const pulse = useQuery({
    queryKey: ["live-pulse"],
    queryFn: () => api<{ snap: number; entry: number }>("/api/live/pulse"),
    refetchInterval: enabled ? 5_000 : false,
    refetchOnWindowFocus: true,
    enabled,
  });
  const seen = useRef<{ snap: number; entry: number } | null>(null);
  useEffect(() => {
    const now = pulse.data;
    if (!now) return;
    const before = seen.current;
    seen.current = now;
    if (before === null) return;
    if (now.snap !== before.snap) {
      client.invalidateQueries({ queryKey: ["live-board"] });
      client.invalidateQueries({ queryKey: ["live-match"] });
    }
    if (now.entry !== before.entry) {
      client.invalidateQueries({ queryKey: ["journal-today"] });
      client.invalidateQueries({ queryKey: ["live-match"] });
      client.invalidateQueries({ queryKey: ["notifications"] });
    }
  }, [pulse.data, client]);
}
