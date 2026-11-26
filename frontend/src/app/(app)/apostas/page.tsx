"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Inbox, RefreshCw, Sparkles, Signal as SignalIcon } from "lucide-react";
import Link from "next/link";
import { Suspense, useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { AutoModeCard } from "@/components/betting/auto-mode";
import { CheckList } from "@/components/betting/check-list";
import { BANKROLL_KEY, useBankroll } from "@/components/kill-switch";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatBrl, formatDateTime, formatOdd, formatPct } from "@/lib/api";
import { LEAGUE_NAMES, LEAGUE_ORDER, MARKET_NAMES, SELECTION_NAMES, selectionLabel } from "@/lib/football";
import type { BetPreview, GenerateResult, MatchOdds, Signal, SignalsView, UpcomingOdds } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { useUrlTab } from "@/lib/use-url-tab";

const SIGNAL_STATUS: Record<Signal["status"], string> = {
  pending: "Aguardando você",
  approved: "Aprovado",
  rejected: "Rejeitado",
  vetoed: "Vetado",
  expired: "Expirou",
};

function minutesAgo(iso: string) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60_000));
  if (minutes < 60) return `há ${minutes} min`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `há ${hours} h` : `em ${formatDateTime(iso)}`;
}

function useInvalidateBetting() {
  const client = useQueryClient();
  return () => {
    for (const key of [BANKROLL_KEY, ["bets"], ["signals"], ["risk-events"], ["upcoming-odds"]])
      client.invalidateQueries({ queryKey: key });
  };
}

// --- Sinais --------------------------------------------------------------------------------------------------------

function SignalCard({ signal }: { signal: Signal }) {
  const invalidate = useInvalidateBetting();
  const [error, setError] = useState<string | null>(null);
  const decide = useMutation({
    mutationFn: (action: "approve" | "reject") =>
      api(`/api/betting/signals/${signal.id}/${action}`, { method: "POST" }),
    onSuccess: invalidate,
    onError: (e) => {
      setError(e.message);
      invalidate();
    },
  });
  const pending = signal.status === "pending";
  return (
    <li className="rounded-xl border p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">
            {signal.home} × {signal.away}
          </p>
          <p className="text-muted-foreground text-xs">
            {LEAGUE_NAMES[signal.league] ?? signal.league} · {formatDateTime(signal.kickoff_utc)} · {signal.trial_name}
          </p>
        </div>
        <span
          className={cn(
            "rounded-full px-2 py-0.5 text-xs font-semibold",
            pending ? "bg-accent-soft text-primary" : "text-muted-foreground border",
          )}
        >
          {SIGNAL_STATUS[signal.status]}
        </span>
      </div>
      <p className="mt-2 text-sm">
        <strong>{selectionLabel(signal.market, signal.line, signal.selection, signal.home, signal.away)}</strong> (
        {MARKET_NAMES[signal.market]}) à odd {formatOdd(signal.odd)} · valor esperado{" "}
        {formatPct(signal.expected_profit)}
      </p>
      <details className="mt-2 text-sm">
        <summary className="text-primary min-h-11 cursor-pointer py-2 font-medium">
          Por que este sinal chegou até você
        </summary>
        <p className="text-muted-foreground leading-relaxed">{signal.explanation}</p>
      </details>
      {signal.veto_reasons.length > 0 && <p className="text-down mt-1 text-sm">{signal.veto_reasons.join(" ")}</p>}
      {error && (
        <p role="alert" className="text-down mt-1 text-sm">
          {error}
        </p>
      )}
      {pending && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button className="h-11" onClick={() => decide.mutate("approve")} disabled={decide.isPending}>
            Aprovar e registrar no papel
          </Button>
          <Button
            variant="outline"
            className="h-11"
            onClick={() => decide.mutate("reject")}
            disabled={decide.isPending}
          >
            Rejeitar
          </Button>
        </div>
      )}
    </li>
  );
}

function SignalsCard() {
  const invalidate = useInvalidateBetting();
  const [notes, setNotes] = useState<string[]>([]);
  const query = useQuery({ queryKey: ["signals"], queryFn: () => api<SignalsView>("/api/betting/signals") });
  const generate = useMutation({
    mutationFn: () => api<GenerateResult>("/api/betting/signals/generate", { method: "POST" }),
    onSuccess: (r) => {
      setNotes(
        r.created ? [`${r.created} sinal(is) novo(s).`, ...r.notes] : r.notes.length ? r.notes : ["Nenhum sinal novo."],
      );
      invalidate();
    },
    onError: (e) => setNotes([e.message]),
  });

  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else {
    const { components, signals, trials_registered } = query.data;
    const pending = signals.filter((s) => s.status === "pending");
    const decided = signals.filter((s) => s.status !== "pending").slice(0, 10);
    body = (
      <div className="flex flex-col gap-4">
        {components.length === 0 ? (
          <EmptyState title="Nenhum componente aprovado no Avaliador">
            {trials_registered} teste(s) registrado(s) e nenhum provou valor fora da amostra e depois da margem. Pela
            regra 6, o que não provou fica desligado: por isso esta fila está vazia. Isso é o sistema funcionando, não
            um defeito. Veja os testes em <Link href="/avaliacao">Avaliação</Link>.
          </EmptyState>
        ) : (
          <div className="text-sm">
            <p className="text-muted-foreground">Componentes aprovados, que podem gerar sinais:</p>
            <ul className="mt-1 list-disc pl-5">
              {components.map((c) => (
                <li key={c.id}>
                  {c.name} · {c.leagues.map((l) => LEAGUE_NAMES[l] ?? l).join(", ")} ·{" "}
                  {c.markets.map((m) => MARKET_NAMES[m] ?? m).join(", ")}
                </li>
              ))}
            </ul>
          </div>
        )}
        {pending.length > 0 && (
          <ul className="flex flex-col gap-3" aria-label="Sinais aguardando aprovação">
            {pending.map((s) => (
              <SignalCard key={s.id} signal={s} />
            ))}
          </ul>
        )}
        {components.length > 0 && pending.length === 0 && (
          <EmptyState title="Nenhum sinal aguardando">
            Atualize as odds da liga e gere os sinais. Um sinal só aparece quando o modelo vê valor acima da folga
            mínima.
          </EmptyState>
        )}
        {decided.length > 0 && (
          <details className="text-sm">
            <summary className="text-muted-foreground min-h-11 cursor-pointer py-2">Sinais já decididos</summary>
            <ul className="flex flex-col gap-3">
              {decided.map((s) => (
                <SignalCard key={s.id} signal={s} />
              ))}
            </ul>
          </details>
        )}
      </div>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Inbox className="text-primary size-4" aria-hidden="true" /> Sinais (Modo Aprovação)
        </CardTitle>
        <CardDescription>
          Só modelos e estratégias aprovados no Avaliador geram sinais. Cada sinal espera o seu clique; aprovar
          re-confere a odd atual e passa pelo Agente de Risco, que decide o tamanho ou veta.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="outline" className="h-11" onClick={() => generate.mutate()} disabled={generate.isPending}>
            <Sparkles aria-hidden="true" /> {generate.isPending ? "Gerando..." : "Gerar sinais"}
          </Button>
          {notes.length > 0 && (
            <p role="status" className="text-muted-foreground text-sm">
              {notes.join(" ")}
            </p>
          )}
        </div>
        {body}
      </CardContent>
    </Card>
  );
}

// --- Palpite manual ------------------------------------------------------------------------------------------------

function BetForm({ match, onDone }: { match: MatchOdds; onDone: () => void }) {
  const invalidate = useInvalidateBetting();
  const averages = match.markets.filter((m) => m.bookmaker === "market_avg");
  const [choice, setChoice] = useState<{ market: string; line: number; selection: string } | null>(null);
  const [preview, setPreview] = useState<BetPreview | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const ask = useMutation({
    mutationFn: (c: { market: string; line: number; selection: string }) =>
      api<BetPreview>("/api/betting/bets/preview", { method: "POST", body: { match_id: match.match_id, ...c } }),
    onSuccess: setPreview,
    onError: (e) => setMessage({ ok: false, text: e.message }),
  });
  const place = useMutation({
    mutationFn: () => api("/api/betting/bets", { method: "POST", body: { match_id: match.match_id, ...choice } }),
    onSuccess: () => {
      setMessage({ ok: true, text: "Registrada no papel. Acompanhe em Banca." });
      setPreview(null);
      invalidate();
    },
    onError: (e) => setMessage({ ok: false, text: e.message }),
  });

  if (!averages.length)
    return <p className="text-muted-foreground text-sm">Sem odds da média das casas para este jogo.</p>;

  return (
    <div className="bg-background/40 mt-2 flex flex-col gap-3 rounded-xl border p-3 text-sm">
      <p className="text-muted-foreground">
        <strong className="text-foreground">Palpite manual.</strong> Não é um sinal: nenhum modelo aprovado vê valor
        aqui. Serve para você medir o próprio <Term id="clv">CLV</Term> com o mesmo rigor. A odd é a média das casas na
        foto mais recente, e o tamanho é decidido pelo Agente de Risco (você não escolhe o valor).
      </p>
      {averages.map((m) => (
        <fieldset key={`${m.market}-${m.line}`} className="flex flex-wrap items-center gap-2">
          <legend className="text-muted-foreground mb-1 w-full text-xs">
            {MARKET_NAMES[m.market] ?? m.market}
            {m.market !== "1x2" ? ` · linha ${m.line.toLocaleString("pt-BR")}` : ""}
          </legend>
          {Object.entries(m.prices).map(([selection, price]) => {
            const active = choice?.market === m.market && choice.line === m.line && choice.selection === selection;
            return (
              <Button
                key={selection}
                type="button"
                variant={active ? "default" : "outline"}
                className="h-11"
                aria-pressed={active}
                onClick={() => {
                  const c = { market: m.market, line: m.line, selection };
                  setChoice(c);
                  setMessage(null);
                  setPreview(null);
                  ask.mutate(c);
                }}
              >
                {selectionLabel(m.market, m.line, selection, match.home, match.away)}{" "}
                <span className="tabular-nums">{formatOdd(price)}</span>
              </Button>
            );
          })}
        </fieldset>
      ))}
      {ask.isPending && <LoadingState label="Consultando o Agente de Risco..." />}
      {preview && (
        <div className="flex flex-col gap-2 rounded-xl border p-3">
          <p className="font-medium">
            {preview.approved
              ? `Agente de Risco: aprovado, ${formatBrl(preview.stake)} à odd ${formatOdd(preview.odd)} (lucro de ${formatBrl(preview.potential_profit)} se acertar).`
              : "Agente de Risco: vetado."}
          </p>
          <CheckList checks={preview.checks} />
          {preview.approved && (
            <div className="flex flex-wrap gap-2">
              <Button className="h-11" onClick={() => place.mutate()} disabled={place.isPending}>
                Registrar no papel
              </Button>
              <Button variant="ghost" className="h-11" onClick={onDone}>
                Cancelar
              </Button>
            </div>
          )}
        </div>
      )}
      {message && (
        <p role={message.ok ? "status" : "alert"} className={cn(!message.ok && "text-down")}>
          {message.text}
        </p>
      )}
    </div>
  );
}

// --- Odds dos próximos jogos ---------------------------------------------------------------------------------------

function MatchRow({ match, canBet }: { match: MatchOdds; canBet: boolean }) {
  const [open, setOpen] = useState(false);
  const avg = match.markets.find((m) => m.bookmaker === "market_avg" && m.market === "1x2");
  const pinnacle = match.markets.find((m) => m.bookmaker === "pinnacle" && m.market === "1x2");
  return (
    <li className="py-3">
      <div className="grid grid-cols-1 items-center gap-2 sm:grid-cols-[1fr_auto_auto]">
        <div className="min-w-0 text-sm">
          <p className="font-medium">
            {match.home} × {match.away}
          </p>
          <p className="text-muted-foreground text-xs">
            {formatDateTime(match.kickoff_utc)} ·{" "}
            {match.captured_at ? (
              <span className={cn(!match.fresh && "text-down")}>
                odds {minutesAgo(match.captured_at)}
                {!match.fresh && " (antigas: atualize para apostar)"}
              </span>
            ) : (
              "sem odds ainda"
            )}
          </p>
        </div>
        <div className="text-xs tabular-nums">
          {avg && (
            <p>
              <span className="text-muted-foreground">Média:</span>{" "}
              {(["home", "draw", "away"] as const).map((s) => formatOdd(avg.prices[s])).join(" · ")}
            </p>
          )}
          {pinnacle && (
            <p className="text-muted-foreground">
              Pinnacle: {(["home", "draw", "away"] as const).map((s) => formatOdd(pinnacle.prices[s])).join(" · ")}
            </p>
          )}
        </div>
        <Button
          variant="outline"
          className="h-11"
          disabled={!match.fresh || !canBet}
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
        >
          {open ? "Fechar" : "Registrar palpite"}
        </Button>
      </div>
      {open && <BetForm match={match} onDone={() => setOpen(false)} />}
    </li>
  );
}

function OddsCard() {
  const client = useQueryClient();
  const bankroll = useBankroll();
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const query = useQuery({
    queryKey: ["upcoming-odds"],
    queryFn: () => api<UpcomingOdds>("/api/odds/upcoming"),
    refetchInterval: 60_000,
  });
  const refresh = useMutation({
    mutationFn: (league: string) =>
      api<{ league: string; linked: number; events: number; unmatched: string[]; credits_remaining: number | null }>(
        "/api/odds/refresh",
        { method: "POST", body: { league } },
      ),
    onSuccess: (r) => {
      setNotice({
        ok: true,
        text:
          `${LEAGUE_NAMES[r.league]}: ${r.linked} de ${r.events} jogos com odds novas.` +
          (r.unmatched.length ? ` Sem par no calendário: ${r.unmatched.join(", ")}.` : "") +
          (r.credits_remaining !== null ? ` Créditos restantes: ${r.credits_remaining}.` : ""),
      });
      client.invalidateQueries({ queryKey: ["upcoming-odds"] });
    },
    onError: (e) => setNotice({ ok: false, text: e.message }),
  });

  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else {
    const data = query.data;
    const canBet = bankroll.data?.can_bet ?? false;
    body = (
      <div className="flex flex-col gap-4">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          {LEAGUE_ORDER.map((id) => {
            const usage = data.leagues.find((l) => l.league === id);
            return (
              <div key={id} className="flex flex-col gap-1 rounded-xl border p-3 text-sm">
                <p className="font-medium">{LEAGUE_NAMES[id]}</p>
                <p className="text-muted-foreground text-xs">
                  {usage?.last_captured_at ? `Última foto ${minutesAgo(usage.last_captured_at)}` : "Nenhuma foto"}
                </p>
                <Button
                  variant="outline"
                  className="mt-1 h-11"
                  disabled={refresh.isPending}
                  onClick={() => {
                    setNotice(null);
                    refresh.mutate(id);
                  }}
                >
                  <RefreshCw
                    className={cn(refresh.isPending && refresh.variables === id && "animate-spin")}
                    aria-hidden="true"
                  />
                  Atualizar ({data.credits_per_refresh} créditos)
                </Button>
              </div>
            );
          })}
        </div>
        {notice && (
          <p role={notice.ok ? "status" : "alert"} className={cn("text-sm", !notice.ok && "text-down")}>
            {notice.text}
          </p>
        )}
        {bankroll.data && !bankroll.data.can_bet && (
          <p className="text-down text-sm">
            O Agente de Risco está bloqueando apostas novas. Veja o motivo em <Link href="/banca">Banca</Link>.
          </p>
        )}
        {data.matches.length === 0 ? (
          <EmptyState title="Nenhum jogo das 5 ligas nos próximos 7 dias">
            Atualize o calendário no Painel se achar que falta algo.
          </EmptyState>
        ) : (
          LEAGUE_ORDER.map((league) => {
            const items = data.matches.filter((m) => m.league === league);
            if (!items.length) return null;
            const stale = items.filter((m) => !m.fresh).length;
            return (
              <section key={league} aria-label={LEAGUE_NAMES[league]}>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <h3 className="text-primary text-xs font-semibold tracking-wide uppercase">{LEAGUE_NAMES[league]}</h3>
                  {stale > 0 && (
                    <>
                      <span className="text-muted-foreground text-xs">
                        {stale === items.length ? "Sem odds recentes" : `${stale} jogo(s) sem odds recentes`}: as odds
                        não são coletadas sozinhas, para poupar créditos.
                      </span>
                      <Button
                        variant="ghost"
                        className="text-primary h-11 px-2"
                        disabled={refresh.isPending}
                        onClick={() => {
                          setNotice(null);
                          refresh.mutate(league);
                        }}
                      >
                        <RefreshCw
                          className={cn(refresh.isPending && refresh.variables === league && "animate-spin")}
                          aria-hidden="true"
                        />
                        Atualizar agora ({data.credits_per_refresh} créditos)
                      </Button>
                    </>
                  )}
                </div>
                <ul className="divide-y">
                  {items.map((m) => (
                    <MatchRow key={m.match_id} match={m} canBet={canBet} />
                  ))}
                </ul>
              </section>
            );
          })
        )}
      </div>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Odds dos próximos jogos</CardTitle>
        <CardDescription>
          Fotos da The Odds API (plano grátis).{" "}
          {query.data?.credits_remaining !== null && query.data?.credits_remaining !== undefined
            ? `Créditos restantes no mês: ${query.data.credits_remaining} (reserva de ${query.data.credit_reserve}, que o sistema nunca gasta).`
            : "O saldo de créditos aparece depois da primeira atualização."}{" "}
          Uma aposta só pode usar uma foto de até {query.data?.odds_max_age_minutes ?? 30} minutos: a odd registrada é a
          do momento. Ordem das odds: {SELECTION_NAMES.home.toLowerCase()} · {SELECTION_NAMES.draw.toLowerCase()} ·{" "}
          {SELECTION_NAMES.away.toLowerCase()}.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}

const TABS = ["sinais", "odds", "automatico"] as const;

export default function BettingPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <BettingContent />
    </Suspense>
  );
}

function BettingContent() {
  const [tab, setTab] = useUrlTab("/apostas", TABS, "sinais");
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={SignalIcon}
        title="Sinais e apostas no papel"
        summary="Sinais dos componentes aprovados, Modo Automático e fotos de odds."
        about={
          <>
            Toda aposta é fictícia, registrada com a odd do momento e sob o Agente de Risco: no máximo 1% da banca,{" "}
            <Term id="kelly-fracionado">1/4 de Kelly</Term>, odds de 1,40 a 5,00 e uma aposta por mercado por jogo. O
            botão &quot;Parar tudo&quot; no topo trava tudo na hora.
          </>
        }
      />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTab value="sinais">Sinais</TabsTab>
          <TabsTab value="odds">Odds e palpite manual</TabsTab>
          <TabsTab value="automatico">Modo Automático</TabsTab>
        </TabsList>
        <TabsPanel value="sinais">
          <SignalsCard />
        </TabsPanel>
        <TabsPanel value="odds">
          <OddsCard />
        </TabsPanel>
        <TabsPanel value="automatico">
          <AutoModeCard />
        </TabsPanel>
      </Tabs>
    </div>
  );
}
