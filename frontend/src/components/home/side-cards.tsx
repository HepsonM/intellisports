"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleDot, Clock, FlaskConical, ListChecks, Route, Wallet } from "lucide-react";
import Link from "next/link";

import { useBankroll } from "@/components/kill-switch";
import type { ProtocolProgress } from "@/components/protocols-card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, formatBrl } from "@/lib/api";
import type { NowView } from "@/lib/games";
import type { SignalsView } from "@/lib/types";

function Box({
  icon: Icon,
  title,
  href,
  link,
  children,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  href: string;
  link: string;
  children: React.ReactNode;
}) {
  return (
    <section className="bg-card flex flex-col gap-3 rounded-xl border p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Icon className="text-primary size-4" aria-hidden="true" /> {title}
        </h2>
        <Link href={href} className="text-primary text-xs hover:underline">
          {link} ›
        </Link>
      </div>
      {children}
    </section>
  );
}

/** Entradas de agora, em números: cada número leva à aba certa de Entradas, em 1 clique. */
export function EntriesNowCard() {
  const query = useQuery({
    queryKey: ["entries", "now"],
    queryFn: () => api<NowView>("/api/entries/now"),
    refetchInterval: 60_000,
    retry: 3,
  });
  const c = query.data?.counts;
  const rows = [
    { icon: Clock, label: "antes do jogo, aguardando", value: c?.pre_waiting, href: "/entradas?aba=pre" },
    { icon: CircleDot, label: "em jogos rolando", value: c?.live, href: "/entradas?aba=aovivo" },
    {
      icon: ListChecks,
      label: "encerradas nas últimas 3 h",
      value: c?.finished_recent,
      href: "/entradas?aba=encerradas",
    },
  ];
  return (
    <Box icon={ListChecks} title="Entradas de agora" href="/entradas?aba=agora" link="Ver todas">
      {query.isPending ? (
        <Skeleton className="h-20" />
      ) : (
        <ul className="flex flex-col gap-1">
          {rows.map((r) => (
            <li key={r.href}>
              <Link
                href={r.href}
                className="hover:bg-muted -mx-2 flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm"
              >
                <r.icon className="text-muted-foreground size-4" aria-hidden="true" />
                <span className="font-heading w-6 text-right font-bold tabular-nums">{r.value ?? "–"}</span>
                <span className="text-muted-foreground">{r.label}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Box>
  );
}

type Studies = { trials_in_n: number; studies: ProtocolProgress[] };

/** Ritmo por dia e data prevista: a do servidor (ritmo recente); sem ela, pelo andamento desde o registro. */
export function studyEta(s: ProtocolProgress, now = Date.now()): { rate: number | null; eta: Date | null } {
  if (s.eta !== undefined && s.rate_per_day !== undefined) {
    return { rate: s.rate_per_day ?? null, eta: s.eta ? new Date(`${s.eta}T12:00:00-03:00`) : null };
  }
  if (!s.registered_at || s.done <= 0) return { rate: null, eta: null };
  const days = (now - new Date(s.registered_at).getTime()) / 86_400_000;
  if (days < 0.5) return { rate: null, eta: null };
  const rate = s.done / days;
  return { rate, eta: new Date(now + ((s.target - s.done) / rate) * 86_400_000) };
}

const shortDate = (d: Date) =>
  d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", timeZone: "America/Sao_Paulo" });

/** Caminho até a banca, compacto: em que etapa está cada estudo e por que a banca está parada. */
export function PathToBankCard() {
  const studies = useQuery({
    queryKey: ["observation", "studies"],
    queryFn: () => api<Studies>("/api/observation/studies"),
    refetchInterval: 300_000,
  });
  const signals = useQuery({ queryKey: ["signals"], queryFn: () => api<SignalsView>("/api/betting/signals") });
  const list = (studies.data?.studies ?? []).filter((s) => s.key !== "observation");
  const testing = list.filter((s) => !s.ready);
  const approved = signals.data?.components.length ?? 0;
  const next = testing
    .map((s) => ({ s, ...studyEta(s) }))
    .filter((x) => x.eta)
    .sort((a, b) => (a.eta as Date).getTime() - (b.eta as Date).getTime())[0];
  return (
    <Box icon={Route} title="Caminho até a banca" href="/estudos" link="Ver o caminho">
      {studies.isPending ? (
        <Skeleton className="h-20" />
      ) : (
        <div className="flex flex-col gap-2 text-sm">
          <p className="flex flex-wrap gap-x-3 gap-y-1">
            <span>
              <FlaskConical className="mr-1 inline size-3.5" aria-hidden="true" />
              Em teste <b className="tabular-nums">{testing.length}</b>
            </span>
            <span>
              Aprovados <b className="tabular-nums">{approved}</b>
            </span>
            <span>
              Banca <b>{approved ? "ativa" : "parada"}</b>
            </span>
          </p>
          {next && (
            <p className="text-muted-foreground text-xs">
              Próximo resultado: {next.s.name}, previsto por volta de {shortDate(next.eta as Date)}.
            </p>
          )}
          {!approved && (
            <p className="text-muted-foreground text-xs">
              A banca está parada porque nenhum estudo foi aprovado. Se nenhum provar vantagem, ela não começa: é o
              sistema funcionando.
            </p>
          )}
        </div>
      )}
    </Box>
  );
}

export function BankrollLine() {
  const query = useBankroll();
  const b = query.data;
  return (
    <Box icon={Wallet} title="Banca fictícia" href="/banca" link="Banca">
      {b ? (
        <p className="text-sm">
          <span className="font-heading text-xl font-bold tabular-nums">{formatBrl(b.balance)}</span>
          <span className="text-muted-foreground block text-xs">
            {b.open_bets} aberta(s) ·{" "}
            {b.kill_switch ? "tudo parado" : b.can_bet ? "Agente de Risco liberado" : "Agente de Risco bloqueando"}
          </span>
        </p>
      ) : (
        <Skeleton className="h-10" />
      )}
    </Box>
  );
}
