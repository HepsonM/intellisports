"use client";

import { Bell, ChevronRight, Crown, Flame } from "lucide-react";
import { useMemo, useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { EmptyState } from "@/components/states";
import { Term } from "@/components/term";
import { formatPct } from "@/lib/api";
import { LEAGUE_NAMES, LIVE_LEAGUE_ORDER } from "@/lib/football";
import type { BoardRow, LiveBoard as LiveBoardData } from "@/lib/types";
import { cn } from "@/lib/utils";

const STALE_MINUTES = 5;
const PERIODS: Record<string, string> = { HT: "Int", FT: "Fim", AET: "Fim", PEN: "Pên", BT: "Int", P: "Pên" };

type Sort = "time" | "pressure";

function brasiliaTime(iso: string) {
  return new Date(iso).toLocaleTimeString("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Sao_Paulo",
  });
}

function leagueRank(league: string) {
  const i = LIVE_LEAGUE_ORDER.indexOf(league);
  return i < 0 ? LIVE_LEAGUE_ORDER.length : i;
}

function maxPressure(row: BoardRow) {
  return row.pressure_now ? Math.max(row.pressure_now[0], row.pressure_now[1]) : -1;
}

/** Barras do momento: mandante para cima, visitante para baixo, um minuto por barra (últimos 20). */
function Momentum({ points, fluid = false }: { points: BoardRow["momentum"]; fluid?: boolean }) {
  const width = 140;
  const height = fluid ? 18 : 40;
  const mid = height / 2;
  const slot = width / 20;
  if (!points.length)
    return fluid ? null : <div className="text-muted-foreground w-[140px] text-center text-xs">–</div>;
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className={fluid ? "h-[18px] w-full" : "h-10 w-[140px]"}
      role="img"
      aria-label="Momento dos últimos 20 minutos"
    >
      <line x1={0} x2={width} y1={mid} y2={mid} className="stroke-border" strokeWidth={fluid ? 0.5 : 1} />
      {points.map((p, i) => {
        const x = (20 - points.length + i) * slot + 0.5;
        const h = (Math.min(100, p.home) / 100) * (mid - 1);
        const a = (Math.min(100, p.away) / 100) * (mid - 1);
        return (
          <g key={p.minute}>
            {h > 0.3 && <rect x={x} y={mid - h} width={slot - 1} height={h} rx={0.5} className="fill-home" />}
            {a > 0.3 && <rect x={x} y={mid} width={slot - 1} height={a} rx={0.5} className="fill-away" />}
          </g>
        );
      })}
    </svg>
  );
}

function PressureNow({ value }: { value: BoardRow["pressure_now"] }) {
  if (!value) return <span className="text-muted-foreground text-xs">–</span>;
  return (
    <div className="flex w-16 flex-col gap-1.5" aria-label={`Pressão agora: ${value[0]} contra ${value[1]}`}>
      {(["up", "down"] as const).map((tone, i) => (
        <div key={tone} className="bg-muted h-1.5 overflow-hidden rounded-full">
          <div
            className={cn("h-full rounded-full transition-[width] duration-500", tone === "up" ? "bg-home" : "bg-away")}
            style={{ width: `${Math.min(100, value[i])}%` }}
          />
        </div>
      ))}
    </div>
  );
}

function Pair({ value, digits = 0, label }: { value?: [number, number]; digits?: number; label: string }) {
  const show = (v: number) =>
    v.toLocaleString("pt-BR", { maximumFractionDigits: digits, minimumFractionDigits: digits });
  return (
    <div className="flex w-12 flex-col items-end text-xs leading-5 tabular-nums" aria-label={label}>
      <span>{value ? show(value[0]) : "–"}</span>
      <span>{value ? show(value[1]) : "–"}</span>
    </div>
  );
}

function Clock({ row, now }: { row: BoardRow; now: number }) {
  if (row.status === "scheduled") {
    return <span className="text-muted-foreground text-xs tabular-nums">{brasiliaTime(row.kickoff_utc)}</span>;
  }
  const stale =
    row.status === "live" &&
    row.last_update !== null &&
    now - new Date(row.last_update).getTime() > STALE_MINUTES * 60_000;
  const label = row.period && PERIODS[row.period] ? PERIODS[row.period] : row.minute !== null ? `${row.minute}'` : "–";
  return (
    <span
      className={cn(
        "flex items-center gap-1 text-xs font-semibold tabular-nums",
        row.status === "live" && !stale ? "text-primary" : "text-muted-foreground",
      )}
      title={stale ? "Sem foto nova há mais de 5 minutos" : undefined}
    >
      {row.status === "live" && !stale && (
        <span className="relative flex size-2" aria-hidden="true">
          <span className="bg-primary absolute inline-flex size-full rounded-full opacity-60 motion-safe:animate-ping" />
          <span className="bg-primary relative inline-flex size-2 rounded-full" />
        </span>
      )}
      {label}
    </span>
  );
}

function Row({
  row,
  now,
  selected,
  onSelect,
}: {
  row: BoardRow;
  now: number;
  selected: boolean;
  onSelect: () => void;
}) {
  const reds = row.stats.red;
  const yellows = row.stats.yellow;
  const shots = row.stats.shots;
  const onTarget = row.stats.shots_on;
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "hover:bg-muted/60 grid w-full grid-cols-[3.25rem_1fr_auto_auto] items-center gap-x-3 border-l-2 border-transparent px-2 py-2 text-left @xl:grid-cols-[3.25rem_1fr_auto_auto_auto] @3xl:grid-cols-[3.25rem_1fr_auto_auto_auto_auto_auto_auto] @4xl:grid-cols-[3.25rem_1fr_auto_auto_auto_auto_auto_auto_auto]",
        selected && "bg-muted",
        row.hot === "home" && "border-l-home",
        row.hot === "away" && "border-l-away",
      )}
    >
      <Clock row={row} now={now} />
      <div className="min-w-0 text-sm leading-5">
        {[
          {
            name: row.home,
            goals: row.home_goals,
            red: reds?.[0] ?? 0,
            yellow: yellows?.[0] ?? 0,
            hot: row.hot === "home",
            superior: row.superiority === "home",
          },
          {
            name: row.away,
            goals: row.away_goals,
            red: reds?.[1] ?? 0,
            yellow: yellows?.[1] ?? 0,
            hot: row.hot === "away",
            superior: row.superiority === "away",
          },
        ].map((t, i) => (
          <div key={i} className="flex items-center justify-between gap-2">
            <span className="flex min-w-0 items-center gap-1">
              <span className="truncate">{t.name}</span>
              {t.yellow > 0 && (
                <span
                  className="bg-warning inline-flex h-3 min-w-2 shrink-0 items-center justify-center rounded-[2px] px-0.5 text-[8px] font-bold text-black"
                  aria-label={`${t.yellow} cartão(ões) amarelo(s)`}
                >
                  {t.yellow > 1 ? t.yellow : ""}
                </span>
              )}
              {Array.from({ length: Math.min(3, t.red) }).map((_, k) => (
                <span
                  key={k}
                  className="bg-down inline-block h-3 w-2 shrink-0 rounded-[2px]"
                  aria-label="cartão vermelho"
                />
              ))}
              {t.hot && (
                <Flame
                  className={cn("size-3.5 shrink-0", i === 0 ? "text-home" : "text-away")}
                  aria-label="forte pressão agora"
                />
              )}
              {t.superior && (
                <Crown
                  className={cn("size-3.5 shrink-0", i === 0 ? "text-home" : "text-away")}
                  aria-label="superioridade no jogo"
                />
              )}
            </span>
            <span key={`${t.goals}`} className="flash px-0.5 font-semibold tabular-nums">
              {row.status === "scheduled" ? "" : (t.goals ?? "–")}
            </span>
          </div>
        ))}
        {row.momentum.length > 0 && (
          <div className="mt-1 @xl:hidden">
            <Momentum points={row.momentum} fluid />
          </div>
        )}
      </div>
      <Pair value={row.stats.xg} digits={2} label="xG" />
      <div className="hidden @3xl:block">
        <Pair value={shots} label="Chutes" />
      </div>
      <div className="hidden @3xl:block">
        <Pair value={onTarget} label="Chutes no gol" />
      </div>
      <div className="hidden @3xl:block">
        <Pair value={row.stats.corners} label="Escanteios" />
      </div>
      <div className="hidden @4xl:block">
        <Pair value={row.stats.possession} label="Posse" />
      </div>
      <div className="hidden @xl:block">
        <Momentum points={row.momentum} />
      </div>
      <div className="flex items-center gap-2">
        <PressureNow value={row.pressure_now} />
        {row.alerts_recent > 0 ? (
          <span
            className="text-primary flex items-center text-xs"
            title="Alertas das suas regras nos últimos 15 minutos"
          >
            <Bell className="size-3.5" aria-hidden="true" />
            {row.alerts_recent}
          </span>
        ) : (
          <ChevronRight className="text-muted-foreground size-4" aria-hidden="true" />
        )}
      </div>
    </button>
  );
}

function Header() {
  return (
    <div className="text-muted-foreground grid grid-cols-[3.25rem_1fr_auto_auto] items-end gap-x-3 px-2 pb-1 text-[11px] uppercase @xl:grid-cols-[3.25rem_1fr_auto_auto_auto] @3xl:grid-cols-[3.25rem_1fr_auto_auto_auto_auto_auto_auto] @4xl:grid-cols-[3.25rem_1fr_auto_auto_auto_auto_auto_auto_auto]">
      <span>Min</span>
      <span>Jogo</span>
      <span className="w-12 text-right">
        <Term id="xg">xG</Term>
      </span>
      <span className="hidden w-12 text-right @3xl:block">Chutes</span>
      <span className="hidden w-12 text-right @3xl:block">No gol</span>
      <span className="hidden w-12 text-right @3xl:block">Esc.</span>
      <span className="hidden w-12 text-right @4xl:block">Posse %</span>
      <span className="hidden w-[140px] text-center @xl:block">Momento (20 min)</span>
      <span className="w-[5.5rem]">
        <Term id="pressao">Pressão</Term>
      </span>
    </div>
  );
}

export function LiveBoard({
  data,
  selected,
  onSelect,
}: {
  data: LiveBoardData;
  selected: number | null;
  onSelect: (matchId: number) => void;
}) {
  const [league, setLeague] = useState<string>("all");
  const [sort, setSort] = useState<Sort>("time");
  const now = new Date(data.generated_at).getTime();

  const leagues = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of data.rows) counts.set(r.league, (counts.get(r.league) ?? 0) + 1);
    return [...counts.entries()].sort((a, b) => leagueRank(a[0]) - leagueRank(b[0]));
  }, [data.rows]);

  const rows = data.rows.filter((r) => league === "all" || r.league === league);
  const live = rows.filter((r) => r.status === "live");
  const upcoming = rows.filter((r) => r.status === "scheduled");
  const finished = rows.filter((r) => r.status === "finished");

  const groups: [string, BoardRow[]][] =
    sort === "pressure"
      ? [["Por pressão agora", [...live].sort((a, b) => maxPressure(b) - maxPressure(a))]]
      : LIVE_LEAGUE_ORDER.concat(leagues.map(([l]) => l).filter((l) => !LIVE_LEAGUE_ORDER.includes(l)))
          .map((l): [string, BoardRow[]] => [LEAGUE_NAMES[l] ?? l, live.filter((r) => r.league === l)])
          .filter(([, list]) => list.length > 0);

  const chip = (active: boolean) =>
    cn(
      "h-9 rounded-full border px-3 text-xs whitespace-nowrap transition-colors",
      active ? "bg-primary text-primary-foreground border-primary" : "hover:bg-muted",
    );

  return (
    <div className="@container flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-2 overflow-x-auto pb-1" role="group" aria-label="Competição">
          <button type="button" className={chip(league === "all")} onClick={() => setLeague("all")}>
            Todas · {data.rows.length}
          </button>
          {leagues.map(([l, n]) => (
            <button key={l} type="button" className={chip(league === l)} onClick={() => setLeague(l)}>
              {LEAGUE_NAMES[l] ?? l} · {n}
            </button>
          ))}
        </div>
        <div className="flex gap-1" role="group" aria-label="Ordem">
          <button type="button" className={chip(sort === "time")} onClick={() => setSort("time")}>
            Por competição
          </button>
          <button type="button" className={chip(sort === "pressure")} onClick={() => setSort("pressure")}>
            Mais pressão agora
          </button>
        </div>
      </div>

      {live.length === 0 ? (
        <EmptyState title="Nenhum jogo em andamento agora">
          {upcoming.length
            ? `O próximo começa às ${brasiliaTime(upcoming[0].kickoff_utc)} (Brasília).`
            : "Nenhum jogo das competições coletadas nas próximas 3 horas."}
        </EmptyState>
      ) : (
        <div className="overflow-hidden rounded-xl border">
          <Header />
          {groups.map(([title, list]) => (
            <div key={title}>
              <p className="bg-muted/50 border-y px-2 py-1 text-xs font-semibold">{title}</p>
              <div className="divide-y">
                {list.map((r) => (
                  <Row
                    key={r.match_id}
                    row={r}
                    now={now}
                    selected={selected === r.match_id}
                    onSelect={() => onSelect(r.match_id)}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {upcoming.length > 0 && (
        <details className="rounded-xl border">
          <summary className="cursor-pointer px-3 py-2 text-sm font-medium">
            Começam nas próximas 3 horas · {upcoming.length}
          </summary>
          <div className="divide-y border-t">
            {upcoming.map((r) => (
              <Row
                key={r.match_id}
                row={r}
                now={now}
                selected={selected === r.match_id}
                onSelect={() => onSelect(r.match_id)}
              />
            ))}
          </div>
        </details>
      )}
      {finished.length > 0 && (
        <details className="rounded-xl border">
          <summary className="cursor-pointer px-3 py-2 text-sm font-medium">
            Encerrados há pouco · {finished.length}
          </summary>
          <div className="divide-y border-t">
            {finished.map((r) => (
              <Row
                key={r.match_id}
                row={r}
                now={now}
                selected={selected === r.match_id}
                onSelect={() => onSelect(r.match_id)}
              />
            ))}
          </div>
        </details>
      )}

      <ChartGuide title="Como ler este quadro">
        <p>
          Cada jogo ocupa duas linhas: mandante em cima e visitante embaixo, com as mesmas cores do gráfico de pressão.
          As colunas trazem o acumulado do jogo: <Term id="xg">xG</Term>, chutes, chutes no gol e escanteios.
        </p>
        <p>
          <strong>Momento:</strong> uma barra por minuto, nos últimos 20. Barra para cima é pressão do mandante; para
          baixo, do visitante. <strong>Pressão agora</strong> vai de 0 a 100.
        </p>
        <p>
          A chama é <strong>forte pressão</strong>: nos últimos {data.strong_window} minutos, {data.strong_minutes} com
          pressão de {data.strong_level} ou mais. A coroa é <strong>superioridade</strong>: pressão média no jogo{" "}
          {data.superiority_gap} pontos acima da do adversário. O quadradinho amarelo é cartão amarelo (com o número, se
          mais de um) e o vermelho, expulsão. É só descrição: a pressão ainda está em teste (protocolos v1 e v2) e não é
          sinal de aposta. O sino conta alertas das suas regras nos últimos 15 minutos.
        </p>
        <p>
          Os dados chegam com o atraso da fonte. Minuto cinza num jogo em andamento quer dizer que não chega foto nova
          há mais de {STALE_MINUTES} minutos.
          {data.quota_remaining !== null &&
            ` Requisições restantes hoje: ${data.quota_remaining.toLocaleString("pt-BR")}.`}
        </p>
        {live.length > 0 && live[0].next_goal && (
          <p>
            Ao abrir um jogo, o painel mostra também a chance do próximo gol pelo modelo ao vivo (por exemplo,{" "}
            {formatPct(live[0].next_goal[0], 0)} para {live[0].home} agora), que usa só placar, tempo e força dos times,
            sem a pressão.
          </p>
        )}
      </ChartGuide>
    </div>
  );
}
