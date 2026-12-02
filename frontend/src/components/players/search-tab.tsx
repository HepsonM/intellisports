"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { type PlayerSearchItem, POSITION_NAMES, playerPhoto } from "@/lib/explore";

type LocalPlayer = {
  player_id: number;
  name: string;
  position: string | null;
  position_name: string;
  team: string;
  league: string;
  last_game: string;
  games: number;
};

const brDay = (iso: string) =>
  new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "2-digit" });

function PlayerLink({ id, name, detail }: { id: number; name: string; detail: string }) {
  return (
    <Link
      href={`/jogadores?id=${id}`}
      className="bg-card hover:border-primary/60 hover:bg-surface-2 flex items-center gap-3 rounded-xl border p-3 text-sm transition-colors"
    >
      <span
        className="bg-muted size-10 shrink-0 rounded-full bg-cover bg-top"
        style={{ backgroundImage: `url(${playerPhoto(id)})` }}
        aria-hidden="true"
      />
      <span className="min-w-0">
        <span className="block truncate font-medium">{name}</span>
        <span className="text-muted-foreground block truncate text-xs">{detail}</span>
      </span>
    </Link>
  );
}

/** Aba Buscar: primeiro no nosso banco (grátis, enquanto digita); a API-Football só se o jogador não estiver lá. */
export function SearchTab() {
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [remote, setRemote] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTerm(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);
  const local = useQuery({
    queryKey: ["props", "search", term],
    queryFn: () => api<LocalPlayer[]>(`/api/explore/props/search?q=${encodeURIComponent(term)}`),
    enabled: term.length >= 2,
    staleTime: 600_000,
  });
  const api365 = useQuery({
    queryKey: ["explore", "players", remote],
    queryFn: () => api<PlayerSearchItem[]>(`/api/explore/players/search?q=${encodeURIComponent(remote)}`),
    enabled: remote.length >= 3,
    staleTime: Infinity,
  });
  return (
    <div className="flex flex-col gap-3">
      <label className="relative block max-w-xl">
        <span className="sr-only">Nome do jogador</span>
        <Search
          className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
          aria-hidden="true"
        />
        <input
          type="search"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Nome do jogador (ex.: Saka, Estêvão)"
          className="bg-background focus-visible:ring-ring/50 min-h-11 w-full rounded-lg border pr-3 pl-9 text-sm outline-none focus-visible:ring-3"
        />
      </label>
      {term.length < 2 && (
        <p className="text-muted-foreground text-sm">
          Busca nos ~60 mil jogos do nosso banco, sem gastar requisição. Digite 2 letras ou mais.
        </p>
      )}
      {local.isFetching && <LoadingState label="Buscando..." rows={3} />}
      {local.isError && <ErrorState message={local.error.message} onRetry={() => local.refetch()} />}
      {local.data && local.data.length > 0 && (
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {local.data.map((p) => (
            <li key={p.player_id}>
              <PlayerLink
                id={p.player_id}
                name={p.name}
                detail={[p.team, p.position_name, `${p.games} jogos`, `último ${brDay(p.last_game)}`]
                  .filter(Boolean)
                  .join(" · ")}
              />
            </li>
          ))}
        </ul>
      )}
      {local.data && term.length >= 2 && (
        <div className="flex flex-col gap-2">
          {local.data.length === 0 && (
            <EmptyState title="Ninguém com esse nome no nosso banco">
              Tente o sobrenome, sem acento, ou busque na API-Football.
            </EmptyState>
          )}
          {term.length >= 3 && remote !== term && (
            <Button variant="outline" className="w-fit" onClick={() => setRemote(term)}>
              Não achou? Buscar na API-Football (gasta 1 requisição)
            </Button>
          )}
        </div>
      )}
      {api365.isFetching && <LoadingState label="Buscando na API-Football..." rows={3} />}
      {api365.isError && <ErrorState message={api365.error.message} onRetry={() => api365.refetch()} />}
      {api365.data && remote === term && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Na API-Football</h3>
          {api365.data.length === 0 ? (
            <EmptyState title="Nenhum jogador encontrado" />
          ) : (
            <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {api365.data.map((p) => (
                <li key={p.id}>
                  <PlayerLink
                    id={p.id}
                    name={p.name}
                    detail={[
                      p.position && (POSITION_NAMES[p.position] ?? p.position),
                      p.age && `${p.age} anos`,
                      p.nationality,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  />
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
