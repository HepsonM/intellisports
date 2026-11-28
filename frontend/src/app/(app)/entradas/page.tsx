"use client";

import { useQuery } from "@tanstack/react-query";
import { Info, ListChecks } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Ficha, odd, StatusBadge, when } from "@/components/entries/entry-parts";
import { TeamLogo } from "@/components/explore/parts";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { DATE_PRESETS, type EntriesResponse, type Entry, todayBrasilia } from "@/lib/entries";
import { FAMILIES, gameHref, type Game, KIND_LABEL, KINDS, kickoffTime, type NowView } from "@/lib/games";
import { pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

const ABOUT = (
  <>
    Toda decisão registrada no papel, de qualquer tipo, num lugar só. Cada entrada tem três informações fixas: o{" "}
    <b>tipo</b> (estudo, diário, múltipla, aposta no papel, palpite, regra antiga), o <b>momento</b> (decidida antes do
    jogo ou ao vivo) e a <b>família</b> do mercado (resultado, gols, escanteios, cartões, chutes). As abas separam pelo
    momento e pela situação; os botões filtram por família e tipo. Tudo fica no endereço da página: dá para salvar ou
    mandar o link.
  </>
);

const TABS = [
  { key: "agora", label: "Agora", hint: "Jogos rolando e das próximas 12 h, com as entradas de cada um." },
  { key: "pre", label: "Antes do jogo", hint: "Decididas antes do apito e ainda sem resultado." },
  { key: "aovivo", label: "Ao vivo", hint: "Decididas durante o jogo e ainda sem resultado." },
  { key: "encerradas", label: "Encerradas", hint: "Com resultado (ou anuladas), no período escolhido." },
  { key: "todas", label: "Todas", hint: "Tudo, no período escolhido." },
] as const;
type Tab = (typeof TABS)[number]["key"];

const PERIODS = [
  { key: "amanha", label: "Amanhã", range: (): [string, string] => [todayBrasilia(1), todayBrasilia(1)] },
  ...DATE_PRESETS,
];

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "h-8 shrink-0 rounded-full border px-3 text-xs",
        active ? "border-primary bg-primary/10 font-semibold" : "hover:bg-muted",
      )}
    >
      {children}
    </button>
  );
}

function EntryRow({ e, active, onClick }: { e: Entry; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-expanded={active}
      className={cn(
        "grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 px-4 py-2.5 text-left",
        active ? "bg-primary/10 shadow-[inset_3px_0_0_var(--primary)]" : "hover:bg-muted/50",
      )}
    >
      <span className="flex min-w-0 flex-col">
        <span className="truncate text-sm">
          <span className="text-muted-foreground">{e.family_label} · </span>
          <span className="font-semibold">{e.selection_label}</span>
          {e.odd ? <span className="tabular-nums"> a {odd(e.odd)}</span> : null}
        </span>
        <span className="text-muted-foreground truncate text-xs">
          {KIND_LABEL[e.kind ?? e.origin] ?? e.origin_label}
          {e.study_name && e.origin === "study" ? `: ${e.study_name}` : ""}
          {" · "}
          {e.moment === "live" && e.minute !== null ? `ao vivo, ${e.minute}'` : "antes do jogo"}
          {e.model_prob !== null && e.market_prob !== null
            ? ` · modelo ${pct(e.model_prob)} × casa ${pct(e.market_prob)}`
            : ""}
        </span>
      </span>
      <StatusBadge entry={e} />
    </button>
  );
}

function GameHeader({
  e,
}: {
  e: Pick<Entry, "match_id" | "home" | "away" | "home_api_id" | "away_api_id" | "league_name" | "kickoff"> & {
    extra?: string;
  };
}) {
  return (
    <div className="flex items-center justify-between gap-2 border-b px-4 py-2">
      <span className="flex min-w-0 items-center gap-2">
        <TeamLogo apiId={e.home_api_id} name={e.home} size={18} />
        <span className="truncate text-sm font-semibold">
          {e.home} × {e.away}
        </span>
        <TeamLogo apiId={e.away_api_id} name={e.away} size={18} />
        <span className="text-muted-foreground hidden truncate text-xs sm:inline">
          {e.league_name} · {e.extra ?? when(e.kickoff)}
        </span>
      </span>
      <Link href={`/jogo?id=${e.match_id}&aba=entradas`} className="text-primary shrink-0 text-xs hover:underline">
        Abrir o jogo ›
      </Link>
    </div>
  );
}

/** Entradas agrupadas por jogo (o cabeçalho do jogo e as entradas dele por família). */
function ByGame({
  groups,
  selected,
  onSelect,
}: {
  groups: { key: string; header: React.ReactNode; entries: Entry[] }[];
  selected: string | null;
  onSelect: (id: string | null) => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      {groups.map((g) => (
        <div key={g.key} className="bg-card overflow-hidden rounded-xl border">
          {g.header}
          <ul className="divide-y">
            {g.entries.map((e) => (
              <li key={e.id}>
                <EntryRow e={e} active={e.id === selected} onClick={() => onSelect(e.id === selected ? null : e.id)} />
                {e.id === selected && (
                  <div className="border-t p-4 lg:hidden">
                    <Ficha entry={e} onClose={() => onSelect(null)} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function gameExtra(g: Game) {
  if (g.status === "live")
    return `${g.period === "HT" ? "intervalo" : `${g.minute ?? 0}'`} · ${g.home_goals ?? 0} × ${g.away_goals ?? 0}`;
  if (g.status === "finished") return `encerrado · ${g.home_goals ?? 0} × ${g.away_goals ?? 0}`;
  return `hoje ${kickoffTime(g.kickoff)}`;
}

function groupByMatch(entries: Entry[], extra?: (e: Entry) => string) {
  const map = new Map<number, Entry[]>();
  for (const e of entries) map.set(e.match_id, [...(map.get(e.match_id) ?? []), e]);
  return [...map.values()].map((list) => ({
    key: String(list[0].match_id),
    header: <GameHeader e={{ ...list[0], extra: extra?.(list[0]) }} />,
    entries: list,
  }));
}

function EntriesPage() {
  const router = useRouter();
  const params = useSearchParams();
  const legacy = params.has("origem") || params.has("estudo") || params.has("periodo") || params.has("de");
  const tab = (params.get("aba") as Tab | null) ?? (legacy ? "todas" : "agora");
  const family = params.get("familia") ?? "";
  const kind = params.get("tipo") ?? params.get("origem") ?? "";
  const study = params.get("estudo") ?? "";
  const period = params.get("periodo") ?? (params.has("de") ? "" : tab === "encerradas" || tab === "todas" ? "7d" : "");
  const preset = PERIODS.find((p) => p.key === period);
  const presetRange = preset ? preset.range() : null;
  const from = params.get("de") ?? presetRange?.[0] ?? todayBrasilia(-6);
  const to = params.get("ate") ?? presetRange?.[1] ?? todayBrasilia();
  const all = period === "tudo";
  const [selected, setSelected] = useState<string | null>(null);
  const [showKinds, setShowKinds] = useState(false);

  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === "") next.delete(k);
      else next.set(k, v);
    }
    router.replace(`/entradas?${next.toString()}`, { scroll: false });
  };

  const now = useQuery({
    queryKey: ["entries", "now"],
    queryFn: () => api<NowView>("/api/entries/now"),
    refetchInterval: 60_000,
    enabled: tab === "agora",
  });
  const listing = useQuery({
    queryKey: ["entries", tab, study, all ? "tudo" : from, all ? "" : to],
    queryFn: () => {
      const q = new URLSearchParams();
      if (study) q.set("study", study);
      if (tab === "pre" || tab === "aovivo") {
        q.set("moment", tab === "pre" ? "pre" : "live");
        q.set("status", "pending");
      } else if (!all) {
        q.set("date_from", from);
        q.set("date_to", to);
      }
      return api<EntriesResponse>(`/api/entries?${q.toString()}`);
    },
    refetchInterval: 120_000,
    enabled: tab !== "agora",
  });

  // Base da aba (antes dos filtros de família e tipo): as contagens dos botões saem daqui.
  const base: Entry[] =
    tab === "agora"
      ? (now.data?.games ?? []).flatMap((g) => g.entries)
      : (listing.data?.entries ?? []).filter((e) => (tab === "encerradas" ? e.status !== "pending" : true));
  const passes = (e: Entry, skip?: "family" | "kind") =>
    (skip === "family" || !family || e.family === family) &&
    (skip === "kind" || !kind || (e.kind ?? e.origin) === kind) &&
    (!study || e.study_key === study);
  const rows = base.filter((e) => passes(e));
  const current = rows.find((e) => e.id === selected) ?? null;
  const pending = tab === "agora" ? now.isPending : listing.isPending;
  const error = tab === "agora" ? now.error : listing.error;

  let groups: { key: string; header: React.ReactNode; entries: Entry[] }[] = [];
  if (tab === "agora") {
    groups = (now.data?.games ?? [])
      .map((g) => ({
        key: String(g.match_id),
        header: <GameHeader e={{ ...g, extra: gameExtra(g) }} />,
        entries: g.entries.filter((e) => passes(e)),
      }))
      .filter((g) => g.entries.length > 0);
  } else {
    const sorted = [...rows].sort((a, b) =>
      tab === "encerradas"
        ? b.kickoff.localeCompare(a.kickoff)
        : tab === "aovivo"
          ? (b.minute ?? 0) - (a.minute ?? 0)
          : a.kickoff.localeCompare(b.kickoff),
    );
    groups = groupByMatch(sorted);
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={ListChecks}
        title="Entradas"
        summary="Toda decisão registrada no papel, de qualquer tipo, separada por momento e por mercado."
        about={ABOUT}
      />

      <div className="flex gap-1 overflow-x-auto border-b" role="tablist" aria-label="Momento">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => {
              setSelected(null);
              set({ aba: t.key, periodo: null, de: null, ate: null, origem: null });
            }}
            className={cn(
              "-mb-px shrink-0 border-b-2 px-3 py-2 text-sm",
              tab === t.key ? "border-primary font-semibold" : "text-muted-foreground border-transparent",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      <p className="text-muted-foreground -mt-2 text-xs">{TABS.find((t) => t.key === tab)?.hint}</p>

      <div className="flex flex-col gap-2">
        {study && (
          <button
            type="button"
            onClick={() => set({ estudo: null })}
            className="border-primary bg-primary/10 flex h-8 w-fit items-center gap-2 rounded-full border px-3 text-xs"
          >
            Só o estudo: {rows[0]?.study_name ?? study} <span aria-hidden="true">✕</span>
            <span className="sr-only">(tirar o filtro)</span>
          </button>
        )}
        <div className="flex gap-1.5 overflow-x-auto pb-1" role="group" aria-label="Família de mercado">
          {[{ key: "", label: "Todas" }, ...FAMILIES].map((f) => (
            <Chip key={f.key || "todas"} active={family === f.key} onClick={() => set({ familia: f.key })}>
              {f.label} ({base.filter((e) => passes(e, "family") && (!f.key || e.family === f.key)).length})
            </Chip>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Tipo de entrada">
          {[{ key: "", label: "Todos os tipos" }, ...KINDS].map((k) => {
            const count = base.filter((e) => passes(e, "kind") && (!k.key || (e.kind ?? e.origin) === k.key)).length;
            if (k.key && count === 0 && kind !== k.key) return null;
            return (
              <Chip key={k.key || "todos"} active={kind === k.key} onClick={() => set({ tipo: k.key, origem: null })}>
                {k.label} ({count})
              </Chip>
            );
          })}
          <button
            type="button"
            onClick={() => setShowKinds((v) => !v)}
            className="text-primary flex items-center gap-1 text-xs hover:underline"
            aria-expanded={showKinds}
          >
            <Info className="size-3.5" aria-hidden="true" /> O que é cada tipo?
          </button>
        </div>
        {showKinds && (
          <ul className="bg-card grid gap-2 rounded-xl border p-3 text-xs sm:grid-cols-2">
            {KINDS.map((k) => (
              <li key={k.key}>
                <b>{k.label}:</b> <span className="text-muted-foreground">{k.about}</span>
              </li>
            ))}
          </ul>
        )}
        {(tab === "encerradas" || tab === "todas") && (
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Período (dia do jogo)">
            {PERIODS.map((p) => (
              <Chip key={p.key} active={period === p.key} onClick={() => set({ periodo: p.key, de: null, ate: null })}>
                {p.label}
              </Chip>
            ))}
            <label className="flex h-8 items-center gap-2 rounded-full border px-3 text-xs">
              <span className="text-muted-foreground">de</span>
              <input
                type="date"
                value={all ? "" : from}
                onChange={(e) => set({ de: e.target.value, ate: to, periodo: null })}
                className="bg-transparent text-xs"
                aria-label="Data inicial"
              />
              <span className="text-muted-foreground">até</span>
              <input
                type="date"
                value={all ? "" : to}
                onChange={(e) => set({ de: from, ate: e.target.value, periodo: null })}
                className="bg-transparent text-xs"
                aria-label="Data final"
              />
            </label>
            <span className="text-muted-foreground text-[11px]">pelo dia do jogo, em Brasília</span>
          </div>
        )}
      </div>

      {pending && (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
      )}
      {error && (
        <ErrorState message={error.message} onRetry={() => (tab === "agora" ? now.refetch() : listing.refetch())} />
      )}
      {!pending && !error && groups.length === 0 && (
        <EmptyState title="Nenhuma entrada aqui">
          {tab === "agora"
            ? "Nenhum jogo rolando ou das próximas 12 horas tem entrada. As entradas antes do jogo são decididas até 70 minutos antes do apito."
            : "Troque a aba, o período ou os filtros de família e tipo."}
        </EmptyState>
      )}
      {groups.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
          <ByGame groups={groups} selected={selected} onSelect={setSelected} />
          <aside className="bg-card hidden h-fit rounded-2xl border p-4 lg:sticky lg:top-4 lg:block">
            {current ? (
              <Ficha entry={current} />
            ) : (
              <p className="text-muted-foreground text-sm">Clique numa entrada para ver a ficha completa.</p>
            )}
          </aside>
        </div>
      )}
      {tab === "agora" && now.data && (
        <p className="text-muted-foreground text-xs">
          Ao vivo pelo minuto, depois os próximos pelo horário, e os encerrados nas últimas 3 horas por último.{" "}
          {now.data.games.length > 0 && (
            <Link href={gameHref(now.data.games[0])} className="text-primary hover:underline">
              Abrir o primeiro jogo ›
            </Link>
          )}
        </p>
      )}
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<LoadingState />}>
      <EntriesPage />
    </Suspense>
  );
}
