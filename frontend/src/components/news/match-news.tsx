"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { LLM_USAGE_KEY } from "@/components/claude/usage-card";
import { ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { api, formatUsd } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Quem joga num jogo (03/12/2026): desfalques pela API-Football, titular habitual fora (com a escalação) e as notas
 * (web e suas), por time. Usado em Notícias e na aba Notícias e contexto da página do jogo. Só contexto. */

type InjuryView = { player_id: number; name: string; status: "out" | "doubtful"; reason: string };
type Habitual = { player_id: number; name: string; starts: number; of: number };
type Note = {
  id: number;
  kind: string;
  status: string;
  player: string | null;
  summary: string;
  created_at: string;
  source: string;
};
type Side = {
  team: string;
  team_id: number | null;
  injuries: InjuryView[];
  habitual_out: Habitual[] | null;
  notes: Note[];
};
type MatchNews = {
  match_id: number;
  lineup: boolean;
  home: Side;
  away: Side;
  other_notes: { id: number; summary: string; created_at: string }[];
  researched_at: string | null;
};

export const matchNewsKey = (id: number) => ["news", "match", id] as const;

const KIND: Record<string, string> = {
  injury: "lesão",
  suspension: "suspensão",
  return: "volta",
  lineup: "escalação",
  rotation: "rodízio",
  coach: "técnico",
  other: "nota",
};

/** "há 3 h", contado a partir de `now` (a hora em que os dados chegaram: nada de relógio durante a renderização). */
const ago = (iso: string, now: number) => {
  const h = Math.round((Date.parse(iso) - now) / -3_600_000);
  return h < 1 ? "agora há pouco" : h < 48 ? `há ${h} h` : `há ${Math.round(h / 24)} dias`;
};

function TeamBlock({ side, which, lineup, now }: { side: Side; which: "home" | "away"; lineup: boolean; now: number }) {
  const out = side.injuries.filter((i) => i.status === "out");
  const doubtful = side.injuries.filter((i) => i.status === "doubtful");
  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-lg border p-3">
      <p className={cn("font-semibold", which === "home" ? "text-home" : "text-away")}>{side.team}</p>
      <div className="text-sm">
        <p className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
          Pelos dados (API-Football)
        </p>
        {side.injuries.length === 0 ? (
          <p className="text-muted-foreground text-xs">Nenhum desfalque informado.</p>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {[...out, ...doubtful].map((i) => (
              <li key={i.player_id} className="flex flex-wrap items-baseline gap-x-1.5">
                <span
                  className={cn(
                    "rounded px-1 text-[10px] font-semibold uppercase",
                    i.status === "out" ? "bg-down/15 text-down" : "bg-warning/15 text-warning",
                  )}
                >
                  {i.status === "out" ? "fora" : "dúvida"}
                </span>
                <Link href={`/jogadores?id=${i.player_id}`} className="font-medium hover:underline">
                  {i.name}
                </Link>
                <span className="text-muted-foreground text-xs">{i.reason}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="text-sm">
        <p className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">Titular habitual fora</p>
        {!lineup || side.habitual_out === null ? (
          <p className="text-muted-foreground text-xs">Aparece quando a escalação oficial sai (~40 min antes).</p>
        ) : side.habitual_out.length === 0 ? (
          <p className="text-muted-foreground text-xs">Todos os titulares habituais estão na escalação.</p>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {side.habitual_out.map((p) => (
              <li key={p.player_id}>
                <Link href={`/jogadores?id=${p.player_id}`} className="font-medium hover:underline">
                  {p.name}
                </Link>
                <span className="text-muted-foreground text-xs">
                  {" "}
                  · titular em {p.starts} dos últimos {p.of}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {side.notes.length > 0 && (
        <div className="text-sm">
          <p className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">Notas</p>
          <ul className="flex flex-col gap-1">
            {side.notes.map((n) => (
              <li key={n.id} className={cn(now - Date.parse(n.created_at) > 48 * 3_600_000 && "opacity-60")}>
                <span className="text-muted-foreground text-xs">
                  {KIND[n.kind] ?? n.kind} · {n.source === "web" ? "pela web (Claude)" : "sua"} ·{" "}
                  {ago(n.created_at, now)}
                </span>
                <span className="block">
                  {n.player ? <b>{n.player}: </b> : null}
                  {n.summary}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function MatchNews({ matchId, showOpen = false }: { matchId: number; showOpen?: boolean }) {
  const client = useQueryClient();
  const [text, setText] = useState("");
  const [side, setSide] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const query = useQuery({
    queryKey: matchNewsKey(matchId),
    queryFn: () => api<MatchNews>(`/api/news/matches/${matchId}`),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: matchNewsKey(matchId) });
    void client.invalidateQueries({ queryKey: ["news", "board"] });
  };
  const note = useMutation({
    mutationFn: () =>
      api<{ id: number }>(`/api/news/matches/${matchId}/notes`, {
        method: "POST",
        body: { text, side: side || null },
      }),
    onSuccess: () => {
      setText("");
      setMessage("Nota guardada.");
      refresh();
    },
    onError: (e) => setMessage(e.message),
  });
  const research = useMutation({
    mutationFn: () =>
      api<{ notes: number; cost_usd: number }>("/api/news/research", { method: "POST", body: { match_id: matchId } }),
    onSuccess: (r) => {
      setMessage(`${r.notes} fatos registrados pela web, custo ${formatUsd(r.cost_usd)}.`);
      refresh();
      void client.invalidateQueries({ queryKey: LLM_USAGE_KEY });
    },
    onError: (e) => setMessage(e.message),
  });
  if (query.isPending) return <LoadingState rows={3} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 md:grid-cols-2">
        <TeamBlock side={d.home} which="home" lineup={d.lineup} now={query.dataUpdatedAt} />
        <TeamBlock side={d.away} which="away" lineup={d.lineup} now={query.dataUpdatedAt} />
      </div>
      {d.other_notes.length > 0 && (
        <ul className="text-muted-foreground flex flex-col gap-0.5 text-xs">
          {d.other_notes.map((n) => (
            <li key={n.id}>
              Nota do jogo · {ago(n.created_at, query.dataUpdatedAt)}:{" "}
              <span className="text-foreground">{n.summary}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
        <div className="flex flex-1 flex-col gap-1.5 sm:flex-row">
          <select
            value={side}
            onChange={(e) => setSide(e.target.value)}
            className="bg-background text-foreground h-9 rounded-lg border px-2 text-xs"
            aria-label="Sobre qual time"
          >
            <option value="">O jogo</option>
            <option value="home">{d.home.team}</option>
            <option value="away">{d.away.team}</option>
          </select>
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={500}
            placeholder="Anotar o que você leu (grátis)"
            className="bg-background focus-visible:ring-ring/50 h-9 min-w-0 flex-1 rounded-lg border px-3 text-sm outline-none focus-visible:ring-3"
          />
          <Button
            variant="outline"
            size="sm"
            className="h-9"
            disabled={text.trim().length < 3 || note.isPending}
            onClick={() => note.mutate()}
          >
            + nota
          </Button>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="h-9"
          disabled={research.isPending}
          onClick={() => research.mutate()}
          title="Busca e leitura da web pela Anthropic; o custo entra no orçamento do mês"
        >
          {research.isPending ? "Pesquisando..." : "Pesquisar com o Claude (~US$ 0,05–0,15)"}
        </Button>
        {showOpen && (
          <Link href={`/jogo?id=${matchId}&aba=noticias`} className="text-primary self-center text-xs hover:underline">
            abrir jogo ›
          </Link>
        )}
      </div>
      {message && <p className="text-muted-foreground text-xs">{message}</p>}
      <p className="text-muted-foreground text-[11px]">
        {d.researched_at ? `Última pesquisa na web ${ago(d.researched_at, query.dataUpdatedAt)}. ` : ""}
        Contexto, não sinal: a estratégia de desfalques foi testada no histórico e reprovada (o mercado de fechamento já
        embute a escalação). Nada daqui entra nos modelos ou no Agente de Risco.
      </p>
    </div>
  );
}
