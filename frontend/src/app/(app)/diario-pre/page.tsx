"use client";

import { useQuery } from "@tanstack/react-query";
import { ClipboardList } from "lucide-react";
import Link from "next/link";

import { Callout } from "@/components/patterns/callout";
import { PageHeader } from "@/components/patterns/page-header";
import { EmptyState, ErrorState } from "@/components/states";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { br, pct } from "@/lib/lines";
import { cn } from "@/lib/utils";

type Summary = {
  entries: number;
  pending: number;
  void: number;
  settled: number;
  wins: number;
  losses: number;
  hit_rate: number | null;
  model_prob: number | null;
  market_prob: number | null;
  avg_odd: number | null;
  profit: number | null;
  roi: number | null;
  p_value: number | null;
  clv: number | null;
  clv_entries: number;
};

type Calibration = {
  market: string;
  market_name: string;
  logged: number;
  settled: number;
  shift: number;
  fitted_at: string | null;
  v2_shift: number;
  v2_slope: number;
  v2_own: boolean;
  status: "small" | "calibrated" | "corrected";
  model_mean?: number;
  real_mean?: number;
  market_mean?: number;
  brier_model?: number;
  brier_market?: number;
};

const CAL_STATUS: Record<Calibration["status"], string> = {
  small: "amostra pequena",
  calibrated: "calibrado",
  corrected: "corrigido",
};

function CalibrationSection() {
  const query = useQuery({
    queryKey: ["entries", "journal-calibration"],
    queryFn: () => api<Calibration[]>("/api/entries/journal/calibration"),
    refetchInterval: 300_000,
  });
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-sm font-semibold">Calibração contínua</h2>
      <p className="text-muted-foreground text-xs leading-relaxed">
        Em cada jogo, a chance do modelo e a da casa sem margem em todas as linhas com preço ficam registradas; depois
        do jogo, o que aconteceu. Uma vez por dia, só com jogos passados, cada mercado recebe a correção v2: o{" "}
        <b>peso</b> diz quanto da discordância do modelo com a casa se confirmou (1 = toda, 0 = nada: aí vale a casa) e
        o <b>deslocamento</b> corrige a média. Com 300 ou mais previsões, o mercado tem peso próprio; com menos, usa o
        da família (cartões, escanteios, gols). Brier menor é melhor: o do modelo abaixo do da casa quer dizer que ele
        prevê melhor que ela.
      </p>
      {query.isPending && <Skeleton className="h-40 rounded-xl" />}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {query.data && (
        <div className="bg-card overflow-x-auto rounded-xl border">
          <table className="w-full min-w-[44rem] text-sm">
            <thead className="text-muted-foreground text-[11px]">
              <tr className="border-b text-left">
                <th className="px-3 py-2 font-medium">Mercado</th>
                <th className="px-3 py-2 font-medium">Previsões</th>
                <th className="px-3 py-2 font-medium">Modelo · real · casa</th>
                <th className="px-3 py-2 font-medium">Brier modelo × casa</th>
                <th className="px-3 py-2 font-medium">Peso · deslocamento</th>
                <th className="px-3 py-2 font-medium">Situação</th>
              </tr>
            </thead>
            <tbody>
              {query.data.map((c) => (
                <tr key={c.market} className="border-b last:border-0">
                  <td className="px-3 py-2">{c.market_name}</td>
                  <td className="px-3 py-2 tabular-nums">
                    {c.settled}
                    <span className="text-muted-foreground text-xs"> de {c.logged}</span>
                  </td>
                  <td className="px-3 py-2 tabular-nums">
                    {c.model_mean === undefined
                      ? "–"
                      : `${pct(c.model_mean)} · ${pct(c.real_mean ?? 0)} · ${pct(c.market_mean ?? 0)}`}
                  </td>
                  <td className="px-3 py-2 tabular-nums">
                    {c.brier_model === undefined ? "–" : `${br(c.brier_model, 3)} × ${br(c.brier_market ?? 0, 3)}`}
                  </td>
                  <td className="px-3 py-2 tabular-nums">
                    {c.v2_slope === 1 && c.v2_shift === 0 ? (
                      "–"
                    ) : (
                      <>
                        {br(c.v2_slope, 2)} · {c.v2_shift ? br(c.v2_shift, 2) : "0"}
                        <span className="text-muted-foreground text-xs">{c.v2_own ? " próprio" : " da família"}</span>
                      </>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <span
                      className={cn(
                        "rounded-full border px-2 py-0.5 text-xs",
                        c.status === "corrected" ? "border-primary text-primary" : "text-muted-foreground",
                      )}
                    >
                      {CAL_STATUS[c.status]}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

type Evaluation = {
  total: Summary;
  by_reference: (Summary & { key: string; label: string })[];
  rejected: { market: string; market_name: string; reason: string }[];
  markets: (Summary & { market: string; market_name: string })[];
  calibrating: { market: string; market_name: string; reason: string }[];
  in_study: { market: string; market_name: string }[];
};

const ABOUT = (
  <>
    Em cada jogo, o candidato de valor de cada mercado (o lado em que o modelo passa da casa sem margem por +5 pontos,
    com odd de 1,40 a 5,00, na Pinnacle quando ela tem o mercado) vira uma entrada simulada de 1 unidade. A decisão é
    congelada até 70 minutos antes do apito, na foto de odds antecipada, e a liquidação segue a regra da casa (90
    minutos). O CLV compara a odd tomada com a da foto de 1 hora antes, na mesma casa e linha.
    <br />
    <br />
    Desde 30/11/2026: a chance do modelo passa pela calibração v2 (encolhida na direção da casa quando a discordância
    não se confirma), os mercados de gols ficam de fora (modelo reprovado) e entra no máximo uma entrada por família por
    jogo (cartões do mandante, do visitante e handicap de cartões andam juntos).
    <br />
    <br />É descritivo: fora da banca, do Agente de Risco e do N. Serve para aprender onde o modelo erra. Escolher
    depois só o mercado que deu certo é uma hipótese nova, que exige pré-registro e jogos novos.
  </>
);

const signed = (x: number) => `${x >= 0 ? "+" : "−"}${br(Math.abs(x) * 100, 1)}%`;

function Row({ s, name }: { s: Summary; name: string }) {
  const beat = s.hit_rate !== null && s.market_prob !== null ? s.hit_rate - s.market_prob : null;
  return (
    <div className="bg-card grid grid-cols-2 gap-x-3 gap-y-1 rounded-xl border p-3 text-sm lg:grid-cols-[minmax(0,1.4fr)_6rem_9rem_9rem_6rem_6rem_5rem] lg:items-center">
      <span className="col-span-2 font-medium lg:col-span-1">{name}</span>
      <span className="tabular-nums">
        <span className="text-muted-foreground text-[11px] lg:hidden">Entradas </span>
        {s.settled}
        <span className="text-muted-foreground text-xs">
          {" "}
          de {s.entries}
          {s.pending ? ` · ${s.pending} no aguardo` : ""}
        </span>
      </span>
      <span className="tabular-nums">
        <span className="text-muted-foreground text-[11px] lg:hidden">Acerto </span>
        {s.hit_rate === null ? "–" : pct(s.hit_rate)}
        <span className="text-muted-foreground text-xs">
          {s.model_prob !== null ? ` · modelo ${pct(s.model_prob)}` : ""}
        </span>
      </span>
      <span className="tabular-nums">
        <span className="text-muted-foreground text-[11px] lg:hidden">Casa sem margem </span>
        {s.market_prob === null ? "–" : pct(s.market_prob)}
        {beat !== null && (
          <span className={cn("text-xs", beat > 0 ? "text-primary" : "text-muted-foreground")}>
            {" "}
            ({beat >= 0 ? "+" : "−"}
            {br(Math.abs(beat) * 100, 1)} pts)
          </span>
        )}
      </span>
      <span className={cn("tabular-nums", s.roi !== null && s.roi > 0 && "text-primary")}>
        <span className="text-muted-foreground text-[11px] lg:hidden">ROI </span>
        {s.roi === null ? "–" : signed(s.roi)}
      </span>
      <span className="tabular-nums">
        <span className="text-muted-foreground text-[11px] lg:hidden">CLV </span>
        {s.clv === null ? "–" : signed(s.clv)}
        <span className="text-muted-foreground text-xs">{s.clv_entries ? ` (${s.clv_entries})` : ""}</span>
      </span>
      <span className="text-muted-foreground tabular-nums">
        <span className="text-[11px] lg:hidden">p </span>
        {s.p_value === null ? "–" : br(s.p_value, 2)}
      </span>
    </div>
  );
}

export default function Page() {
  const query = useQuery({
    queryKey: ["entries", "journal-evaluation"],
    queryFn: () => api<Evaluation>("/api/entries/journal/evaluation"),
    refetchInterval: 120_000,
  });
  const data = query.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        icon={ClipboardList}
        title="Diário pré-live"
        summary="Os candidatos de valor de cada mercado, simulados e avaliados jogo a jogo."
        about={ABOUT}
      />
      <Callout tone="honest" title="Aprendizado, não prova">
        Acertar mais que a casa em poucas entradas é comum por acaso. O que conta é a amostra grande, o CLV e a
        calibração: o acerto real perto da chance que a casa dava quer dizer que o modelo não sabe nada além dela.
      </Callout>
      {query.isPending && (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-14 rounded-xl" />
          ))}
        </div>
      )}
      {query.isError && <ErrorState message={query.error.message} onRetry={() => query.refetch()} />}
      {data && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-muted-foreground text-sm">
              {data.total.entries} entradas · {data.total.settled} liquidadas
              {data.total.profit !== null ? ` · ${data.total.profit >= 0 ? "+" : ""}${br(data.total.profit, 2)} u` : ""}
            </span>
            <Link
              href="/entradas?origem=journal&periodo=tudo"
              className="hover:bg-muted flex h-9 items-center rounded-lg border px-3 text-sm"
            >
              Ver as entradas
            </Link>
          </div>
          {data.markets.length === 0 ? (
            <EmptyState title="Nenhuma entrada ainda">
              As decisões são congeladas até 70 minutos antes do apito de cada jogo com preço; a tarefa roda a cada 15
              minutos.
            </EmptyState>
          ) : (
            <div className="flex flex-col gap-2">
              <div className="text-muted-foreground hidden grid-cols-[minmax(0,1.4fr)_6rem_9rem_9rem_6rem_6rem_5rem] gap-3 px-3 text-[11px] lg:grid">
                <span>Mercado</span>
                <span>Liquidadas</span>
                <span>Acerto real · modelo</span>
                <span>Casa sem margem</span>
                <span>ROI</span>
                <span>CLV</span>
                <span>p</span>
              </div>
              <Row s={data.total} name="Todos os mercados" />
              {data.by_reference.map((r) => (
                <Row key={r.key} s={r} name={r.label} />
              ))}
              {data.markets.map((m) => (
                <Row key={m.market} s={m} name={m.market_name} />
              ))}
            </div>
          )}
          <CalibrationSection />
          <section className="grid gap-3 md:grid-cols-2">
            <div className="bg-card flex flex-col gap-2 rounded-xl border p-4 md:col-span-2">
              <h2 className="text-sm font-semibold">Fora do diário: modelo reprovado</h2>
              <p className="text-muted-foreground text-xs">
                {data.rejected[0]?.reason ?? ""}. Seguem nas telas e no registro de previsões (a calibração continua
                medindo), sem entradas novas.
              </p>
              <p className="text-xs">{data.rejected.map((m) => m.market_name).join(" · ")}</p>
            </div>
            <div className="bg-card flex flex-col gap-2 rounded-xl border p-4">
              <h2 className="text-sm font-semibold">Fora do diário: em calibração</h2>
              <ul className="text-muted-foreground flex flex-col gap-1.5 text-xs">
                {data.calibrating.map((c) => (
                  <li key={c.market}>
                    <span className="text-foreground font-medium">{c.market_name}:</span> {c.reason}.
                  </li>
                ))}
              </ul>
            </div>
            <div className="bg-card flex flex-col gap-2 rounded-xl border p-4">
              <h2 className="text-sm font-semibold">Fora do diário: em estudo</h2>
              <p className="text-muted-foreground text-xs">
                Estes mercados já estão em estudos pré-registrados, com o total guardado até a regra de parada. Mostrar
                o resultado aqui revelaria o placar dos estudos antes da hora.
              </p>
              <p className="text-xs">{data.in_study.map((m) => m.market_name).join(" · ")}</p>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
