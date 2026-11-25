"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, ExternalLink, Newspaper, NotebookPen, Search, Sparkles } from "lucide-react";
import { useState } from "react";

import { LLM_USAGE_KEY, UsageCard } from "@/components/claude/usage-card";
import { MatchContextPanel } from "@/components/match-context";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatUsd } from "@/lib/api";
import { LEAGUE_NAMES, LEAGUE_ORDER } from "@/lib/football";
import type { NewsNote, NewsView } from "@/lib/types";
import { cn } from "@/lib/utils";

const KIND_LABELS: Record<string, string> = {
  injury: "Lesão",
  suspension: "Suspensão",
  return: "Volta",
  lineup: "Escalação",
  rotation: "Rodízio",
  coach: "Técnico",
  other: "Outro",
};
const STATUS_LABELS: Record<string, string> = {
  out: "fora",
  doubtful: "dúvida",
  available: "disponível",
  confirmed: "confirmado",
  unknown: "",
};
function NoteItem({ note }: { note: NewsNote }) {
  const status = STATUS_LABELS[note.status];
  return (
    <li className="flex flex-col gap-0.5 py-2 text-sm">
      <p>
        <span
          className={cn(
            "mr-2 rounded-full px-2 py-0.5 text-xs font-semibold",
            note.status === "out" ? "bg-down/15 text-down" : "bg-accent-soft text-primary",
          )}
        >
          {KIND_LABELS[note.kind] ?? note.kind}
          {status ? ` · ${status}` : ""}
        </span>
        {note.team && <strong>{note.team}: </strong>}
        {note.summary}
      </p>
      {note.link.startsWith("http") ? (
        <a
          href={note.link}
          target="_blank"
          rel="noopener noreferrer nofollow"
          className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-xs underline-offset-4 hover:underline"
        >
          {note.source} · {note.title}
          <ExternalLink className="size-3" aria-hidden="true" />
        </a>
      ) : (
        <span className="text-muted-foreground text-xs">
          {note.source} · {formatDateTime(note.published_at)}
        </span>
      )}
    </li>
  );
}

function MatchSection({ match: m, league }: { match: NewsView["matches"][number]; league: string }) {
  const client = useQueryClient();
  const [stats, setStats] = useState(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const research = useMutation({
    mutationFn: () =>
      api<{ notes: number; cost_usd: number }>("/api/news/research", {
        method: "POST",
        body: { match_id: m.match_id },
      }),
    onSuccess: (r) => {
      setNotice({ ok: true, text: `${r.notes} fato(s) encontrado(s). Custo: ${formatUsd(r.cost_usd, 4)}.` });
      client.invalidateQueries({ queryKey: ["news", league] });
      client.invalidateQueries({ queryKey: LLM_USAGE_KEY });
    },
    onError: (e) => {
      setNotice({ ok: false, text: e.message });
      client.invalidateQueries({ queryKey: LLM_USAGE_KEY });
    },
  });
  return (
    <section className="flex flex-col gap-2 rounded-xl border p-3" aria-label={`${m.home} × ${m.away}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">
          {m.home} × {m.away}{" "}
          <span className="text-muted-foreground text-xs font-normal">{formatDateTime(m.kickoff_utc)}</span>
        </h3>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" className="h-11" aria-expanded={stats} onClick={() => setStats((v) => !v)}>
            <BarChart3 aria-hidden="true" /> {stats ? "Fechar estatísticas" : "Estatísticas (grátis)"}
          </Button>
          <Button className="h-11" disabled={research.isPending} onClick={() => research.mutate()}>
            <Search aria-hidden="true" /> {research.isPending ? "Pesquisando na web..." : "Pesquisar com o Claude"}
          </Button>
        </div>
      </div>
      {research.isPending && (
        <p className="text-muted-foreground text-xs">
          O Claude está buscando e lendo as notícias do jogo (até 4 buscas e 3 páginas). Leva de 30 s a 2 min.
        </p>
      )}
      {notice && (
        <p role={notice.ok ? "status" : "alert"} className={cn("text-sm", !notice.ok && "text-down")}>
          {notice.text}
        </p>
      )}
      {stats && <MatchContextPanel matchId={m.match_id} />}
      {m.notes.length === 0 ? (
        <p className="text-muted-foreground text-sm">Nenhum desfalque ou escalação registrado ainda.</p>
      ) : (
        <ul className="divide-y">
          {m.notes.map((n) => (
            <NoteItem key={n.id} note={n} />
          ))}
        </ul>
      )}
    </section>
  );
}

function LeagueNews({ league }: { league: string }) {
  const client = useQueryClient();
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const query = useQuery({
    queryKey: ["news", league],
    queryFn: () => api<NewsView>(`/api/news?league=${league}`),
  });
  const [text, setText] = useState("");
  const addNote = useMutation({
    mutationFn: () => api<{ id: number }>("/api/news/manual", { method: "POST", body: { league, text } }),
    onSuccess: () => {
      setText("");
      setNotice({ ok: true, text: "Nota guardada. Analise com o Claude quando quiser (pode juntar várias)." });
      client.invalidateQueries({ queryKey: ["news", league] });
    },
    onError: (e) => setNotice({ ok: false, text: e.message }),
  });
  const analyze = useMutation({
    mutationFn: () =>
      api<{ items: number; notes: number; cost_usd: number }>("/api/news/analyze", {
        method: "POST",
        body: { league },
      }),
    onSuccess: (r) => {
      setNotice({
        ok: true,
        text: `${r.items} notícia(s) lidas pelo Claude, ${r.notes} fato(s) extraído(s). Custo: ${formatUsd(r.cost_usd, 4)}.`,
      });
      client.invalidateQueries({ queryKey: ["news", league] });
      client.invalidateQueries({ queryKey: LLM_USAGE_KEY });
    },
    onError: (e) => {
      setNotice({ ok: false, text: e.message });
      client.invalidateQueries({ queryKey: LLM_USAGE_KEY });
    },
  });

  if (query.isPending) return <LoadingState />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const data = query.data;
  return (
    <div className="flex flex-col gap-4">
      <form
        className="flex flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setNotice(null);
          addNote.mutate();
        }}
      >
        <label className="flex flex-col gap-1 text-sm">
          Sua nota (o que você leu: manchete, trecho, escalação divulgada)
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={4000}
            className="bg-background min-h-24 rounded-lg border px-3 py-2"
            placeholder="Ex.: Palmeiras vai poupar titulares contra a Chapecoense; Paulinho e Jefté fora."
          />
        </label>
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            variant="outline"
            className="h-11"
            disabled={addNote.isPending || text.trim().length < 10}
          >
            <NotebookPen aria-hidden="true" /> Guardar nota (grátis)
          </Button>
          <Button
            type="button"
            className="h-11"
            onClick={() => analyze.mutate()}
            disabled={analyze.isPending || data.pending_items === 0}
          >
            <Sparkles aria-hidden="true" />
            {analyze.isPending ? "Analisando..." : `Organizar ${data.pending_items} nota(s) com o Claude`}
          </Button>
        </div>
        <p className="text-muted-foreground text-xs">
          Ou use &quot;Pesquisar com o Claude&quot; em cada jogo: ele busca na web como no chat (busca e leitura feitas
          pela Anthropic, com as fontes citadas). Feeds RSS dos portais ficam de fora: os termos de quase todos proíbem
          leitura automatizada ou por IA.
        </p>
      </form>
      {notice && (
        <p role={notice.ok ? "status" : "alert"} className={cn("text-sm", !notice.ok && "text-down")}>
          {notice.text}
        </p>
      )}
      {data.matches.length === 0 ? (
        <EmptyState title="Nenhum jogo desta liga nos próximos 7 dias" />
      ) : (
        <div className="flex flex-col gap-3">
          {data.matches.map((m) => (
            <MatchSection key={m.match_id} match={m} league={league} />
          ))}
        </div>
      )}
      {data.other_notes.length > 0 && (
        <details className="text-sm">
          <summary className="text-muted-foreground min-h-11 cursor-pointer py-2">
            Outros fatos ({data.other_notes.length}), sem jogo nos próximos dias
          </summary>
          <ul className="divide-y">
            {data.other_notes.map((n) => (
              <NoteItem key={n.id} note={n} />
            ))}
          </ul>
        </details>
      )}
      {data.items.length > 0 && (
        <details className="text-sm">
          <summary className="text-muted-foreground min-h-11 cursor-pointer py-2">
            Notas e fontes dos últimos 3 dias ({data.items.length})
          </summary>
          <ul className="flex flex-col gap-1">
            {data.items.map((i) => (
              <li key={i.link}>
                {i.link.startsWith("http") ? (
                  <a
                    href={i.link}
                    target="_blank"
                    rel="noopener noreferrer nofollow"
                    className="hover:text-primary underline-offset-4 hover:underline"
                  >
                    {i.title}
                  </a>
                ) : (
                  <span>{i.title}</span>
                )}{" "}
                <span className="text-muted-foreground text-xs">
                  {i.source} · {formatDateTime(i.published_at)}
                  {i.analyzed ? " · analisada" : ""}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

export default function NewsPage() {
  const [league, setLeague] = useState(LEAGUE_ORDER[0]);
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-heading flex items-center gap-2 text-2xl font-semibold">
          <Newspaper className="text-primary size-5" aria-hidden="true" /> Notícias e escalações
        </h1>
        <p className="text-muted-foreground">
          O Claude lê as manchetes dos feeds públicos e extrai só fatos: lesões, suspensões, voltas, escalações e
          rodízio. É contexto para você ler. O Claude não calcula probabilidade, não escolhe aposta e nada daqui entra
          nos modelos ou no Agente de Risco. A situação de cada time na tabela é calculada pelos dados, não pelo Claude.
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <Card>
          <CardHeader>
            <CardTitle>Por liga</CardTitle>
            <CardDescription>
              Guardar notas e ver estatísticas é grátis. Organizar e pesquisar usam o Claude e entram no orçamento do
              mês.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div role="tablist" aria-label="Ligas" className="flex flex-wrap gap-1">
              {LEAGUE_ORDER.map((id) => (
                <Button
                  key={id}
                  role="tab"
                  aria-selected={league === id}
                  variant={league === id ? "default" : "outline"}
                  className="h-11"
                  onClick={() => setLeague(id)}
                >
                  {LEAGUE_NAMES[id]}
                </Button>
              ))}
            </div>
            <LeagueNews key={league} league={league} />
          </CardContent>
        </Card>
        <UsageCard />
      </div>
    </div>
  );
}
