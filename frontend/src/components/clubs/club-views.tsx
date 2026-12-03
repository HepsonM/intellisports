"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { Delta, num, SortHead, when } from "@/components/competitions/common";
import { FormStrip, fromPortuguese } from "@/components/explore/parts";
import { Callout } from "@/components/patterns/callout";
import { Chips } from "@/components/patterns/chips";
import { FormBars } from "@/components/players/board-parts";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { api } from "@/lib/api";
import { playerPhoto } from "@/lib/explore";
import { cn } from "@/lib/utils";

/** Abas da página do clube (redesenho de 02/12/2026): Visão geral, Números, Jogos e Elenco. Tudo do banco. */

type NumberRow = {
  stat: string;
  label: string;
  games: number;
  for: number | null;
  against: number | null;
  league_avg: number | null;
  form: number[];
};
type Numbers = { games: number; league_name: string | null; rows: NumberRow[] };

function NumbersTable({ data, compact = false }: { data: Numbers; compact?: boolean }) {
  return (
    <div className="bg-card overflow-x-auto rounded-xl border">
      <table className="w-full text-sm">
        <thead className="text-muted-foreground text-xs">
          <tr className="border-b text-left">
            <th className="py-2 pl-3 font-normal">Por jogo</th>
            <th className="px-2 py-2 text-right font-normal">A favor</th>
            <th className="px-2 py-2 text-right font-normal">Contra</th>
            <th className="px-2 py-2 text-right font-normal">Média da liga</th>
            {!compact && <th className="hidden px-3 py-2 font-normal sm:table-cell">A favor nos últimos 10</th>}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r) => (
            <tr key={r.stat} className="h-10 border-b last:border-0">
              <td className="pl-3">
                {r.label}
                {!compact && <span className="text-muted-foreground ml-1 text-[11px]">({r.games} jogos)</span>}
              </td>
              <td className="px-2 text-right tabular-nums">
                <span className="font-semibold">{num(r.for)}</span>
                <span className="ml-1 text-[11px]">
                  <Delta value={r.for} base={r.league_avg} />
                </span>
              </td>
              <td className="px-2 text-right tabular-nums">
                {num(r.against)}
                <span className="ml-1 text-[11px]">
                  <Delta value={r.against} base={r.league_avg} />
                </span>
              </td>
              <td className="text-muted-foreground px-2 text-right tabular-nums">{num(r.league_avg)}</td>
              {!compact && (
                <td className="hidden px-3 sm:table-cell">{r.form.length > 0 && <FormBars values={r.form} />}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// --- Visão geral --------------------------------------------------------------------------------------------------------

type Overview = {
  form: {
    kickoff: string;
    competition: string;
    home: boolean;
    opponent: string;
    score: string;
    result: string;
    match_id: number | null;
  }[];
  upcoming: {
    match_id: number;
    kickoff: string;
    status: string;
    competition: string;
    home: boolean;
    opponent: string;
    rest_days: number | null;
    mine: string | null;
    theirs: string | null;
  }[];
  key_numbers: Numbers | null;
};

export function OverviewView({ id, onNumbers }: { id: number; onNumbers: () => void }) {
  const query = useQuery({
    queryKey: ["clubs", "overview", id],
    queryFn: () => api<Overview>(`/api/explore/club-board/${id}/overview`),
    staleTime: 300_000,
  });
  if (query.isPending) return <LoadingState rows={6} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  return (
    <div className="flex flex-col gap-4">
      <section className="bg-card flex flex-col gap-2 rounded-xl border p-3">
        <h3 className="text-sm font-semibold">Forma: últimos {d.form.length} jogos, todas as competições</h3>
        {d.form.length ? (
          <>
            <FormStrip results={fromPortuguese(d.form.map((g) => g.result))} />
            <ul className="text-muted-foreground grid gap-x-4 gap-y-0.5 text-xs sm:grid-cols-2">
              {[...d.form].reverse().map((g, i) => (
                <li key={i} className="flex gap-2">
                  <span className="w-24 shrink-0 tabular-nums">{when(g.kickoff).slice(0, 9)}</span>
                  <span className="text-foreground w-8 shrink-0 font-semibold tabular-nums">{g.score}</span>
                  <span className="truncate">
                    {g.home ? "×" : "@"} {g.opponent} · {g.competition}
                  </span>
                </li>
              ))}
            </ul>
            <p className="text-muted-foreground text-[11px]">
              Na faixa, o mais antigo fica à esquerda; na lista, o mais recente em cima. &quot;@&quot; = fora de casa.
            </p>
          </>
        ) : (
          <p className="text-muted-foreground text-sm">Sem jogos registrados nesta temporada.</p>
        )}
      </section>
      <section className="bg-card flex flex-col gap-2 rounded-xl border p-3">
        <h3 className="text-sm font-semibold">Próximos jogos</h3>
        {d.upcoming.length ? (
          <ul className="divide-y text-sm">
            {d.upcoming.map((g) => (
              <li key={g.match_id} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-1.5">
                <span className="text-muted-foreground w-28 text-xs tabular-nums">
                  {g.status === "live" ? "ao vivo" : when(g.kickoff)}
                </span>
                <Link href={`/jogo?id=${g.match_id}`} className="min-w-0 flex-1 font-medium hover:underline">
                  {g.home ? "×" : "@"} {g.opponent}
                  <span className="text-muted-foreground ml-1 text-xs font-normal">· {g.competition}</span>
                </Link>
                <span className="text-muted-foreground text-xs">
                  {g.rest_days !== null && `${g.rest_days} ${g.rest_days === 1 ? "dia" : "dias"} de descanso`}
                </span>
                {(g.mine || g.theirs) && (
                  <span className="text-muted-foreground w-full pl-0 text-[11px] sm:pl-31">
                    ainda disputa: {g.mine ?? "–"} · adversário: {g.theirs ?? "–"}
                  </span>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground text-sm">Nenhum jogo marcado no nosso calendário.</p>
        )}
      </section>
      {d.key_numbers && d.key_numbers.games > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">
            Números na liga ({d.key_numbers.league_name}, {d.key_numbers.games} jogos)
          </h3>
          <NumbersTable data={d.key_numbers} compact />
          <button type="button" onClick={onNumbers} className="text-primary w-fit text-xs hover:underline">
            Ver todos os números ›
          </button>
        </section>
      )}
    </div>
  );
}

// --- Números ------------------------------------------------------------------------------------------------------------

export function NumbersView({ id }: { id: number }) {
  const [comp, setComp] = useState("league");
  const [venue, setVenue] = useState("all");
  const [period, setPeriod] = useState("season");
  const query = useQuery({
    queryKey: ["clubs", "numbers", id, comp, venue, period],
    queryFn: () => api<Numbers>(`/api/explore/club-board/${id}/numbers?comp=${comp}&venue=${venue}&period=${period}`),
    placeholderData: (prev) => prev,
    staleTime: 300_000,
  });
  const d = query.data;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Chips
          label="Competições"
          size="sm"
          value={comp}
          onChange={setComp}
          options={[
            { value: "league", label: "Só a liga" },
            { value: "all", label: "Todas" },
          ]}
        />
        <Chips
          label="Mando"
          size="sm"
          value={venue}
          onChange={setVenue}
          options={[
            { value: "all", label: "Casa e fora" },
            { value: "home", label: "Em casa" },
            { value: "away", label: "Fora" },
          ]}
        />
        <Chips
          label="Período"
          size="sm"
          value={period}
          onChange={setPeriod}
          options={[
            { value: "season", label: "Temporada" },
            { value: "last10", label: "Últimos 10" },
            { value: "last5", label: "Últimos 5" },
          ]}
        />
      </div>
      {query.isPending && <LoadingState rows={6} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && d.games === 0 && (
        <EmptyState title="Sem jogos com números neste recorte">
          Times de copa sem liga acompanhada só têm o placar dos jogos no nosso banco.
        </EmptyState>
      )}
      {d && d.games > 0 && <NumbersTable data={d} />}
      <ChartGuide title="Como ler">
        <p>
          <b>A favor</b> é a média do time por jogo; <b>contra</b>, a dos adversários contra ele. A seta compara com a
          <b> média da liga</b> por time na mesma temporada ({d?.league_name ?? "liga nacional"}); cartões contam
          amarelo 1 e vermelho 2. O número de jogos de cada linha mostra a amostra: com 5 jogos, a média engana. É
          descrição, não sinal.
        </p>
      </ChartGuide>
    </div>
  );
}

// --- Jogos --------------------------------------------------------------------------------------------------------------

type GameRow = {
  match_id: number | null;
  kickoff: string;
  competition: string;
  home: boolean;
  opponent: string;
  goals: (number | null)[];
  ht: (number | null)[] | null;
  xg: (number | null)[];
  shots: (number | null)[];
  corners: (number | null)[];
  cards: (number | null)[];
};
type Games = { games: GameRow[]; competitions: { code: string; name: string }[] };

const pairText = (p: (number | null)[], d = 0) =>
  p[0] === null || p[1] === null ? "–" : `${num(p[0], d)}–${num(p[1], d)}`;

export function GamesView({ id }: { id: number }) {
  const [comp, setComp] = useState("all");
  const [venue, setVenue] = useState("all");
  const query = useQuery({
    queryKey: ["clubs", "games", id, comp, venue],
    queryFn: () => api<Games>(`/api/explore/club-board/${id}/games?comp=${comp}&venue=${venue}`),
    placeholderData: (prev) => prev,
    staleTime: 300_000,
  });
  const d = query.data;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {d && d.competitions.length > 1 && (
          <Chips
            label="Competição"
            size="sm"
            value={comp}
            onChange={setComp}
            options={[
              { value: "all", label: "Todas" },
              ...d.competitions.map((c) => ({ value: c.code, label: c.name })),
            ]}
          />
        )}
        <Chips
          label="Mando"
          size="sm"
          value={venue}
          onChange={setVenue}
          options={[
            { value: "all", label: "Casa e fora" },
            { value: "home", label: "Em casa" },
            { value: "away", label: "Fora" },
          ]}
        />
      </div>
      {query.isPending && <LoadingState rows={8} />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {d && d.games.length === 0 && <EmptyState title="Nenhum jogo neste recorte" />}
      {d && d.games.length > 0 && (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b text-left">
                <th className="py-2 pl-3 font-normal">Data</th>
                <th className="px-2 py-2 font-normal">Adversário</th>
                <th className="px-2 py-2 text-center font-normal">Placar (intervalo)</th>
                <th className="px-2 py-2 text-center font-normal">xG</th>
                <th className="px-2 py-2 text-center font-normal">Chutes</th>
                <th className="px-2 py-2 text-center font-normal">Escanteios</th>
                <th className="px-2 py-2 text-center font-normal">Cartões</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {d.games.map((g, i) => {
                const [gf, ga] = g.goals;
                const tone = gf === null || ga === null ? "" : gf > ga ? "text-up" : gf < ga ? "text-down" : "";
                return (
                  <tr key={g.match_id ?? `x${i}`} className="h-10 border-b last:border-0">
                    <td className="text-muted-foreground py-1.5 pl-3 text-xs tabular-nums">
                      {when(g.kickoff).slice(0, 9)}
                      <span className="block truncate text-[11px]">{g.competition}</span>
                    </td>
                    <td className="max-w-48 truncate px-2">
                      <span className="text-muted-foreground text-xs">{g.home ? "× " : "@ "}</span>
                      {g.opponent}
                    </td>
                    <td className={cn("px-2 text-center font-semibold tabular-nums", tone)}>
                      {pairText(g.goals)}
                      {g.ht && (
                        <span className="text-muted-foreground ml-1 text-xs font-normal">({pairText(g.ht)})</span>
                      )}
                    </td>
                    <td className="px-2 text-center tabular-nums">{pairText(g.xg, 2)}</td>
                    <td className="px-2 text-center tabular-nums">{pairText(g.shots)}</td>
                    <td className="px-2 text-center tabular-nums">{pairText(g.corners)}</td>
                    <td className="px-2 text-center tabular-nums">{pairText(g.cards)}</td>
                    <td className="px-3 text-right">
                      {g.match_id && (
                        <Link href={`/jogo?id=${g.match_id}`} className="text-primary text-xs hover:underline">
                          abrir ›
                        </Link>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-muted-foreground text-[11px]">
        Cada par é &quot;do time – do adversário&quot;. &quot;@&quot; = fora de casa. Jogos de copa trazidos da
        API-Football aparecem só com o placar.
      </p>
    </div>
  );
}

// --- Elenco -------------------------------------------------------------------------------------------------------------

type Player = {
  player_id: number;
  name: string;
  position: string | null;
  position_name: string;
  games: number;
  starts: number;
  minutes: number;
  goals: number;
  assists: number;
  shots: number;
  yellow: number;
  red: number;
  rating: number | null;
  age: number | null;
};
type Squad = { players: Player[]; squad_error: string | null };
type SquadSort = "minutes" | "goals" | "assists" | "shots" | "cards" | "name";

const POS = [
  { value: "all", label: "Todos" },
  { value: "G", label: "Goleiros" },
  { value: "D", label: "Defensores" },
  { value: "M", label: "Meias" },
  { value: "F", label: "Atacantes" },
];

export function SquadView({ id }: { id: number }) {
  const [pos, setPos] = useState("all");
  const [sort, setSort] = useState<SquadSort>("minutes");
  const query = useQuery({
    queryKey: ["clubs", "squad", id],
    queryFn: () => api<Squad>(`/api/explore/club-board/${id}/squad`),
    staleTime: 600_000,
  });
  if (query.isPending) return <LoadingState rows={8} />;
  if (query.isError) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  const d = query.data;
  const value = (p: Player) => (sort === "cards" ? p.yellow + 2 * p.red : sort === "name" ? 0 : p[sort]);
  const rows = d.players
    .filter((p) => pos === "all" || p.position === pos)
    .sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name) : value(b) - value(a) || b.minutes - a.minutes));
  return (
    <div className="flex flex-col gap-3">
      {d.squad_error && (
        <Callout tone="warning">{d.squad_error} A lista abaixo usa só os jogos do nosso banco.</Callout>
      )}
      <Chips label="Posição" size="sm" value={pos} onChange={setPos} options={POS} />
      {rows.length === 0 ? (
        <EmptyState title="Ninguém nesta posição" />
      ) : (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="text-muted-foreground text-xs">
              <tr className="border-b text-left">
                <SortHead k="name" label="Jogador" sort={sort} onSort={setSort} className="pl-3" />
                <th className="px-2 py-2 text-right font-normal">Jogos (titular)</th>
                <SortHead k="minutes" label="Minutos" sort={sort} onSort={setSort} className="text-right" />
                <SortHead k="goals" label="Gols" sort={sort} onSort={setSort} className="text-right" />
                <SortHead k="assists" label="Assist." sort={sort} onSort={setSort} className="text-right" />
                <SortHead k="shots" label="Chutes" sort={sort} onSort={setSort} className="text-right" />
                <SortHead k="cards" label="Cartões" sort={sort} onSort={setSort} className="text-right" />
                <th className="px-3 py-2 text-right font-normal">Nota</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr
                  key={p.player_id}
                  className={cn("h-10 border-b last:border-0", p.games === 0 && "text-muted-foreground")}
                >
                  <td className="py-1 pl-3">
                    <Link href={`/jogadores?id=${p.player_id}`} className="flex items-center gap-2 hover:underline">
                      <span
                        className="bg-muted size-7 shrink-0 rounded-full bg-cover bg-top"
                        style={{ backgroundImage: `url(${playerPhoto(p.player_id)})` }}
                        aria-hidden="true"
                      />
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{p.name}</span>
                        <span className="text-muted-foreground block text-[11px]">
                          {p.position_name}
                          {p.age ? ` · ${p.age} anos` : ""}
                        </span>
                      </span>
                    </Link>
                  </td>
                  <td className="px-2 text-right tabular-nums">
                    {p.games} <span className="text-muted-foreground text-xs">({p.starts})</span>
                  </td>
                  <td className="px-2 text-right tabular-nums">{p.minutes}</td>
                  <td className="px-2 text-right font-semibold tabular-nums">{p.goals}</td>
                  <td className="px-2 text-right tabular-nums">{p.assists}</td>
                  <td className="px-2 text-right tabular-nums">{p.shots}</td>
                  <td className="px-2 text-right tabular-nums">
                    {p.yellow}
                    {p.red > 0 && <span className="text-down"> +{p.red}V</span>}
                  </td>
                  <td className="text-muted-foreground px-3 text-right tabular-nums">{num(p.rating)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-muted-foreground text-[11px]">
        Números da temporada nas competições que acompanhamos (nosso banco). Quem está no elenco e ainda não jogou
        aparece em cinza. Toque num jogador para abrir o perfil dele em Jogadores.
      </p>
    </div>
  );
}
