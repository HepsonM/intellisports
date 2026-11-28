"use client";

import { ChevronDown, Minus, Plus, Scale, Whistle } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { TeamLogo } from "@/components/explore/parts";
import { Callout } from "@/components/patterns/callout";
import { Term } from "@/components/term";
import { cn } from "@/lib/utils";
import {
  BOOK_NAMES,
  br,
  type LadderRow,
  type LinesDetail,
  MARKETS,
  pct,
  priceTime,
  pts,
  type TeamAverages,
} from "@/lib/lines";

type Scope = "home" | "away";
type Win = "L5" | "L10" | "L20" | "Temp" | "H2H";
const WINDOWS: Win[] = ["L5", "L10", "L20", "Temp", "H2H"];

function Panel({ className, children }: { className?: string; children: React.ReactNode }) {
  return <section className={cn("bg-card flex flex-col gap-3 rounded-2xl border p-4", className)}>{children}</section>;
}

function Label({ children }: { children: React.ReactNode }) {
  return <span className="text-muted-foreground text-[11px] font-medium tracking-wider uppercase">{children}</span>;
}

function Stat({ label, value, hint, tone }: { label: string; value: string; hint: string; tone?: "value" | "muted" }) {
  return (
    <div className="bg-card flex flex-col gap-1 rounded-xl border p-3">
      <Label>{label}</Label>
      <span
        className={cn(
          "font-heading text-2xl font-bold tabular-nums",
          tone === "value" && "text-primary",
          tone === "muted" && "text-muted-foreground",
        )}
      >
        {value}
      </span>
      <span className="text-muted-foreground text-xs">{hint}</span>
    </div>
  );
}

/** Ficha de linha de um mercado (cartões, escanteios): projeção, acerto do passado sempre ao lado do preço, médias, árbitro e escada. */
export function LineDetail({
  data,
  marketHref = (key: string) => `/mercados?aba=projecoes&m=${key}&id=${data.match_id}`,
  liveHref = `/jogo?id=${data.match_id}&aba=aovivo`,
  inGame = false,
}: {
  data: LinesDetail;
  marketHref?: (key: string) => string;
  liveHref?: string;
  inGame?: boolean;
}) {
  const priced = data.ladder.filter((r) => r.fair !== null);
  const nearest = [...data.ladder].sort(
    (a, b) => Math.abs(a.line - data.projection.lam) - Math.abs(b.line - data.projection.lam),
  )[0];
  const start =
    (data.value_line && data.ladder.find((r) => r.line === data.value_line?.line)) ??
    priced.find((r) => r.line === nearest.line) ??
    nearest;
  const [lineValue, setLine] = useState<number>(start.line);
  const [scope, setScope] = useState<Scope>("away");
  const [win, setWin] = useState<Win>("L10");
  const [avgWindow, setAvgWindow] = useState<"last20" | "season">("last20");
  const [why, setWhy] = useState(false);

  const row: LadderRow = data.ladder.find((r) => r.line === lineValue) ?? start;
  const index = data.ladder.indexOf(row);
  const teamName = scope === "home" ? data.home.name : data.away.name;

  const seriesFor = useMemo(
    () => (w: Win) => {
      if (w === "H2H") return data.series.h2h.map((g) => ({ date: g.date, label: g.score, total: g.total }));
      const all = data.series[scope];
      const games =
        w === "Temp" ? all.filter((g) => g.season === data.season) : all.slice(0, { L5: 5, L10: 10, L20: 20 }[w]);
      return games.map((g) => ({ date: g.date, label: g.opponent, total: g.total }));
    },
    [data, scope],
  );
  const rate = (w: Win) => {
    const xs = seriesFor(w);
    const hit = xs.filter((g) => g.total > row.line).length;
    return { hit, n: xs.length, text: xs.length ? pct(hit / xs.length) : "–" };
  };
  const current = rate(win);
  const bars = seriesFor(win).slice().reverse();
  const maxV = Math.max(row.line + 1, ...bars.map((b) => b.total));
  const lam = data.projection.lam;
  const league = data.projection.league_mean;
  const value = data.value_line;
  const book = data.book ? (BOOK_NAMES[data.book] ?? data.book) : null;

  const role = win === "H2H" ? null : data.series_roles?.[scope];
  const seriesCaption =
    data.market === "cards"
      ? "Cartões no jogo (amarelo 1, vermelho 2)"
      : win === "H2H" && data.side
        ? `Escanteios do ${data.side === "home" ? data.home.name : data.away.name} nos confrontos`
        : role === "for"
          ? `Escanteios que o ${teamName} fez em cada jogo`
          : role === "against"
            ? `Escanteios que o ${teamName} cedeu em cada jogo`
            : data.market_name;

  const linePanel = (
    <Panel>
      <Label>Linha</Label>
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          aria-label="Diminuir a linha"
          disabled={index <= 0}
          onClick={() => setLine(data.ladder[index - 1].line)}
          className="bg-muted flex size-11 items-center justify-center rounded-lg border disabled:opacity-40"
        >
          <Minus className="size-4" aria-hidden="true" />
        </button>
        <span className="font-heading text-primary text-2xl font-bold">Mais de {br(row.line)}</span>
        <button
          type="button"
          aria-label="Aumentar a linha"
          disabled={index >= data.ladder.length - 1}
          onClick={() => setLine(data.ladder[index + 1].line)}
          className="bg-muted flex size-11 items-center justify-center rounded-lg border disabled:opacity-40"
        >
          <Plus className="size-4" aria-hidden="true" />
        </button>
      </div>
      {row.over !== null && row.under !== null ? (
        <span className="text-muted-foreground text-xs">
          {book}: mais {br(row.over, 2)} · menos {br(row.under, 2)} · margem {br((row.margin ?? 0) * 100, 1)}% · preço
          de {priceTime(data.price_at)}
        </span>
      ) : (
        <span className="text-muted-foreground text-xs">Sem preço da casa nesta linha.</span>
      )}
      {row.fair_odd !== null && (
        <span className="text-xs">
          Odd justa pelo modelo: <span className="font-semibold">{br(row.fair_odd, 2)}</span>
          {row.over !== null && (row.over > row.fair_odd ? " · a casa paga mais" : " · a casa paga menos")}
        </span>
      )}
    </Panel>
  );

  return (
    <div className="flex flex-col gap-4">
      {data.status !== "scheduled" && !inGame && (
        <div className="border-warning/50 bg-warning/10 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm">
          <span>
            {data.status === "finished" ? "Este jogo já terminou." : "Este jogo já começou."} Esta é a análise de antes
            do apito (projeção e preço pré-jogo).
          </span>
          <Link href={liveHref} className="text-primary font-semibold hover:underline">
            Ver o acompanhamento do jogo
          </Link>
        </div>
      )}
      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex shrink-0 -space-x-2">
              <TeamLogo apiId={data.home.api_id} name={data.home.name} size={36} />
              <TeamLogo apiId={data.away.api_id} name={data.away.name} size={36} />
            </div>
            <div className="flex min-w-0 flex-col">
              <span className="font-heading truncate text-lg font-semibold">
                {data.home.name} × {data.away.name}
              </span>
              <span className="text-muted-foreground text-xs">
                {data.league_name} ·{" "}
                {new Date(data.kickoff).toLocaleString("pt-BR", {
                  weekday: "short",
                  day: "2-digit",
                  month: "2-digit",
                  hour: "2-digit",
                  minute: "2-digit",
                  timeZone: "America/Sao_Paulo",
                })}{" "}
                · {data.referee ? `árbitro ${data.referee}` : "árbitro ainda não anunciado"}
              </span>
            </div>
          </div>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Mercado">
            {MARKETS.map((m) => (
              <Link
                key={m.key}
                href={marketHref(m.key)}
                aria-current={m.key === data.market ? "page" : undefined}
                className={cn(
                  "flex h-9 items-center rounded-lg border px-3 text-sm",
                  m.key === data.market ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
                )}
              >
                {m.label}
              </Link>
            ))}
          </div>
        </div>
      </Panel>

      <div className="grid gap-4 lg:grid-cols-[17rem_minmax(0,1fr)_20rem]">
        {/* Coluna da linha: escolha, linha de valor e escada (no celular, depois dos números e do gráfico) */}
        <div className="order-2 flex flex-col gap-4 lg:order-none">
          <div className="hidden lg:block">{linePanel}</div>

          <Panel>
            <Label>Linha de valor</Label>
            {value === null ? (
              <span className="text-muted-foreground text-sm">
                Sem preço da casa ainda. As linhas são buscadas a cada 3 horas para os jogos das próximas 48 horas.
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setLine(value.line)}
                className={cn(
                  "flex flex-col items-start gap-1 rounded-xl border p-3 text-left",
                  value.value ? "border-primary bg-primary/10" : "bg-muted/40",
                )}
              >
                <span className="font-heading text-lg font-bold">
                  {value.side === "over" ? "Mais" : "Menos"} de {br(value.line)} a {br(value.odd ?? 0, 2)}
                </span>
                <span className="text-muted-foreground text-xs">
                  Modelo {pct(value.model)} (odd justa {br(value.fair_odd ?? 0, 2)}) × casa sem margem{" "}
                  {pct(value.market_prob)} ({pts(value.edge)})
                </span>
                <span className={cn("text-xs font-semibold", value.value ? "text-primary" : "text-muted-foreground")}>
                  {value.value
                    ? "Passa da folga mínima de +5 pts"
                    : "Melhor diferença, mas abaixo da folga de +5 pts: sem valor"}
                </span>
              </button>
            )}
          </Panel>

          <Panel>
            <Label>Escada de linhas</Label>
            <div className="text-muted-foreground grid grid-cols-4 gap-1 px-2 text-[11px]">
              <span>Linha</span>
              <span>Modelo</span>
              <span>Casa</span>
              <span>Dif.</span>
            </div>
            <div className="flex flex-col gap-1">
              {data.ladder.map((r) => (
                <button
                  key={r.line}
                  type="button"
                  onClick={() => setLine(r.line)}
                  aria-pressed={r.line === row.line}
                  className={cn(
                    "grid h-10 grid-cols-4 items-center gap-1 rounded-lg border px-2 text-left text-sm tabular-nums",
                    r.line === row.line ? "border-primary bg-primary/10" : "bg-muted/40 border-transparent",
                  )}
                >
                  <span>+{br(r.line)}</span>
                  <span>{pct(r.model)}</span>
                  <span>{r.fair === null ? "–" : pct(r.fair)}</span>
                  <span
                    className={cn("font-semibold", r.value || r.value_under ? "text-primary" : "text-muted-foreground")}
                    title={
                      r.edge !== null && r.edge < 0
                        ? "Negativo: o modelo dá menos que a casa (valor seria no menos)"
                        : undefined
                    }
                  >
                    {r.edge === null ? "–" : `${br(r.edge * 100, 1)}${r.value_under ? " ↓" : ""}`}
                  </span>
                </button>
              ))}
            </div>
            <span className="text-muted-foreground text-[11px] leading-relaxed">
              {book ? (
                <>
                  Casa = {book}, sem a <Term id="margem">margem</Term>.
                </>
              ) : (
                "Ainda sem preço da casa."
              )}{" "}
              A diferença só ganha cor acima de +5 pontos e com odd entre 1,40 e 5,00.
            </span>
          </Panel>
        </div>

        {/* Coluna central: números, gráfico e médias (no celular, primeiro) */}
        <div className="order-1 flex min-w-0 flex-col gap-4 lg:order-none">
          <div className="lg:hidden">{linePanel}</div>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Stat label="Projeção" value={br(lam)} hint={`${data.unit} · liga ${br(league)}`} />
            <Stat
              label="Bateu a linha"
              value={current.text}
              hint={`${current.hit} de ${current.n} · ${win === "Temp" ? "temporada" : win}`}
            />
            <Stat
              label="Chance · modelo"
              value={pct(row.model)}
              hint={row.fair === null ? "casa: sem preço" : `casa sem margem: ${pct(row.fair)}`}
            />
            <Stat
              label="Valor"
              value={
                row.edge === null
                  ? "–"
                  : row.value
                    ? `Mais ${pts(row.edge)}`
                    : row.value_under
                      ? `Menos ${pts(-row.edge)}`
                      : "Sem valor"
              }
              hint={
                row.edge === null
                  ? "sem preço nesta linha"
                  : `mais ${pts(row.edge)} · menos ${pts(-row.edge)}; mínimo +5`
              }
              tone={row.value || row.value_under ? "value" : "muted"}
            />
          </div>

          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex gap-2" role="group" aria-label="Série do gráfico">
                {(["home", "away"] as Scope[]).map((s) => {
                  const on = scope === s && win !== "H2H";
                  return (
                    <button
                      key={s}
                      type="button"
                      aria-pressed={on}
                      onClick={() => {
                        setScope(s);
                        if (win === "H2H") setWin("L10");
                      }}
                      className={cn(
                        "flex h-10 items-center gap-2 rounded-lg border px-3 text-sm font-semibold",
                        on ? "border-primary bg-primary/10" : "border-border",
                      )}
                    >
                      <TeamLogo
                        apiId={s === "home" ? data.home.api_id : data.away.api_id}
                        name={s === "home" ? data.home.name : data.away.name}
                        size={18}
                      />
                      <span className="max-w-[8rem] truncate">{s === "home" ? data.home.name : data.away.name}</span>
                    </button>
                  );
                })}
              </div>
              <span className="text-muted-foreground text-xs">{seriesCaption}</span>
            </div>

            <div
              className="relative flex h-52 items-end gap-1 border-b pl-7"
              role="img"
              aria-label={`${data.unit} nos ${bars.length} jogos (${win === "H2H" ? "confronto direto" : teamName}); ${current.hit} passaram da linha ${br(row.line)}`}
            >
              <div
                className="absolute right-0 left-7 z-10 border-t-2 border-dashed border-current"
                style={{ bottom: `${(row.line / maxV) * 100}%` }}
                aria-hidden="true"
              >
                <span className="bg-card absolute -top-2.5 -left-7 px-0.5 text-[11px]">{br(row.line)}</span>
              </div>
              {bars.map((b, i) => (
                <div key={i} className="flex h-full min-w-0 flex-1 flex-col justify-end">
                  <span className="pb-0.5 text-center text-[11px] font-semibold tabular-nums">{b.total}</span>
                  <div
                    className={cn("rounded-t", b.total > row.line ? "bg-primary" : "bg-muted-foreground/40")}
                    style={{ height: `${Math.max(2, (b.total / maxV) * 100 - 8)}%` }}
                  />
                </div>
              ))}
              {bars.length === 0 && (
                <span className="text-muted-foreground m-auto text-sm">Sem jogos neste recorte.</span>
              )}
            </div>
            <div className="flex gap-1 pl-7">
              {bars.map((b, i) => (
                <div key={i} className="flex min-w-0 flex-1 flex-col items-center">
                  <span className="text-muted-foreground text-[10px]">
                    {b.date.slice(8, 10)}/{b.date.slice(5, 7)}
                  </span>
                  {bars.length <= 12 && (
                    <span className="text-muted-foreground max-w-full truncate text-[10px]">{b.label}</span>
                  )}
                </div>
              ))}
            </div>

            <div className="bg-muted/50 grid grid-cols-5 gap-1 rounded-xl p-1" role="group" aria-label="Recorte">
              {WINDOWS.map((w) => (
                <button
                  key={w}
                  type="button"
                  aria-pressed={win === w}
                  onClick={() => setWin(w)}
                  className={cn(
                    "flex h-12 flex-col items-center justify-center rounded-lg",
                    win === w ? "bg-card text-primary" : "",
                  )}
                >
                  <span className="text-muted-foreground text-[11px]">{w === "Temp" ? "Temp." : w}</span>
                  <span className="font-heading text-sm font-bold">{rate(w).text}</span>
                </button>
              ))}
            </div>
            <Callout tone="honest" title="Acertar muito não é lucro">
              O gráfico conta o passado; o preço já sabe disso.{" "}
              {row.fair === null
                ? "Sem preço nesta linha, não dá para saber se existe valor."
                : `Na linha ${br(row.line)}, a casa dá ${pct(row.fair)} para o mais (sem a margem) e o modelo, ${pct(row.model)}.`}{" "}
              Valor só existe quando o modelo passa do mercado por uma folga, e isso precisa se confirmar em centenas de
              jogos.
            </Callout>
          </Panel>

          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Label>Média de cada time</Label>
              <div className="bg-muted/50 flex gap-1 rounded-lg p-1" role="group" aria-label="Período das médias">
                {(["last20", "season"] as const).map((k) => (
                  <button
                    key={k}
                    type="button"
                    aria-pressed={avgWindow === k}
                    onClick={() => setAvgWindow(k)}
                    className={cn(
                      "h-8 rounded-md px-3 text-xs font-semibold",
                      avgWindow === k ? "bg-card text-primary" : "text-muted-foreground",
                    )}
                  >
                    {k === "last20" ? "Últimos 20" : "Temporada"}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex flex-col gap-3">
              {(["home", "away"] as const).map((side) => {
                const t: TeamAverages = data.team_stats[side][avgWindow];
                const team = data[side];
                const fmt = (x: number | null) => (x === null ? "–" : br(x));
                const cells: [string, number | null, boolean][] = [
                  [data.market === "cards" ? "Recebe" : "A favor", t.for, true],
                  [data.market === "cards" ? "Adversário recebe" : "Contra", t.against, false],
                  ["Total no jogo", t.total, false],
                  [data.aux_label[0], t.aux, false],
                  [data.aux_label[1], t.aux_drawn, false],
                ];
                return (
                  <div key={side} className="flex flex-col gap-2 border-t pt-3 first:border-t-0 first:pt-0">
                    <span className="flex items-center gap-2 text-sm font-semibold">
                      <TeamLogo apiId={team.api_id} name={team.name} size={20} />
                      <span className="truncate">{team.name}</span>
                      <span className="text-muted-foreground text-xs font-normal">· {t.games} jogos</span>
                    </span>
                    <dl className="grid grid-cols-3 gap-2 sm:grid-cols-5">
                      {cells.map(([label, v, strong]) => (
                        <div key={label} className="bg-muted/40 flex flex-col gap-0.5 rounded-lg p-2">
                          <dt className="text-muted-foreground text-[11px] leading-tight">{label}</dt>
                          <dd className={cn("font-heading text-lg tabular-nums", strong && "text-primary font-bold")}>
                            {fmt(v)}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                );
              })}
            </div>
            <span className="text-muted-foreground text-[11px]">
              Médias por jogo, em qualquer competição do banco. Liga: {br(league)} {data.unit} por jogo.
            </span>
          </Panel>
        </div>

        {/* Coluna da explicação: árbitro e por que (no celular, por último) */}
        <div className="order-3 flex flex-col gap-4 lg:order-none">
          {data.uses_referee && (
            <Panel>
              <div className="flex items-center gap-2">
                <Whistle className="text-muted-foreground size-4" aria-hidden="true" />
                <Label>Árbitro</Label>
              </div>
              {data.referee_stats === null ? (
                <span className="text-muted-foreground text-sm">
                  Ainda não anunciado. Quando a API-Football anunciar, ele entra na projeção na rodada seguinte (a cada
                  6 horas).
                </span>
              ) : (
                <>
                  <span className="font-heading text-lg font-semibold">{data.referee_stats.name}</span>
                  <div className="grid grid-cols-2 gap-2">
                    <div className="bg-muted/40 rounded-lg p-2">
                      <span className="text-muted-foreground block text-[11px]">Média dele</span>
                      <span className="font-heading text-xl font-bold">
                        {data.referee_stats.avg === null ? "–" : br(data.referee_stats.avg)}
                      </span>
                    </div>
                    <div className="bg-muted/40 rounded-lg p-2">
                      <span className="text-muted-foreground block text-[11px]">Média da liga</span>
                      <span className="font-heading text-xl font-bold">{br(data.referee_stats.league_mean)}</span>
                    </div>
                  </div>
                  <span className="text-muted-foreground text-xs">
                    {data.referee_stats.games} jogos no histórico ({data.referee_stats.season_games} nesta temporada)
                  </span>
                  {data.referee_stats.last.length > 0 && (
                    <ul className="flex flex-col gap-1 text-xs">
                      {data.referee_stats.last.map((g, i) => (
                        <li key={i} className="flex justify-between gap-2">
                          <span className="text-muted-foreground truncate">
                            {g.date.slice(8, 10)}/{g.date.slice(5, 7)} · {g.home} × {g.away}
                          </span>
                          <span className={cn("font-semibold tabular-nums", g.total > row.line && "text-primary")}>
                            {g.total}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </Panel>
          )}

          <Panel>
            <button
              type="button"
              aria-expanded={why}
              onClick={() => setWhy(!why)}
              className="flex h-10 items-center justify-between text-left text-sm font-semibold lg:pointer-events-none"
            >
              <span className="flex items-center gap-2">
                <Scale className="text-muted-foreground size-4" aria-hidden="true" />
                Por que {br(lam)} {data.unit}?
              </span>
              <ChevronDown
                className={cn("size-4 transition-transform lg:hidden", why && "rotate-180")}
                aria-hidden="true"
              />
            </button>
            <div className={cn("flex-col gap-3", why ? "flex" : "hidden lg:flex")}>
              <span className="text-muted-foreground text-xs leading-relaxed">
                Começa na média da liga ({br(league)}) e cada fator puxa para cima ou para baixo, com o peso que o
                modelo aprendeu em ~60 mil jogos.
              </span>
              {data.factors.map((f) => (
                <div key={f.key} className="flex flex-col gap-1">
                  <div className="flex justify-between gap-2 text-sm">
                    <span>{f.label}</span>
                    <span
                      className={cn(
                        "font-semibold tabular-nums",
                        f.neutral ? "text-muted-foreground" : f.effect >= 0 ? "text-warning" : "text-sky-400",
                      )}
                    >
                      {f.neutral ? "neutro" : `${f.effect >= 0 ? "+" : "−"}${br(Math.abs(f.effect) * 100, 1)}%`}
                    </span>
                  </div>
                  <div className="bg-muted h-1.5 overflow-hidden rounded-full">
                    <div
                      className={cn("h-full", f.effect >= 0 ? "bg-warning" : "bg-sky-400")}
                      style={{ width: `${Math.min(100, (Math.abs(f.effect) / 0.08) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </Panel>
          <span className="text-muted-foreground px-1 text-[11px] leading-relaxed">
            Modelo em estudo, ainda sem prova de valor contra a odd. Não é sinal de aposta. A maioria dos apostadores
            perde dinheiro por causa da margem das casas.
          </span>
        </div>
      </div>
    </div>
  );
}
