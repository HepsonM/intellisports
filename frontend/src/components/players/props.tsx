"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Mercado de jogadores (props): perfil com projeção, props de um jogo e comparação (30/11/2026). */

export type StatMeta = { key: string; label: string; lines: number[] };
export type Prop = {
  expected: number;
  p_start: number;
  p_sub: number;
  expected_minutes: number;
  lines: Record<string, number>;
  low: number;
  high: number;
  rate90: number;
  minutes_seen: number;
};
type Summary = {
  games: number;
  minutes: number;
  starts: number;
  [stat: string]: number | { per_game: number | null; per90: number | null };
};
type Game = {
  match_id: number;
  kickoff: string;
  league: string;
  home: boolean;
  opponent: string;
  starter: boolean;
  minutes: number | null;
  [stat: string]: number | string | boolean | null;
};
type Profile = {
  player_id: number;
  name: string;
  position: string | null;
  position_name: string;
  team: string;
  stats: StatMeta[];
  summary: { last10: Summary; all: Summary; home: Summary; away: Summary };
  games: Game[];
  next: {
    match_id: number;
    kickoff: string;
    home: boolean;
    opponent: string;
    props: Record<string, Prop> | null;
  } | null;
};

const num = (v: number | null | undefined, d = 1) =>
  v === null || v === undefined ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: d });
const pct = (v: number) => `${Math.round(v * 100)}%`;
const lineLabel = (line: number) => `${Math.floor(line) + 1} ou mais`;
const brDay = (iso: string) =>
  new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", timeZone: "America/Sao_Paulo" });
const per = (s: Summary, key: string) => (s[key] as { per_game: number | null; per90: number | null }) ?? null;

export const MODEL_NOTE =
  "Estimativa do modelo pelos jogos anteriores (ritmo do jogador, minutos, adversário e mando). Testado no histórico: " +
  "acerta a média e erra menos que a média da posição, mas ainda não foi comparado com a casa. Não é dica.";

function startText(p: Prop) {
  if (p.p_start >= 0.8) return `provável titular (${pct(p.p_start)})`;
  if (p.p_start >= 0.45) return `dúvida para começar (${pct(p.p_start)})`;
  return `mais provável no banco (titular ${pct(p.p_start)})`;
}

function StatChips({ stats, value, onChange }: { stats: StatMeta[]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5" role="group" aria-label="Estatística">
      {stats.map((s) => (
        <button
          key={s.key}
          type="button"
          aria-pressed={value === s.key}
          onClick={() => onChange(s.key)}
          className={cn(
            "h-8 rounded-full border px-3 text-xs",
            value === s.key ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
          )}
        >
          {s.label}
        </button>
      ))}
    </div>
  );
}

function FormChart({ games, stat }: { games: Game[]; stat: string }) {
  const last = [...games].slice(0, 10).reverse();
  const values = last.map((g) => (typeof g[stat] === "number" ? (g[stat] as number) : null));
  const measured = values.filter((v): v is number => v !== null);
  if (!measured.length)
    return <p className="text-muted-foreground text-xs">A fonte não mediu essa estatística nos últimos jogos.</p>;
  const max = Math.max(1, ...measured);
  const avg = measured.reduce((a, b) => a + b, 0) / measured.length;
  return (
    <div className="flex flex-col gap-1">
      <div className="relative flex h-32 items-end gap-1.5 border-b">
        <span
          className="border-muted-foreground/60 absolute inset-x-0 border-t border-dashed"
          style={{ bottom: `${(avg / max) * 100}%` }}
          aria-hidden="true"
        />
        {last.map((g, i) => (
          <div key={g.match_id} className="flex flex-1 flex-col items-center justify-end gap-0.5">
            <span className="text-[10px] tabular-nums">{values[i] ?? "–"}</span>
            <div
              className={cn("w-full rounded-t", g.starter ? "bg-primary/70" : "bg-muted-foreground/40")}
              style={{ height: `${((values[i] ?? 0) / max) * 100}%`, minHeight: values[i] ? 2 : 0 }}
              title={`${brDay(g.kickoff)} · ${g.home ? "x" : "@"} ${g.opponent} · ${g.minutes ?? 0} min`}
            />
          </div>
        ))}
      </div>
      <div className="text-muted-foreground flex gap-1.5 text-[10px]">
        {last.map((g) => (
          <span key={g.match_id} className="flex-1 truncate text-center" title={g.opponent}>
            {g.opponent.slice(0, 3)}
          </span>
        ))}
      </div>
      <ChartGuide title="Como ler este gráfico">
        <p>
          Cada barra é um jogo (o mais recente à direita). Barra cinza = entrou do banco, com menos minutos. A linha
          tracejada é a média desses jogos.
        </p>
      </ChartGuide>
    </div>
  );
}

// Calibração no histórico (2024–2026): nesses eventos raros, as chances mais altas saem menores (ex.: 32% de cartão
// previstos, 21% reais).
const RARE = new Set(["Cartão amarelo", "Gol", "Assistência"]);

function ProjectionCard({ p, label }: { p: Prop; label: string }) {
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      {RARE.has(label) && (
        <p className="text-muted-foreground text-xs">
          Evento raro: no histórico, o modelo exagera as chances mais altas (quando diz 30%, sai uns 20%).
        </p>
      )}
      <p>
        <b>
          {label} esperados: {num(p.expected, 1)}
        </b>{" "}
        <span className="text-muted-foreground">
          (na maioria dos casos, de {p.low} a {p.high})
        </span>
      </p>
      <p className="flex flex-wrap gap-x-3 gap-y-1">
        {Object.entries(p.lines).map(([line, chance]) => (
          <span key={line} className="tabular-nums">
            {lineLabel(Number(line))}: <b>{pct(chance)}</b>
          </span>
        ))}
      </p>
      <p className="text-muted-foreground text-xs">
        {startText(p)} · ~{num(p.expected_minutes, 0)} minutos esperados · ritmo {num(p.rate90, 2)} por 90 min
      </p>
    </div>
  );
}

/** Perfil do jogador pelos nossos dados jogo a jogo, com a projeção do próximo jogo. */
export function PlayerProps({ id }: { id: number | string }) {
  const [stat, setStat] = useState("shots");
  const query = useQuery({
    queryKey: ["props", "player", String(id)],
    queryFn: () => api<Profile>(`/api/explore/props/players/${id}`),
    retry: false,
  });
  if (query.isPending) return <LoadingState rows={4} />;
  if (query.isError) return null; // sem jogos no nosso histórico: a tela segue só com os números da temporada
  const d = query.data;
  const stats = d.stats.filter((s) => s.key !== "saves" || d.position === "G");
  const meta = stats.find((s) => s.key === stat) ?? stats[0];
  const next = d.next?.props?.[meta.key];
  return (
    <section className="bg-card flex flex-col gap-4 rounded-xl border p-4">
      <div className="flex flex-col gap-1">
        <h2 className="font-semibold">Nossos números jogo a jogo</h2>
        <p className="text-muted-foreground text-xs">
          Últimos {d.summary.last10.games} jogos: {d.summary.last10.starts} como titular,{" "}
          {num(d.summary.last10.minutes / Math.max(1, d.summary.last10.games), 0)} minutos por jogo.
        </p>
      </div>
      <div className="grid grid-cols-3 gap-2 text-center sm:grid-cols-5">
        {stats.slice(0, 10).map((s) => (
          <div key={s.key} className="rounded-lg border p-2">
            <p className="font-heading text-lg font-bold tabular-nums">
              {num(per(d.summary.last10, s.key)?.per_game, 2)}
            </p>
            <p className="text-muted-foreground text-[11px]">{s.label} por jogo</p>
          </div>
        ))}
      </div>
      <StatChips stats={stats} value={meta.key} onChange={setStat} />
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-3">
          <h3 className="text-sm font-semibold">Forma recente: {meta.label}</h3>
          <FormChart games={d.games} stat={meta.key} />
          <table className="text-sm">
            <tbody>
              {(
                [
                  ["Em casa", d.summary.home],
                  ["Fora", d.summary.away],
                  ["Últimos 60 jogos", d.summary.all],
                ] as const
              ).map(([label, s]) => (
                <tr key={label} className="border-t">
                  <td className="text-muted-foreground py-1">{label}</td>
                  <td className="py-1 text-right tabular-nums">{num(per(s, meta.key)?.per_game, 2)} por jogo</td>
                  <td className="text-muted-foreground py-1 text-right tabular-nums">
                    {num(per(s, meta.key)?.per90, 2)} por 90 min
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex flex-col gap-2 rounded-lg border p-3">
          <h3 className="text-sm font-semibold">Próximo jogo</h3>
          {d.next ? (
            <>
              <Link href={`/jogo?id=${d.next.match_id}&aba=jogadores`} className="text-sm hover:underline">
                {d.next.home ? `${d.team} × ${d.next.opponent}` : `${d.next.opponent} × ${d.team}`} ·{" "}
                {brDay(d.next.kickoff)}
              </Link>
              {next ? (
                <ProjectionCard p={next} label={meta.label} />
              ) : (
                <p className="text-muted-foreground text-sm">Sem projeção para esta estatística.</p>
              )}
              <p className="text-muted-foreground text-[11px] leading-relaxed">{MODEL_NOTE}</p>
            </>
          ) : (
            <p className="text-muted-foreground text-sm">Nenhum jogo marcado nas competições acompanhadas.</p>
          )}
        </div>
      </div>
      <details>
        <summary className="cursor-pointer text-sm font-semibold">Jogo a jogo ({d.games.length})</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[640px] text-xs">
            <thead className="text-muted-foreground">
              <tr className="border-b text-left">
                <th className="py-1.5 pr-2 font-normal">Data</th>
                <th className="pr-2 font-normal">Adversário</th>
                <th className="pr-2 text-right font-normal">Min</th>
                {stats.map((s) => (
                  <th key={s.key} className="px-1 text-right font-normal">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {d.games.map((g) => (
                <tr key={g.match_id} className="border-b last:border-0">
                  <td className="py-1.5 pr-2 tabular-nums">{brDay(g.kickoff)}</td>
                  <td className="pr-2">
                    {g.home ? "x" : "@"} {g.opponent}
                    {!g.starter && <span className="text-muted-foreground"> (banco)</span>}
                  </td>
                  <td className="pr-2 text-right tabular-nums">{g.minutes ?? "–"}</td>
                  {stats.map((s) => (
                    <td key={s.key} className="px-1 text-right tabular-nums">
                      {typeof g[s.key] === "number" ? (g[s.key] as number) : "–"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-muted-foreground mt-1 text-[11px]">
            &quot;@&quot; = fora de casa · &quot;–&quot; = a fonte não mediu
          </p>
        </div>
      </details>
    </section>
  );
}

type MatchPlayer = {
  player_id: number;
  name: string;
  position: string;
  position_name: string;
  side: "home" | "away";
  team: string;
  games_seen: number;
  props: Record<string, Prop>;
  slot?: Record<string, Prop>;
};
type HouseLine = { odds: Record<string, number>; actual?: number | null };
type House = {
  starters: number[] | null;
  after_kickoff: boolean;
  source: string | null;
  captured_at: string | null;
  finished: boolean;
  players: Record<string, Record<string, HouseLine>>;
};
type MatchProps = { match_id: number; kickoff: string; players: MatchPlayer[]; stats: StatMeta[]; house?: House };

const HOUSE_STATS = new Set(["shots", "fouls_committed"]);
const SOURCE_LABEL: Record<string, string> = {
  api_football_close: "~5 min antes do apito",
  api_football_lineup: "logo depois da escalação",
  api_football: "1 hora antes do apito",
};
const brTime = (iso: string) =>
  new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });

/** Depois do apito: a chance pela vaga (titular + quem entra no lugar) ao lado da odd da Bet365, só para consulta. */
function HouseCompare({ d, stat, label }: { d: MatchProps; stat: string; label: string }) {
  const house = d.house;
  if (!house || !HOUSE_STATS.has(stat)) return null;
  if (!house.after_kickoff)
    return (
      <p className="text-muted-foreground rounded-lg border border-dashed p-3 text-xs">
        Pela vaga × Bet365: aparece aqui depois do apito, só para consulta (antes dele, viraria sugestão de aposta).
      </p>
    );
  const starters = new Set(house.starters ?? []);
  const rows = d.players.filter((p) => house.players[String(p.player_id)]?.[stat] && p.slot?.[stat]);
  if (!house.source || !rows.length)
    return (
      <p className="text-muted-foreground rounded-lg border border-dashed p-3 text-xs">
        Sem odds de {label.toLowerCase()} da Bet365 gravadas para este jogo.
      </p>
    );
  const thresholds = [1, 2, 3, 4].filter((n) =>
    rows.some((p) => house.players[String(p.player_id)][stat].odds[String(n)] !== undefined),
  );
  const ordered = [...rows].sort(
    (a, b) =>
      Number(starters.has(b.player_id)) - Number(starters.has(a.player_id)) ||
      (b.slot?.[stat].expected ?? 0) - (a.slot?.[stat].expected ?? 0),
  );
  return (
    <section className="flex flex-col gap-2 rounded-lg border p-3">
      <h3 className="text-sm font-semibold">Pela vaga × Bet365 · {label}</h3>
      <p className="text-muted-foreground text-xs">
        Em cada linha: a chance do nosso modelo <b>pela vaga</b> (como a casa liquida: se o titular sai, conta quem
        entra no lugar) e, embaixo, a odd da Bet365 com a chance que ela embute (crua, com a margem dentro). Odds da
        foto de {SOURCE_LABEL[house.source] ?? house.source}
        {house.captured_at ? ` (${brTime(house.captured_at)})` : ""}. Só consulta, depois do apito.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b text-left">
              <th className="py-1.5 pr-2 font-normal">Jogador</th>
              {thresholds.map((n) => (
                <th key={n} className="pr-2 text-right font-normal">
                  {n} ou mais
                </th>
              ))}
              {house.finished && <th className="pr-2 text-right font-normal">Saiu (vaga)</th>}
            </tr>
          </thead>
          <tbody>
            {ordered.map((p) => {
              const line = house.players[String(p.player_id)][stat];
              const slot = p.slot?.[stat];
              const starter = starters.has(p.player_id);
              return (
                <tr
                  key={p.player_id}
                  className={cn("border-b last:border-0", !starter && house.starters && "opacity-60")}
                >
                  <td className="py-1.5 pr-2">
                    <span className="font-medium">{p.name}</span>
                    <span className={cn("ml-1.5 text-xs", p.side === "home" ? "text-home" : "text-away")}>
                      {p.team}
                    </span>
                    {house.starters && !starter && (
                      <span className="text-muted-foreground ml-1 text-xs">· não começou (a casa devolve)</span>
                    )}
                  </td>
                  {thresholds.map((n) => {
                    const odd = line.odds[String(n)];
                    const chance = slot?.lines[`${n - 0.5}`];
                    return (
                      <td key={n} className="pr-2 text-right align-top tabular-nums">
                        {chance !== undefined ? <b>{pct(chance)}</b> : "–"}
                        <div className="text-muted-foreground text-[11px]">
                          {odd !== undefined ? `${num(odd, 2)} (${pct(1 / odd)})` : "sem odd"}
                        </div>
                      </td>
                    );
                  })}
                  {house.finished && (
                    <td className="pr-2 text-right font-semibold tabular-nums">
                      {line.actual === undefined ? "–" : line.actual === null ? "devolvida" : line.actual}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <ChartGuide title="Como ler este quadro">
        <p>
          Número em negrito: a chance do modelo de a vaga chegar a N ou mais. Embaixo: a odd da casa e a chance que ela
          embute (1 ÷ odd). Como a casa só mostra o lado &quot;sim&quot;, essa chance inclui a margem dela, por isso
          costuma ficar acima da do modelo mesmo quando os dois concordam. &quot;Saiu (vaga)&quot; soma o jogador e quem
          entrou no lugar dele. Isto não é dica: o teste de valor contra a Bet365 é o estudo pré-registrado em Estudos.
        </p>
      </ChartGuide>
    </section>
  );
}

/** Props de todos os jogadores de um jogo, por estatística, ordenáveis. */
export function MatchPlayersProps({ matchId }: { matchId: number }) {
  const [stat, setStat] = useState("shots");
  const [sort, setSort] = useState<"expected" | "start">("expected");
  const query = useQuery({
    queryKey: ["props", "match", matchId],
    queryFn: () => api<MatchProps>(`/api/explore/props/matches/${matchId}`),
    staleTime: 600_000,
  });
  if (query.isPending) return <LoadingState rows={6} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  if (!d.players.length) return <EmptyState title="Sem jogadores no nosso histórico para este jogo" />;
  const meta = d.stats.find((s) => s.key === stat) ?? d.stats[0];
  const confirmed = d.house?.starters ? new Set(d.house.starters) : null;
  const rows = d.players
    .filter((p) => p.props[meta.key])
    .sort((a, b) =>
      sort === "start"
        ? b.props[meta.key].p_start - a.props[meta.key].p_start
        : b.props[meta.key].expected - a.props[meta.key].expected,
    );
  return (
    <div className="flex flex-col gap-3">
      <StatChips stats={d.stats} value={meta.key} onChange={setStat} />
      <p className="text-muted-foreground text-xs">
        {confirmed
          ? "Escalação confirmada na coluna Titular?. As chances desta tabela são de antes da escalação (com a chance de começar jogando). Ordenar só organiza a lista."
          : "Antes da escalação: quem o time vinha usando, com a chance de começar jogando. Ordenar só organiza a lista."}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[620px] text-sm">
          <thead className="text-muted-foreground text-xs">
            <tr className="border-b text-left">
              <th className="py-1.5 pr-2 font-normal">Jogador</th>
              <th className="pr-2 font-normal">
                <button type="button" onClick={() => setSort("start")} className="hover:text-foreground">
                  Titular?{sort === "start" ? " ↓" : ""}
                </button>
              </th>
              <th className="pr-2 text-right font-normal">
                <button type="button" onClick={() => setSort("expected")} className="hover:text-foreground">
                  Esperado{sort === "expected" ? " ↓" : ""}
                </button>
              </th>
              {meta.lines.map((l) => (
                <th key={l} className="pr-2 text-right font-normal">
                  {lineLabel(l)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => {
              const pr = p.props[meta.key];
              return (
                <tr key={p.player_id} className="border-b last:border-0">
                  <td className="py-1.5 pr-2">
                    <Link href={`/jogadores?id=${p.player_id}`} className="font-medium hover:underline">
                      {p.name}
                    </Link>
                    <span className={cn("ml-1.5 text-xs", p.side === "home" ? "text-home" : "text-away")}>
                      {p.team}
                    </span>
                    <span className="text-muted-foreground ml-1 text-xs">· {p.position_name}</span>
                  </td>
                  <td className="text-muted-foreground pr-2 text-xs tabular-nums">
                    {confirmed ? (
                      confirmed.has(p.player_id) ? (
                        <span className="text-foreground font-semibold">confirmado</span>
                      ) : (
                        "banco ou fora"
                      )
                    ) : (
                      pct(pr.p_start)
                    )}
                  </td>
                  <td className="pr-2 text-right font-semibold tabular-nums">{num(pr.expected, 1)}</td>
                  {meta.lines.map((l) => (
                    <td key={l} className="pr-2 text-right tabular-nums">
                      {pct(pr.lines[`${l}`] ?? 0)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-muted-foreground text-[11px] leading-relaxed">{MODEL_NOTE}</p>
      <HouseCompare d={d} stat={meta.key} label={meta.label} />
    </div>
  );
}
