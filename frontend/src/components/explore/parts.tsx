"use client";
/* eslint-disable @next/next/no-img-element -- escudos e logos externos pequenos (servidor de imagens da API-Football) */

import Link from "next/link";

import { teamLogo, type ExploreGame } from "@/lib/explore";
import { LEAGUE_NAMES } from "@/lib/football";
import { cn } from "@/lib/utils";

const TZ = "America/Sao_Paulo";

/** Escudo do time (pelo código da API-Football) ou a inicial, quando o código ainda não é conhecido. */
export function TeamLogo({ apiId, name, size = 24 }: { apiId: number | null; name: string; size?: number }) {
  if (apiId) {
    return (
      <img src={teamLogo(apiId)} alt="" width={size} height={size} loading="lazy" className="shrink-0 object-contain" />
    );
  }
  return (
    <span
      aria-hidden="true"
      className="bg-muted text-muted-foreground flex shrink-0 items-center justify-center rounded-full text-[10px] font-semibold"
      style={{ width: size, height: size }}
    >
      {name.slice(0, 1)}
    </span>
  );
}

/** Nome do clube com escudo, ligado à página dele. */
export function ClubLink({
  id,
  apiId,
  name,
  className,
}: {
  id: number | null;
  apiId: number | null;
  name: string;
  className?: string;
}) {
  const body = (
    <>
      <TeamLogo apiId={apiId} name={name} size={20} />
      <span className="truncate">{name}</span>
    </>
  );
  if (id === null) return <span className={cn("flex min-w-0 items-center gap-2", className)}>{body}</span>;
  return (
    <Link href={`/clubes?id=${id}`} className={cn("flex min-w-0 items-center gap-2 hover:underline", className)}>
      {body}
    </Link>
  );
}

/** Resultados em português (V vitória, E empate, D derrota) para as letras da API (W, D, L), que o `FormStrip` lê:
 * sem isso, a derrota "D" virava empate. */
export const fromPortuguese = (results: string[]) => results.map((r) => ({ V: "W", E: "D", D: "L" })[r] ?? r);

/** V/E/D em quadradinhos coloridos (forma recente). Recebe as letras da API (W, D, L). */
export function FormStrip({ results, label }: { results: string[]; label?: string }) {
  const tone: Record<string, string> = { V: "bg-up", W: "bg-up", E: "bg-muted-foreground", D: "bg-down", L: "bg-down" };
  const text: Record<string, string> = { W: "V", D: "E", L: "D", V: "V", E: "E" };
  return (
    <span className="inline-flex gap-0.5" aria-label={label ?? `Forma: ${results.map((r) => text[r] ?? r).join(" ")}`}>
      {results.map((r, i) => (
        <span
          key={i}
          aria-hidden="true"
          className={cn(
            "flex size-5 items-center justify-center rounded text-[10px] font-bold text-white",
            tone[r] ?? "bg-muted",
          )}
        >
          {text[r] ?? r}
        </span>
      ))}
    </span>
  );
}

function when(iso: string) {
  return new Date(iso).toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: TZ,
  });
}

/** Lista de jogos (próximos ou resultados), com escudos e link para o Ao vivo quando o jogo está rolando. */
export function GameList({ games, showLeague = false }: { games: ExploreGame[]; showLeague?: boolean }) {
  return (
    <ul className="divide-y text-sm">
      {games.map((g) => {
        const live = g.status === "live";
        const done = g.status === "finished";
        return (
          <li key={g.match_id} className="grid grid-cols-[4.5rem_1fr_auto] items-center gap-2 py-2">
            <span className={cn("text-xs tabular-nums", live ? "text-primary font-semibold" : "text-muted-foreground")}>
              {live ? "ao vivo" : when(g.kickoff_utc)}
              {showLeague && <span className="block truncate">{LEAGUE_NAMES[g.league] ?? g.league}</span>}
            </span>
            <span className="flex min-w-0 flex-col gap-1">
              <ClubLink id={g.home_id} apiId={g.home_api_id} name={g.home} />
              <ClubLink id={g.away_id} apiId={g.away_api_id} name={g.away} />
            </span>
            <span className="flex flex-col items-end gap-1 font-semibold tabular-nums">
              {done || live ? (
                <>
                  <span>{g.home_goals ?? "–"}</span>
                  <span>{g.away_goals ?? "–"}</span>
                </>
              ) : (
                <span className="text-muted-foreground text-xs font-normal">
                  {g.status === "postponed" ? "adiado" : ""}
                </span>
              )}
              {live && (
                <Link href={`/jogo?id=${g.match_id}`} className="text-primary text-xs font-medium hover:underline">
                  abrir
                </Link>
              )}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
