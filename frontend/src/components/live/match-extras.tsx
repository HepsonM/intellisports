"use client";

import { Crown, Flame } from "lucide-react";
import { useState } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { PHOTO_URL, PlayerPopover } from "@/components/live/player-card";
import { Term } from "@/components/term";
import { formatPct } from "@/lib/api";
import type { LivePlayer, LiveWindow, MatchLive } from "@/lib/types";
import { useMediaQuery } from "@/lib/use-media-query";
import { cn } from "@/lib/utils";

const num = (v: number, digits = 0) =>
  v.toLocaleString("pt-BR", { maximumFractionDigits: digits, minimumFractionDigits: digits });

const WINDOW_STATS: { key: string; label: string; digits?: number }[] = [
  { key: "xg", label: "xG", digits: 2 },
  { key: "shots", label: "Chutes" },
  { key: "shots_on", label: "No gol" },
  { key: "corners", label: "Escanteios" },
];

/** Frase do momento, só com números do período "últimos 15'". */
export function momentSentence(data: MatchLive): string | null {
  const w = data.windows.find((x) => x.key === "last15");
  if (!w || w.dominance === null) return null;
  const shots = w.stats.shots;
  const shotsText = shots ? `, ${num(shots[0])} chutes contra ${num(shots[1])}` : "";
  const pos = w.possession_home;
  if (w.dominance >= 0.62) {
    const posText = pos !== null ? `, ${num(pos)}% da bola` : "";
    return `Nos últimos 15 minutos manda ${data.home}${shotsText}${posText}.`;
  }
  if (w.dominance <= 0.38) {
    const posText = pos !== null ? `, ${num(100 - pos)}% da bola` : "";
    const awayShots = shots ? `, ${num(shots[1])} chutes contra ${num(shots[0])}` : "";
    return `Nos últimos 15 minutos manda ${data.away}${awayShots}${posText}.`;
  }
  return `Últimos 15 minutos equilibrados${shotsText}.`;
}

export function WindowsCard({ data }: { data: MatchLive }) {
  const [key, setKey] = useState<LiveWindow["key"]>("all");
  const w = data.windows.find((x) => x.key === key) ?? data.windows[0];
  if (!w) return null;
  const sentence = momentSentence(data);
  const dominance = w.dominance ?? 0.5;
  return (
    <div className="flex flex-col gap-3 text-sm">
      {(data.strong_pressure || data.superiority || sentence) && (
        <div className="flex flex-col gap-1 rounded-lg border px-3 py-2">
          {sentence && <p>{sentence}</p>}
          <div className="flex flex-wrap gap-2 text-xs">
            {data.strong_pressure && (
              <span className="flex items-center gap-1 rounded-full border px-2 py-0.5">
                <Flame className={cn("size-3.5", data.strong_pressure === "home" ? "text-home" : "text-away")} />
                Forte pressão: {data.strong_pressure === "home" ? data.home : data.away}
              </span>
            )}
            {data.superiority && (
              <span className="flex items-center gap-1 rounded-full border px-2 py-0.5">
                <Crown className={cn("size-3.5", data.superiority === "home" ? "text-home" : "text-away")} />
                Superioridade no jogo: {data.superiority === "home" ? data.home : data.away}
              </span>
            )}
          </div>
        </div>
      )}
      <div className="flex flex-wrap gap-1" role="group" aria-label="Período">
        {data.windows.map((x) => (
          <button
            key={x.key}
            type="button"
            onClick={() => setKey(x.key)}
            className={cn(
              "h-8 rounded-full border px-3 text-xs",
              x.key === w.key ? "bg-primary text-primary-foreground border-primary" : "hover:bg-muted",
            )}
          >
            {x.label}
          </button>
        ))}
      </div>
      <div>
        <div className="flex justify-between text-xs">
          <span>
            {data.home} · P {num(w.pressure[0], 1)}
          </span>
          <span className="text-muted-foreground">Domínio</span>
          <span>
            P {num(w.pressure[1], 1)} · {data.away}
          </span>
        </div>
        <div
          className="bg-muted mt-1 flex h-2.5 overflow-hidden rounded-full"
          aria-label={`Domínio: ${formatPct(dominance, 0)}`}
        >
          <div className="bg-home h-full" style={{ width: `${dominance * 100}%` }} />
          <div className="bg-away h-full flex-1" />
        </div>
        <div className="text-muted-foreground mt-0.5 flex justify-between text-xs">
          <span>{formatPct(dominance, 0)}</span>
          <span>{formatPct(1 - dominance, 0)}</span>
        </div>
      </div>
      <table className="w-full text-sm">
        <tbody>
          {WINDOW_STATS.filter((s) => w.stats[s.key]).map((s) => (
            <tr key={s.key} className="border-t">
              <td className="py-1 tabular-nums">{num(w.stats[s.key][0], s.digits ?? 0)}</td>
              <td className="text-muted-foreground text-center text-xs">
                {s.key === "xg" ? <Term id="xg">xG</Term> : s.label}
              </td>
              <td className="text-right tabular-nums">{num(w.stats[s.key][1], s.digits ?? 0)}</td>
            </tr>
          ))}
          {w.possession_home !== null && (
            <tr className="border-t">
              <td className="py-1 tabular-nums">{num(w.possession_home)}%</td>
              <td className="text-muted-foreground text-center text-xs">Posse</td>
              <td className="text-right tabular-nums">{num(100 - w.possession_home)}%</td>
            </tr>
          )}
        </tbody>
      </table>
      <ChartGuide title="Como ler este resumo">
        <p>
          <strong>P</strong> é a pressão média do time no período escolhido (0 a 100) e <strong>Domínio</strong> é a
          fatia da pressão total que é dele. Compare os dois times do mesmo jogo, não com outros jogos.
        </p>
        <p>
          <strong>Forte pressão</strong>: nos últimos 15 minutos, 7 minutos com pressão de 40+ (ou 5 com 50+).{" "}
          <strong>Superioridade</strong>: pressão média no jogo 15 pontos acima da do adversário. São só descrição do
          jogo, não sinal de aposta: a pressão ainda está em teste.
        </p>
        <p>
          &quot;Últimos 15&apos;&quot; mostra o xG criado só nesse trecho: é o que ajuda a ver se o time continua
          chegando com perigo agora.
        </p>
      </ChartGuide>
    </div>
  );
}

// --- Campo com a escalação ---------------------------------------------------------------------------------------------

function shortName(name: string) {
  const parts = name.split(" ");
  return parts.length > 1 ? parts.slice(1).join(" ") : name;
}

function PitchPlayer({
  p,
  data,
  x,
  y,
  compact,
}: {
  p: LivePlayer;
  data: MatchLive;
  x: number;
  y: number;
  compact: boolean;
}) {
  const s = p.stats;
  const side = p.side;
  const photo = data.source === "api_football";
  return (
    <PlayerPopover
      p={p}
      data={data}
      className={cn(
        "absolute flex -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-0.5 text-center transition-transform hover:scale-110",
        compact ? "w-16" : "w-20",
      )}
      style={{ left: `${x}%`, top: `${y}%` }}
    >
      <span className="relative block">
        <span
          className={cn(
            "flex items-center justify-center overflow-hidden rounded-full border-2 bg-cover bg-top text-xs font-bold text-white shadow-md",
            compact ? "size-9" : "size-10",
            side === "home" ? "border-home bg-home" : "border-away bg-away",
          )}
          style={photo ? { backgroundImage: `url(${PHOTO_URL(p.player_id)})` } : undefined}
          aria-hidden="true"
        >
          {photo ? null : (p.number ?? "")}
        </span>
        {photo && p.number !== null && (
          <span
            className={cn(
              "absolute -bottom-1 -left-1.5 min-w-4 rounded-full px-1 text-[9px] font-bold text-white tabular-nums",
              side === "home" ? "bg-home" : "bg-away",
            )}
          >
            {p.number}
          </span>
        )}
        {s.goals ? (
          <span className="absolute -top-1.5 -right-2 rounded-full bg-white px-1 text-[10px] leading-4 font-bold text-black">
            ⚽{s.goals > 1 ? s.goals : ""}
          </span>
        ) : null}
        {s.redcards ? (
          <span className="bg-down absolute -top-1 -left-1.5 h-3.5 w-2.5 rounded-[2px]" aria-label="vermelho" />
        ) : s.yellowcards ? (
          <span className="bg-warning absolute -top-1 -left-1.5 h-3.5 w-2.5 rounded-[2px]" aria-label="amarelo" />
        ) : null}
        {s.rating ? (
          <span
            className={cn(
              "absolute -right-3 -bottom-1 rounded px-1 text-[9px] font-semibold text-white tabular-nums",
              s.rating >= 7.5 ? "bg-rating-hi" : s.rating >= 6.5 ? "bg-rating-mid" : "bg-rating-lo",
            )}
          >
            {num(s.rating, 1)}
          </span>
        ) : null}
      </span>
      <span className="max-w-full truncate rounded bg-black/35 px-1 text-[10px] leading-tight text-white">
        {shortName(p.name)}
      </span>
    </PlayerPopover>
  );
}

/**
 * Titulares no campo pela posição que a fonte informa ("linha:coluna"). Na horizontal, o mandante ataca para a
 * direita; no celular o campo fica em pé e o mandante ataca para cima. Tocar num jogador abre o cartão do momento.
 */
export function Pitch({ data }: { data: MatchLive }) {
  const vertical = useMediaQuery("(max-width: 639px)");
  const placed: { p: LivePlayer; x: number; y: number }[] = [];
  for (const side of ["home", "away"] as const) {
    const xi = data.players.filter((p) => p.side === side && p.starter && p.formation_field?.includes(":"));
    const rows = Math.max(1, ...xi.map((p) => Number(p.formation_field!.split(":")[0])));
    for (const p of xi) {
      const [r, col] = p.formation_field!.split(":").map(Number);
      const inRow = xi.filter((q) => Number(q.formation_field!.split(":")[0]) === r).length;
      const depth = rows > 1 ? (r - 1) / (rows - 1) : 0; // 0 = goleiro, 1 = linha mais avançada
      const along = side === "home" ? 5 + depth * 40 : 95 - depth * 40; // ao longo do campo
      const across = Math.min(90, Math.max(10, ((col - 0.5) / inRow) * 100)); // de lado a lado
      const spread = side === "home" ? across : 100 - across;
      placed.push(vertical ? { p, x: spread, y: 100 - along } : { p, x: along, y: spread });
    }
  }
  if (!placed.length) return null;
  const subs = data.players.filter((p) => !p.starter && (p.stats.minutes_played ?? 0) > 0);
  const line = "absolute border-white/40";
  return (
    <div className="flex flex-col gap-2">
      <div className="text-muted-foreground flex justify-between text-xs">
        <span>
          {vertical ? "↑ " : ""}
          {data.home} {data.formation.home ? `· ${data.formation.home}` : ""}
        </span>
        <span>
          {data.formation.away ? `${data.formation.away} · ` : ""}
          {data.away}
          {vertical ? " ↓" : ""}
        </span>
      </div>
      <div
        className={cn(
          "relative w-full overflow-hidden rounded-xl border border-white/10",
          vertical ? "mx-auto aspect-[10/15] max-w-md" : "aspect-[16/10] min-h-[320px]",
        )}
        style={{
          background: `repeating-linear-gradient(${vertical ? "0deg" : "90deg"}, var(--pitch-a) 0 10%, var(--pitch-b) 10% 20%)`,
        }}
        role="group"
        aria-label="Escalação em campo. Toque num jogador para ver o momento dele."
      >
        <div className={cn(line, "inset-[3%] rounded-sm border")} />
        {vertical ? (
          <>
            <div className={cn(line, "inset-x-[3%] top-1/2 border-t")} />
            <div
              className={cn(line, "top-1/2 left-1/2 size-[24%] -translate-x-1/2 -translate-y-1/2 rounded-full border")}
            />
            <div className={cn(line, "top-[3%] left-[25%] h-[14%] w-[50%] border border-t-0")} />
            <div className={cn(line, "bottom-[3%] left-[25%] h-[14%] w-[50%] border border-b-0")} />
          </>
        ) : (
          <>
            <div className={cn(line, "inset-y-[3%] left-1/2 border-l")} />
            <div
              className={cn(line, "top-1/2 left-1/2 size-[18%] -translate-x-1/2 -translate-y-1/2 rounded-full border")}
            />
            <div className={cn(line, "top-[25%] left-[3%] h-[50%] w-[14%] border border-l-0")} />
            <div className={cn(line, "top-[25%] right-[3%] h-[50%] w-[14%] border border-r-0")} />
          </>
        )}
        {placed.map(({ p, x, y }) => (
          <PitchPlayer key={`${p.side}-${p.player_id}`} p={p} data={data} x={x} y={y} compact={vertical} />
        ))}
      </div>
      {subs.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-muted-foreground">Entraram:</span>
          {subs.map((p) => (
            <PlayerPopover
              key={`${p.side}-${p.player_id}`}
              p={p}
              data={data}
              className="hover:bg-muted inline-flex min-h-8 items-center gap-1.5 rounded-full border px-2.5"
            >
              <span
                className={cn("size-2 rounded-full", p.side === "home" ? "bg-home" : "bg-away")}
                aria-hidden="true"
              />
              {p.name}
            </PlayerPopover>
          ))}
        </div>
      )}
      <p className="text-muted-foreground text-xs">Toque num jogador para ver os números e os lances dele no jogo.</p>
    </div>
  );
}
