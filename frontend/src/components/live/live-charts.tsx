"use client";

import { useCallback } from "react";

import { ChartGuide } from "@/components/chart-guide";
import { type ChartColors, EChart } from "@/components/echart";
import { Term } from "@/components/term";
import { formatPct } from "@/lib/api";
import type { MatchLive } from "@/lib/types";

const MAX_MINUTE = 95;

function eventLabel(e: MatchLive["events"][number]) {
  if (e.type === "Goal")
    return e.detail === "Own Goal" ? "Gol contra" : e.detail === "Penalty" ? "Gol de pênalti" : "Gol";
  if (e.type === "Card") return e.detail.includes("Red") ? "Vermelho" : "Amarelo";
  return e.type;
}

/** Pressão por minuto: mandante para cima, visitante para baixo; gols e cartões marcados no minuto exato. */
export function PressureChart({ data }: { data: MatchLive }) {
  const build = useCallback(
    (c: ChartColors) => {
      const minutes = Array.from({ length: MAX_MINUTE }, (_, i) => i + 1);
      const byMinute = new Map(data.pressure.map((p) => [p.minute, p]));
      const marks = data.events.filter((e) => e.type === "Goal" || e.type === "Card");
      const symbol = (e: MatchLive["events"][number]) => (e.type === "Goal" ? "circle" : "rect");
      const color = (e: MatchLive["events"][number]) =>
        e.type === "Goal" ? c.foreground : e.detail.includes("Red") ? c.down : "#e0b000";
      return {
        grid: { left: 40, right: 16, top: 24, bottom: 40 },
        tooltip: {
          trigger: "axis",
          backgroundColor: c.card,
          borderColor: c.border,
          textStyle: { color: c.foreground },
          formatter: (items: { axisValue: string; seriesName: string; value: number | [number, number] }[]) => {
            const minute = Number(items[0]?.axisValue);
            const p = byMinute.get(minute);
            const lines = [`${minute}'`];
            if (p) lines.push(`${data.home}: ${p.home.toFixed(0)}`, `${data.away}: ${p.away.toFixed(0)}`);
            for (const e of marks.filter((m) => m.minute === minute))
              lines.push(
                `${eventLabel(e)} · ${e.side === "home" ? data.home : data.away}${e.player ? ` · ${e.player}` : ""}`,
              );
            return lines.join("<br/>");
          },
        },
        xAxis: {
          type: "category",
          data: minutes,
          axisLabel: { color: c.muted, interval: 14 },
          axisLine: { lineStyle: { color: c.border } },
        },
        yAxis: {
          type: "value",
          min: -110,
          max: 110,
          axisLabel: { color: c.muted, formatter: (v: number) => String(Math.abs(v)) },
          splitLine: { lineStyle: { color: c.border } },
        },
        series: [
          {
            name: data.home,
            type: "bar",
            stack: "p",
            barCategoryGap: "10%",
            itemStyle: { color: c.up },
            data: minutes.map((m) => byMinute.get(m)?.home ?? 0),
            markLine: {
              silent: true,
              symbol: "none",
              label: { color: c.muted, formatter: "intervalo" },
              lineStyle: { color: c.muted, type: "dashed" },
              data: [{ xAxis: 44 }],
            },
          },
          {
            name: data.away,
            type: "bar",
            stack: "p",
            itemStyle: { color: c.down },
            data: minutes.map((m) => -(byMinute.get(m)?.away ?? 0)),
          },
          {
            name: "Eventos",
            type: "scatter",
            symbolSize: 11,
            data: marks.map((e) => ({
              value: [e.minute - 1, e.side === "home" ? 100 : -100],
              symbol: symbol(e),
              itemStyle: { color: color(e), borderColor: c.card, borderWidth: 1 },
            })),
          },
        ],
      };
    },
    [data],
  );
  return (
    <div className="flex flex-col gap-2">
      <EChart
        build={build}
        height={260}
        label={`Pressão por minuto: ${data.home} para cima, ${data.away} para baixo`}
      />
      <ChartGuide>
        <p>
          Cada barra é um minuto. A barra verde, para cima, é a pressão de <strong>{data.home}</strong>; a vermelha,
          para baixo, a de <strong>{data.away}</strong>. Círculo é gol; quadrado amarelo ou vermelho, cartão. A linha
          tracejada marca o intervalo.
        </p>
        <p>
          A pressão soma finalizações (no gol e dentro da área valem mais), escanteios e <Term id="xg">xG</Term> dos
          últimos 10 minutos, com peso maior para o que aconteceu agora (meia-vida de 5 minutos). Pressão sustentada em
          bloco pesa mais que um lance isolado.
        </p>
        <p>
          Os pesos são uma hipótese ainda não testada: a pressão ainda não provou que prevê o próximo gol. No plano
          grátis da fonte, as estatísticas chegam a cada ~2 minutos e com alguns minutos de atraso.
        </p>
      </ChartGuide>
    </div>
  );
}

/** Probabilidades do modelo ao vivo (Poisson com tempo restante) a cada foto. */
export function ProbabilityChart({ data }: { data: MatchLive }) {
  const build = useCallback(
    (c: ChartColors) => ({
      grid: { left: 48, right: 16, top: 32, bottom: 40 },
      legend: { top: 0, textStyle: { color: c.muted } },
      tooltip: {
        trigger: "axis",
        backgroundColor: c.card,
        borderColor: c.border,
        textStyle: { color: c.foreground },
        valueFormatter: (v: number) => formatPct(v),
      },
      xAxis: {
        type: "value",
        min: 0,
        max: MAX_MINUTE,
        axisLabel: { color: c.muted, formatter: (v: number) => `${v}'` },
        splitLine: { show: false },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 1,
        axisLabel: { color: c.muted, formatter: (v: number) => formatPct(v, 0) },
        splitLine: { lineStyle: { color: c.border } },
      },
      series: [
        { name: data.home, key: "home", color: c.up },
        { name: "Empate", key: "draw", color: c.muted },
        { name: data.away, key: "away", color: c.down },
        { name: "Mais de 2,5", key: "over_2_5", color: c.primary },
      ].map((s) => ({
        name: s.name,
        type: "line",
        step: "end",
        showSymbol: data.probabilities.length < 30,
        lineStyle: { color: s.color, width: 2, type: s.key === "over_2_5" ? "dashed" : "solid" },
        itemStyle: { color: s.color },
        data: data.probabilities.map((p) => [p.minute, p[s.key as "home" | "draw" | "away" | "over_2_5"]]),
      })),
    }),
    [data],
  );
  return (
    <div className="flex flex-col gap-2">
      <EChart build={build} height={240} label="Probabilidades do modelo ao vivo ao longo do jogo" />
      <ChartGuide>
        <p>
          Antes do apito, a força de cada time vem das odds do mercado sem margem ({data.lambdas_source}: média de{" "}
          {data.lambdas[0].toFixed(2).replace(".", ",")} gols para {data.home} e{" "}
          {data.lambdas[1].toFixed(2).replace(".", ",")} para {data.away}). Durante o jogo, o modelo só usa o placar, o
          relógio e as expulsões até aquele minuto: os gols que faltam diminuem com o tempo restante.
        </p>
        <p>
          É como o mercado &quot;deveria&quot; andar com o placar e o tempo. A pressão não entra no cálculo, e o modelo
          não gera apostas ao vivo nesta fase.
        </p>
      </ChartGuide>
    </div>
  );
}
