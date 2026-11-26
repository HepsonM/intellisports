"use client";

import { Popover } from "@base-ui/react/popover";
import { X } from "lucide-react";
import Link from "next/link";

import type { LivePlayer, MatchLive } from "@/lib/types";
import { cn } from "@/lib/utils";

// Fotos servidas pela própria API-Football (não gastam cota). Só para os ids dela.
export const PHOTO_URL = (id: number) => `https://media.api-sports.io/football/players/${id}.png`;

const fmt = (v: number, digits = 0) => v.toLocaleString("pt-BR", { maximumFractionDigits: digits });

/** Números do jogador; a fonte omite zeros, então "sem valor" é 0 nos contadores. */
const STATS: { key: string; label: string; extra?: string }[] = [
  { key: "shots_total", label: "Chutes", extra: "shots_on_target" },
  { key: "key_passes", label: "Passes para chute" },
  { key: "touches", label: "Toques" },
  { key: "dribbles_success", label: "Dribles certos" },
  { key: "duels_won", label: "Duelos ganhos" },
  { key: "tackles", label: "Desarmes" },
  { key: "fouls", label: "Faltas cometidas" },
  { key: "fouls_drawn", label: "Faltas sofridas" },
  { key: "saves", label: "Defesas" },
];

type Moment = { minute: number; extra?: number; text: string; tone?: "up" | "down" | "warning" };

/** O que o jogador fez e quando: gols, cartões e substituições (eventos) e chutes (fotos minuto a minuto). */
function moments(p: LivePlayer, data: MatchLive): Moment[] {
  const out: Moment[] = [];
  for (const e of data.events) {
    // Na API-Football, o gol contra fica do lado do time beneficiado: o jogador é do outro time.
    const own = e.type === "Goal" && e.detail === "Own Goal";
    if (e.player !== p.name || (own ? e.side === p.side : e.side !== p.side)) continue;
    if (e.type === "Goal") {
      const own = e.detail === "Own Goal";
      const missed = e.detail === "Missed Penalty";
      out.push({
        minute: e.minute,
        extra: e.extra,
        text: own ? "Gol contra" : missed ? "Pênalti perdido" : e.detail === "Penalty" ? "Gol de pênalti" : "Gol",
        tone: own || missed ? "down" : "up",
      });
    } else if (e.type === "Card") {
      const red = e.detail.includes("Red");
      out.push({
        minute: e.minute,
        extra: e.extra,
        text: red ? "Cartão vermelho" : "Cartão amarelo",
        tone: red ? "down" : "warning",
      });
    } else if (e.type === "Var" && (e.detail === "Goal cancelled" || e.detail === "Goal retracted")) {
      out.push({ minute: e.minute, extra: e.extra, text: "Gol anulado", tone: "down" });
    } else if (e.type === "subst") {
      out.push({ minute: e.minute, extra: e.extra, text: "Substituição" });
    }
  }
  for (const a of data.actions) {
    if (a.side !== p.side || a.kind === "corner") continue;
    const times = a.who.filter((n) => n === p.name).length;
    for (let i = 0; i < times; i++) {
      out.push({ minute: a.minute, text: a.kind === "shot_on" ? "Chute no gol" : "Chute para fora" });
    }
  }
  return out.sort((a, b) => b.minute - a.minute || (b.extra ?? 0) - (a.extra ?? 0));
}

function ratingTone(r: number) {
  return r >= 7.5 ? "bg-rating-hi" : r >= 6.5 ? "bg-rating-mid" : "bg-rating-lo";
}

/** Conteúdo do cartão: quem é, a nota, os números do jogo e o que fez nos últimos minutos. */
function PlayerMoment({ p, data }: { p: LivePlayer; data: MatchLive }) {
  const s = p.stats;
  const team = p.side === "home" ? data.home : data.away;
  const list = moments(p, data);
  const now = data.minute ?? 0;
  const recentShots = list.filter((m) => m.text.startsWith("Chute") && m.minute >= now - 15).length;
  const shown = STATS.filter((c) => (s[c.key] ?? 0) > 0);
  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="flex items-center gap-3 pr-8">
        <div
          className={cn(
            "flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-full border-2 bg-cover bg-top text-base font-bold text-white",
            p.side === "home" ? "border-home bg-home" : "border-away bg-away",
          )}
          style={data.source === "api_football" ? { backgroundImage: `url(${PHOTO_URL(p.player_id)})` } : undefined}
          aria-hidden="true"
        >
          {data.source === "api_football" ? null : (p.number ?? "")}
        </div>
        <div className="min-w-0">
          <Popover.Title className="font-heading truncate text-base font-semibold">{p.name}</Popover.Title>
          <p className="text-muted-foreground truncate text-xs">
            {p.number !== null && `${p.number} · `}
            {team} · {p.starter ? "titular" : "entrou no jogo"}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-2 text-center">
        <div className="bg-muted/50 rounded-lg p-2">
          <p className="text-muted-foreground text-[11px]">Minutos</p>
          <p className="font-semibold tabular-nums">{s.minutes_played !== undefined ? fmt(s.minutes_played) : "–"}</p>
        </div>
        <div className="bg-muted/50 rounded-lg p-2">
          <p className="text-muted-foreground text-[11px]">Gols · assist.</p>
          <p className="font-semibold tabular-nums">
            {fmt(s.goals ?? 0)} · {fmt(s.assists ?? 0)}
          </p>
        </div>
        <div className="bg-muted/50 rounded-lg p-2">
          <p className="text-muted-foreground text-[11px]">Nota</p>
          {s.rating ? (
            <p
              className={cn("mx-auto w-fit rounded px-1.5 font-semibold text-white tabular-nums", ratingTone(s.rating))}
            >
              {fmt(s.rating, 1)}
            </p>
          ) : (
            <p className="font-semibold">–</p>
          )}
        </div>
      </div>

      {shown.length > 0 ? (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
          {shown.map((c) => (
            <div key={c.key} className="flex justify-between gap-2 border-b border-dashed py-0.5">
              <dt className="text-muted-foreground">{c.label}</dt>
              <dd className="font-medium tabular-nums">
                {fmt(s[c.key])}
                {c.extra && <span className="text-muted-foreground font-normal"> ({fmt(s[c.extra] ?? 0)} no gol)</span>}
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="text-muted-foreground text-xs">Sem números de lance ainda.</p>
      )}

      <div>
        <p className="mb-1 font-medium">
          No jogo{" "}
          <span className="text-muted-foreground text-xs font-normal">
            {recentShots > 0
              ? `· ${recentShots} chute(s) nos últimos 15 min`
              : now > 0
                ? "· nenhum chute nos últimos 15 min"
                : ""}
          </span>
        </p>
        {list.length === 0 ? (
          <p className="text-muted-foreground text-xs">Nenhum lance registrado com o nome dele.</p>
        ) : (
          <ul className="flex max-h-36 flex-col gap-0.5 overflow-y-auto">
            {list.slice(0, 12).map((m, i) => (
              <li key={i} className="flex gap-2">
                <span className="text-muted-foreground w-10 shrink-0 tabular-nums">
                  {m.minute}
                  {m.extra ? `+${m.extra}` : ""}&apos;
                </span>
                <span
                  className={cn(
                    m.tone === "up" && "text-up",
                    m.tone === "down" && "text-down",
                    m.tone === "warning" && "text-warning",
                  )}
                >
                  {m.text}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {data.source === "api_football" && (
        <Link href={`/jogadores?id=${p.player_id}`} className="text-primary text-sm font-medium hover:underline">
          Ver o perfil e os números da temporada →
        </Link>
      )}
      <p className="text-muted-foreground text-[11px]">
        Números da fonte do jogo, com cerca de 1 minuto de atraso. Chutes por jogador vêm da diferença entre fotos
        seguidas. Descrição do momento, não sinal.
      </p>
    </div>
  );
}

/** Toque (ou clique) no jogador abre o cartão do momento dele. `children` é o visual do gatilho. */
export function PlayerPopover({
  p,
  data,
  className,
  style,
  children,
}: {
  p: LivePlayer;
  data: MatchLive;
  className?: string;
  style?: React.CSSProperties;
  children: React.ReactNode;
}) {
  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={`${p.name}: ver o momento do jogador`}
        style={style}
        className={cn(
          "focus-visible:ring-ring/60 cursor-pointer rounded-md outline-none focus-visible:ring-3",
          className,
        )}
      >
        {children}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={8} collisionPadding={8} className="z-50">
          <Popover.Popup className="bg-popover text-popover-foreground relative w-[min(92vw,340px)] rounded-xl border p-4 shadow-2xl transition-[opacity,scale] data-[ending-style]:scale-95 data-[ending-style]:opacity-0 data-[starting-style]:scale-95 data-[starting-style]:opacity-0">
            <Popover.Close
              aria-label="Fechar"
              className="text-muted-foreground hover:bg-muted absolute top-2 right-2 inline-flex size-9 items-center justify-center rounded-md"
            >
              <X className="size-4" aria-hidden="true" />
            </Popover.Close>
            <PlayerMoment p={p} data={data} />
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
