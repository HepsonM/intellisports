"use client";

import { ChevronDown, ChevronRight, Search } from "lucide-react";
import { useState } from "react";

import { TeamLogo } from "@/components/explore/parts";
import { EmptyState } from "@/components/states";
import { pressurePhrase } from "@/lib/games";
import type { BoardRow, LiveBoard as LiveBoardData } from "@/lib/types";
import { cn } from "@/lib/utils";

const PERIODS: Record<string, string> = { HT: "Int", FT: "Fim", AET: "Fim", PEN: "Pên", BT: "Int", P: "Pên" };
const pct = (x: number) => `${Math.round(x * 100)}%`;
const STATUS_TABS = [
  { key: "", label: "Todos" },
  { key: "live", label: "Ao vivo" },
  { key: "scheduled", label: "Por vir" },
  { key: "finished", label: "Encerrados" },
] as const;
const STATUS_ORDER = { live: 0, scheduled: 1, finished: 2 } as const;

/** Ordens da lista. As de números (pressão, chutes, escanteios) só descrevem o jogo: não indicam onde apostar. */
const ORDERS = [
  { key: "campeonato", label: "Campeonato" },
  { key: "horario", label: "Horário" },
  { key: "pressure", label: "Pressão agora" },
  { key: "shots", label: "Chutes" },
  { key: "shots_on", label: "Chutes no gol" },
  { key: "corners", label: "Escanteios" },
] as const;
type Order = (typeof ORDERS)[number]["key"];
const STAT_LABEL: Record<string, string> = {
  pressure: "Pressão (10 min)",
  shots: "Chutes",
  shots_on: "Chutes no gol",
  corners: "Escanteios",
};

/** O par (mandante, visitante) da estatística da ordem escolhida; pressão é o índice dos últimos 10 minutos. */
function pairOf(row: BoardRow, key: string): [number, number] | null {
  if (key === "pressure") return row.pressure_now;
  return row.stats[key] ?? null;
}

function brasiliaTime(iso: string) {
  return new Date(iso).toLocaleTimeString("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

const plain = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** Linha do jogo na mesma língua da Hoje: chances (mercado antes, modelo ao vivo durante) e a frase de pressão. */
function Reading({ row }: { row: BoardRow }) {
  if (row.status === "finished") {
    if (!row.result || row.result_prob === null) return null;
    const what = row.result === "draw" ? "o empate" : `a vitória do ${row.result === "home" ? row.home : row.away}`;
    return (
      <>
        Antes do jogo, o mercado dava {pct(row.result_prob)} para {what}.
      </>
    );
  }
  if (row.status === "live") {
    const phrase = pressurePhrase(row, row.pressure_now);
    return (
      <>
        {row.probs && (
          <>
            Agora: {pct(row.probs[0])} · empate {pct(row.probs[1])} · {pct(row.probs[2])}
          </>
        )}
        {row.probs && phrase ? " · " : ""}
        {phrase && (
          <span
            className="text-foreground"
            title={
              row.pressure_now
                ? `Índice de pressão ${row.pressure_now[0].toFixed(0)} × ${row.pressure_now[1].toFixed(0)} (0–100, em teste)`
                : undefined
            }
          >
            {phrase}
          </span>
        )}
      </>
    );
  }
  if (!row.market) return <>Sem odds do mercado ainda.</>;
  return (
    <>
      Mercado: {pct(row.market.home)} · empate {pct(row.market.draw)} · {pct(row.market.away)}
    </>
  );
}

function Row({
  row,
  selected,
  onSelect,
  stat,
}: {
  row: BoardRow;
  selected: boolean;
  onSelect: (id: number) => void;
  stat?: string;
}) {
  const pair = stat ? pairOf(row, stat) : null;
  const clock =
    row.status === "live"
      ? (PERIODS[row.period ?? ""] ?? `${row.minute ?? 0}'`)
      : row.status === "finished"
        ? "Fim"
        : brasiliaTime(row.kickoff_utc);
  const score = (n: number | null) => (row.status === "scheduled" ? "" : (n ?? 0));
  const reds = (n: number) =>
    n > 0 ? (
      <span
        className="bg-down inline-block h-3 w-2 rounded-[1px]"
        title={`${n} expulsão(ões)`}
        aria-label={`${n} vermelho`}
      />
    ) : null;
  return (
    <li>
      <button
        type="button"
        onClick={() => onSelect(row.match_id)}
        aria-current={selected ? "true" : undefined}
        className={cn(
          "grid w-full grid-cols-[3rem_minmax(0,1fr)_1.5rem] items-start gap-x-2 px-2 py-2 text-left",
          selected ? "bg-primary/10 shadow-[inset_3px_0_0_var(--primary)]" : "hover:bg-muted/50",
          row.status === "finished" && "opacity-70",
        )}
      >
        <span
          className={cn(
            "pt-0.5 text-center text-sm tabular-nums",
            row.status === "live" ? "text-primary font-semibold" : "text-muted-foreground",
          )}
        >
          {clock}
        </span>
        <span className="flex min-w-0 flex-col gap-0.5">
          {(["home", "away"] as const).map((side) => (
            <span key={side} className="flex items-center gap-1.5">
              <TeamLogo
                apiId={side === "home" ? row.home_api_id : row.away_api_id}
                name={side === "home" ? row.home : row.away}
                size={16}
              />
              <span className="truncate text-sm">{side === "home" ? row.home : row.away}</span>
              {reds(side === "home" ? row.reds[0] : row.reds[1])}
              <span className="font-heading ml-auto text-sm font-bold tabular-nums">
                {score(side === "home" ? row.home_goals : row.away_goals)}
              </span>
            </span>
          ))}
          <span className="text-muted-foreground text-xs">
            <Reading row={row} />
          </span>
          {stat && pair && (
            <span className="flex items-baseline gap-1.5 text-xs tabular-nums">
              <span className="text-muted-foreground">{STAT_LABEL[stat]}:</span>
              <b className="text-home">{pair[0].toFixed(0)}</b>
              <span className="text-muted-foreground">×</span>
              <b className="text-away">{pair[1].toFixed(0)}</b>
              <span className="text-muted-foreground">(total {(pair[0] + pair[1]).toFixed(0)})</span>
            </span>
          )}
        </span>
        <ChevronRight className="text-muted-foreground mt-1 size-4" aria-hidden="true" />
      </button>
    </li>
  );
}

function Group({
  title,
  rows,
  selected,
  onSelect,
  defaultOpen,
}: {
  title: string;
  rows: BoardRow[];
  selected: number | null;
  onSelect: (id: number) => void;
  defaultOpen: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const live = rows.filter((r) => r.status === "live").length;
  return (
    <section className="border-b last:border-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="hover:bg-muted/40 flex w-full items-center gap-2 px-1 py-2 text-left"
      >
        {open ? <ChevronDown className="size-4 shrink-0" /> : <ChevronRight className="size-4 shrink-0" />}
        <span className="text-sm font-semibold">{title}</span>
        <span className="text-muted-foreground text-xs">
          {rows.length} jogo{rows.length > 1 ? "s" : ""}
          {live ? ` · ${live} ao vivo` : ""}
        </span>
      </button>
      {open && (
        <ul className="divide-y pb-1">
          {rows.map((r) => (
            <Row key={r.match_id} row={r} selected={selected === r.match_id} onSelect={onSelect} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** Quadro "Jogos agora": em andamento, começando nas próximas 3 horas e encerrados há pouco. */
export function LiveBoard({
  data,
  selected,
  onSelect,
}: {
  data: LiveBoardData;
  selected: number | null;
  onSelect: (matchId: number) => void;
}) {
  const [status, setStatus] = useState<string>("");
  const [order, setOrder] = useState<Order>("campeonato");
  const [query, setQuery] = useState("");
  const needle = plain(query).trim();
  const rows = data.rows.filter(
    (r) =>
      (!status || r.status === status) &&
      (!needle || plain(`${r.home} ${r.away} ${r.league_name} ${r.league_country}`).includes(needle)),
  );
  const count = (s: string) => data.rows.filter((r) => !s || r.status === s).length;
  const sorted = [...rows].sort(
    (a, b) =>
      STATUS_ORDER[a.status] - STATUS_ORDER[b.status] ||
      (a.status === "live" ? (b.minute ?? 0) - (a.minute ?? 0) : 0) ||
      a.kickoff_utc.localeCompare(b.kickoff_utc),
  );
  const leagues = new Map<string, BoardRow[]>();
  for (const r of sorted) leagues.set(r.league, [...(leagues.get(r.league) ?? []), r]);
  const groups = [...leagues.values()]
    .map((list) => ({
      key: list[0].league,
      title: `${list[0].league_name}${list[0].league_country ? ` (${list[0].league_country})` : ""}`,
      list,
      live: list.some((r) => r.status === "live"),
      order: list[0].league_order,
    }))
    .sort((a, b) => Number(b.live) - Number(a.live) || a.order - b.order || a.title.localeCompare(b.title));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {STATUS_TABS.map((t) => (
            <button
              key={t.key || "todos"}
              type="button"
              aria-pressed={status === t.key}
              onClick={() => setStatus(t.key)}
              className={cn(
                "h-8 rounded-full border px-3 text-xs",
                status === t.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
              )}
            >
              {t.label} {count(t.key)}
            </button>
          ))}
        </div>
        <label className="text-muted-foreground flex items-center gap-1.5 text-xs">
          Ordenar por
          <select
            value={order}
            onChange={(e) => setOrder(e.target.value as Order)}
            className="bg-background text-foreground h-8 rounded-lg border px-2 text-xs"
          >
            {ORDERS.map((o) => (
              <option key={o.key} value={o.key}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="relative">
        <Search
          className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2"
          aria-hidden="true"
        />
        <span className="sr-only">Buscar time ou campeonato</span>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Buscar time ou campeonato"
          className="bg-background h-8 w-full rounded-lg border pr-2 pl-8 text-xs"
        />
      </label>
      {rows.length === 0 ? (
        <EmptyState title={data.rows.length ? "Nenhum jogo com esse filtro" : "Nenhum jogo agora"}>
          {data.rows.length
            ? "Troque a situação ou a busca."
            : "O quadro mostra os jogos rolando, os que começam nas próximas 3 horas e os encerrados há pouco."}
        </EmptyState>
      ) : order === "campeonato" ? (
        <div className="flex flex-col">
          {groups.map((g) => (
            <Group
              key={`${g.key}-${needle ? "q" : ""}`}
              title={g.title}
              rows={g.list}
              selected={selected}
              onSelect={onSelect}
              defaultOpen={g.live || Boolean(needle) || groups.length <= 4}
            />
          ))}
        </div>
      ) : order === "horario" ? (
        <ul className="divide-y">
          {[...rows]
            .sort((a, b) => a.kickoff_utc.localeCompare(b.kickoff_utc))
            .map((r) => (
              <Row key={r.match_id} row={r} selected={selected === r.match_id} onSelect={onSelect} />
            ))}
        </ul>
      ) : (
        <ul className="divide-y">
          {[...rows]
            .sort((a, b) => {
              const total = (r: BoardRow) => {
                const pr = pairOf(r, order);
                return pr ? pr[0] + pr[1] : -1;
              };
              return STATUS_ORDER[a.status] - STATUS_ORDER[b.status] || total(b) - total(a);
            })
            .map((r) => (
              <Row key={r.match_id} row={r} selected={selected === r.match_id} onSelect={onSelect} stat={order} />
            ))}
        </ul>
      )}
      <p className="text-muted-foreground border-t pt-2 text-[11px] leading-relaxed">
        Chances: mercado sem margem antes do apito; com a bola rolando, o modelo ao vivo (placar, minuto, força dos
        times e expulsões). A frase vem do índice de pressão dos últimos 10 minutos, ainda em teste: descreve, não prevê
        gol.
      </p>
    </div>
  );
}
