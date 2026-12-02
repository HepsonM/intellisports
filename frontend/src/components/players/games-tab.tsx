"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarDays } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

import {
  BOARD_STATS,
  FormBars,
  hitText,
  lineShort,
  NOT_A_TIP,
  num,
  pct,
  POS_SHORT,
  POSITIONS,
  RARE_NOTE,
  type StatKey,
} from "./board-parts";

type BoardPlayer = {
  player_id: number;
  name: string;
  position: string;
  position_name: string;
  side: "home" | "away";
  p_start: number;
  expected_minutes: number;
  expected: number;
  lines: Record<string, number>;
  form: (number | null)[];
  form_starter: boolean[];
  confirmed: boolean | null;
  played: boolean | null;
  actual: number | null;
};
type BoardMatch = {
  match_id: number;
  kickoff: string;
  status: string;
  league: { code: string; name: string; country: string; order: number };
  home: string;
  away: string;
  home_goals: number | null;
  away_goals: number | null;
  lineup: boolean;
  players_ready: boolean;
  players: BoardPlayer[];
};
type Board = {
  stat: string;
  label: string;
  lines: number[];
  rare: boolean;
  day: number;
  days: { offset: number; date: string; games: number }[];
  matches: BoardMatch[];
};

const brTime = (iso: string) =>
  new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });

function dayLabel(offset: number, date: string) {
  if (offset === 0) return "Hoje";
  if (offset === 1) return "Amanhã";
  const d = new Date(`${date}T12:00:00-03:00`);
  return d.toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" }).replace(".", "");
}

function startCell(p: BoardPlayer) {
  if (p.confirmed === true) return <span className="text-foreground font-semibold">confirmado</span>;
  if (p.confirmed === false) return <span>banco ou fora</span>;
  return <span>{pct(p.p_start)}</span>;
}

/** Titulares confirmados primeiro; depois quem mais começa jogando. Nunca pela chance da linha. */
function byLineup(a: BoardPlayer, b: BoardPlayer) {
  return (
    Number(b.confirmed === true) - Number(a.confirmed === true) || b.p_start - a.p_start || a.name.localeCompare(b.name)
  );
}

function TeamTable({
  team,
  players,
  line,
  finished,
}: {
  team: string;
  players: BoardPlayer[];
  line: number;
  finished: boolean;
}) {
  const key = String(line);
  return (
    <div className="min-w-0">
      <h4 className="mb-1 text-sm font-semibold">{team}</h4>
      {players.length === 0 ? (
        <p className="text-muted-foreground text-xs">Ninguém nesta posição.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[440px] text-sm">
            <thead className="text-muted-foreground text-[11px]">
              <tr className="border-b text-left">
                <th className="py-1 pr-2 font-normal">Jogador</th>
                <th className="pr-2 font-normal">Titular?</th>
                <th className="pr-2 text-right font-normal">Esperado</th>
                <th className="pr-2 text-right font-normal">{lineShort(line)}</th>
                <th className="pr-2 font-normal">Últimos 10</th>
                {finished && <th className="text-right font-normal">Fez</th>}
              </tr>
            </thead>
            <tbody>
              {players.map((p) => (
                <tr
                  key={p.player_id}
                  className={cn("border-b last:border-0", p.confirmed === false && "text-muted-foreground")}
                >
                  <td className="max-w-40 py-1.5 pr-2">
                    <Link href={`/jogadores?id=${p.player_id}`} className="block truncate font-medium hover:underline">
                      {p.name}
                    </Link>
                    <span className="text-muted-foreground text-[11px]">{POS_SHORT[p.position] ?? p.position}</span>
                  </td>
                  <td className="text-muted-foreground pr-2 text-xs tabular-nums">{startCell(p)}</td>
                  <td className="pr-2 text-right font-semibold tabular-nums">{num(p.expected, 1)}</td>
                  <td className="pr-2 text-right tabular-nums">
                    {p.lines[key] !== undefined ? pct(p.lines[key]) : "–"}
                  </td>
                  <td className="pr-2">
                    <div className="flex items-center gap-1.5">
                      <FormBars values={p.form} starters={p.form_starter} line={line} />
                      <span className="text-muted-foreground text-[11px] whitespace-nowrap tabular-nums">
                        {hitText(p.form, line)}
                      </span>
                    </div>
                  </td>
                  {finished && (
                    <td className="text-right font-semibold tabular-nums">
                      {p.played === false ? (
                        <span className="text-muted-foreground text-xs font-normal">não jogou</span>
                      ) : (
                        num(p.actual, 0)
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function MatchCard({ m, line, position, open }: { m: BoardMatch; line: number; position: string; open: boolean }) {
  const shown = m.players.filter((p) => position === "all" || p.position === position);
  const side = (s: "home" | "away") => shown.filter((p) => p.side === s).sort(byLineup);
  const finished = m.status === "finished" && m.players_ready;
  const score =
    m.status === "finished" || m.status === "live" ? `${m.home_goals ?? 0} × ${m.away_goals ?? 0}` : brTime(m.kickoff);
  return (
    <details open={open} className="bg-card group rounded-xl border">
      <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 p-3 text-sm">
        <span className="w-14 shrink-0 font-semibold tabular-nums">{score}</span>
        <span className="min-w-0 flex-1 font-medium">
          {m.home} <span className="text-muted-foreground">×</span> {m.away}
        </span>
        {m.status === "live" && <span className="text-down text-xs font-semibold">ao vivo</span>}
        {m.status === "finished" && <span className="text-muted-foreground text-xs">encerrado</span>}
        {m.lineup && <span className="text-primary text-xs font-medium">escalação confirmada</span>}
      </summary>
      <div className="flex flex-col gap-3 border-t p-3">
        <div className="grid gap-4 lg:grid-cols-2">
          <TeamTable team={m.home} players={side("home")} line={line} finished={finished} />
          <TeamTable team={m.away} players={side("away")} line={line} finished={finished} />
        </div>
        {m.status === "finished" && !m.players_ready && (
          <p className="text-muted-foreground text-xs">
            Os números por jogador deste jogo chegam em até 6 horas depois do apito.
          </p>
        )}
        <Link href={`/jogo?id=${m.match_id}&aba=jogadores`} className="text-primary w-fit text-sm hover:underline">
          Página do jogo › Jogadores (todas as estatísticas)
        </Link>
      </div>
    </details>
  );
}

/** Aba Jogos: os jogadores de cada jogo do dia, por campeonato, jogo e time. */
export function GamesTab() {
  const [day, setDay] = useState<number | null>(null);
  const [stat, setStat] = useState<StatKey>("shots");
  const [lineChoice, setLineChoice] = useState<number | null>(null);
  const [position, setPosition] = useState("all");
  const [league, setLeague] = useState("all");
  const query = useQuery({
    queryKey: ["props", "board", stat, day],
    queryFn: () => api<Board>(`/api/explore/props/board?stat=${stat}${day === null ? "" : `&day=${day}`}`),
    staleTime: 300_000,
  });
  const d = query.data;
  const line = d && lineChoice !== null && d.lines.includes(lineChoice) ? lineChoice : (d?.lines[0] ?? 0.5);
  const leagues = d
    ? [...new Map(d.matches.map((m) => [m.league.code, m.league])).values()].sort(
        (a, b) => a.order - b.order || a.name.localeCompare(b.name),
      )
    : [];
  const activeLeague = leagues.some((l) => l.code === league) ? league : "all";
  const matches = d ? d.matches.filter((m) => activeLeague === "all" || m.league.code === activeLeague) : [];
  const groups = leagues
    .filter((l) => activeLeague === "all" || l.code === activeLeague)
    .map((l) => ({ league: l, matches: matches.filter((m) => m.league.code === l.code) }));
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-2">
        {d && (
          <Chips
            label="Dia"
            value={d.day}
            onChange={(v) => setDay(v)}
            options={d.days.map((x) => ({ value: x.offset, label: dayLabel(x.offset, x.date), count: x.games }))}
          />
        )}
        <Chips
          label="Estatística"
          size="sm"
          value={stat}
          onChange={(v) => {
            setStat(v);
            setLineChoice(null);
          }}
          options={BOARD_STATS.map((s) => ({ value: s.key, label: s.label }))}
        />
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          {d && d.lines.length > 1 && (
            <Chips
              label="Linha"
              size="sm"
              value={line}
              onChange={setLineChoice}
              options={d.lines.map((l) => ({ value: l, label: lineShort(l) }))}
            />
          )}
          <Chips
            label="Posição"
            size="sm"
            value={position}
            onChange={setPosition}
            options={POSITIONS.map((p) => ({ value: p.value, label: p.label }))}
          />
        </div>
        {leagues.length > 1 && (
          <Chips
            label="Competição"
            size="sm"
            value={activeLeague}
            onChange={setLeague}
            options={[
              { value: "all", label: "Todas", count: d?.matches.length },
              ...leagues.map((l) => ({
                value: l.code,
                label: l.name,
                count: d?.matches.filter((m) => m.league.code === l.code).length,
              })),
            ]}
          />
        )}
      </div>
      {d?.rare && (
        <Callout tone="warning" title="Evento raro">
          {RARE_NOTE}
        </Callout>
      )}
      {query.isPending && <LoadingState rows={6} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && d.matches.length === 0 && (
        <EmptyState icon={CalendarDays} title="Nenhum jogo projetado neste dia">
          As projeções dos jogos das próximas 72 horas são calculadas a cada 3 horas. Na aba Explorar, o histórico
          inteiro está sempre disponível.
        </EmptyState>
      )}
      {groups.map((g) => (
        <section key={g.league.code} className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">
            {g.league.name}
            <span className="text-muted-foreground font-normal">
              {g.league.country ? ` · ${g.league.country}` : ""} · {g.matches.length}{" "}
              {g.matches.length === 1 ? "jogo" : "jogos"}
            </span>
          </h3>
          {g.matches.map((m) => (
            <MatchCard key={m.match_id} m={m} line={line} position={position} open={matches.length <= 3} />
          ))}
        </section>
      ))}
      {d && d.matches.length > 0 && (
        <ChartGuide title="Como ler esta lista">
          <p>
            <b>Titular?</b> é a chance de começar jogando pelos últimos jogos do time; quando a escalação oficial sai
            (~40 min antes do apito), vira &quot;confirmado&quot; ou &quot;banco ou fora&quot;. <b>Esperado</b> é quanto
            o modelo espera dele na estatística, já contando a chance de não jogar. <b>{lineShort(line)}</b> é a chance
            de chegar a essa linha. <b>Últimos 10</b> mostra o que ele fez em cada um dos 10 jogos anteriores (barra
            cinza = entrou do banco; traço = a fonte não mediu), com a linha tracejada no valor escolhido e quantas
            vezes ele chegou lá. Depois do jogo, <b>Fez</b> mostra o número real.
          </p>
          <p className="mt-2">{NOT_A_TIP}</p>
        </ChartGuide>
      )}
    </div>
  );
}
