"use client";

import { useCallback, useState } from "react";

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

const KIND_LABEL: Record<string, string> = {
  shot_on: "Chute no gol",
  shot_off: "Chute para fora",
  corner: "Escanteio",
};

/**
 * Pressão por minuto (mandante para cima, visitante para baixo), com os lances do minuto: chute no gol (círculo
 * cheio), chute para fora (círculo vazado), escanteio (bandeirinha), gol (bola) e cartão (quadrado). Opções:
 * a linha da posse recente. Trecho sem fotos fica em cinza, sem barra (03/12/2026).
 */
/** Bandeirinha de escanteio (mastro e bandeira triangular), desenhada como caminho SVG do ECharts. */
const CORNER_FLAG = "path://M1,0 L3,0 L3,2 L14,6.5 L3,11 L3,24 L1,24 Z";

/** Minutos dentro de um trecho sem fotos (o índice ali seria só o acumulado repartido: não é mostrado). */
function gapMinutes(data: MatchLive) {
  const out = new Set<number>();
  for (const [a, b] of data.gaps ?? []) for (let m = a + 1; m < b; m++) out.add(m);
  return out;
}

/** Faixa cinza "sem dados" em cada trecho sem fotos (gráfico com eixo de minutos em valores). */
function gapAreas(data: MatchLive, c: ChartColors) {
  return {
    silent: true,
    itemStyle: { color: c.muted, opacity: 0.18 },
    label: { color: c.muted, formatter: "sem dados", position: "insideTop" as const, fontSize: 11 },
    data: (data.gaps ?? []).map(([a, b]) => [{ xAxis: a, name: "sem dados" }, { xAxis: b }]),
  };
}

export function PressureChart({ data }: { data: MatchLive }) {
  const [showPossession, setShowPossession] = useState(true);
  const build = useCallback(
    (c: ChartColors) => {
      const minutes = Array.from({ length: MAX_MINUTE }, (_, i) => i + 1);
      const hidden = gapMinutes(data);
      const byMinute = new Map(data.pressure.filter((p) => !hidden.has(p.minute)).map((p) => [p.minute, p]));
      const peaks = new Set(data.peaks.map(([m, side]) => `${m}:${side}`));
      const marks = data.events.filter((e) => e.type === "Goal" || e.type === "Card");
      const value = (m: number, side: "home" | "away") => {
        const p = byMinute.get(m);
        if (!p) return 0;
        return side === "home" ? p.home : -p.away;
      };
      const barItem = (m: number, side: "home" | "away") => ({
        value: value(m, side),
        itemStyle: peaks.has(`${m}:${side}`)
          ? { color: side === "home" ? c.home : c.away, borderColor: c.foreground, borderWidth: 1 }
          : { color: side === "home" ? c.home : c.away, opacity: 0.8 },
      });
      const pressureSeries = (["home", "away"] as const).map((side) => ({
        name: side === "home" ? data.home : data.away,
        type: "bar",
        stack: "p",
        barCategoryGap: "12%",
        data: minutes.map((m) => barItem(m, side)),
      }));
      const actionSeries = (["shot_on", "shot_off", "corner"] as const).map((kind) => ({
        name: KIND_LABEL[kind],
        type: "scatter",
        z: 5,
        // Escanteio: bandeirinha (mastro + bandeira), maior que as bolinhas de chute para não se perder entre elas.
        symbol: kind === "corner" ? CORNER_FLAG : "circle",
        symbolSize: kind === "shot_on" ? 9 : kind === "shot_off" ? 7 : [15, 20],
        symbolKeepAspect: true,
        data: data.actions
          .filter((a) => a.kind === kind && !a.after_gap) // somados de um trecho sem fotos: não foram naquele minuto
          .map((a) => ({
            value: [a.minute - 1, (a.side === "home" ? 1 : -1) * (kind === "corner" ? 92 : 104)],
            itemStyle:
              kind === "shot_off"
                ? { color: "transparent", borderColor: a.side === "home" ? c.home : c.away, borderWidth: 1.5 }
                : { color: a.side === "home" ? c.home : c.away, borderColor: c.card, borderWidth: 1 },
          })),
      }));
      const eventSeries = {
        name: "Gols e cartões",
        type: "scatter",
        z: 6,
        data: marks.map((e) =>
          e.type === "Goal"
            ? {
                // Gol: uma bola no minuto, acima (mandante) ou abaixo (visitante) das barras.
                value: [e.minute - 1, e.side === "home" ? 114 : -114],
                symbolSize: 0,
                label: { show: true, formatter: "⚽", fontSize: 15, position: "inside" },
              }
            : {
                value: [e.minute - 1, e.side === "home" ? 114 : -114],
                symbol: "rect",
                symbolSize: [7, 10],
                itemStyle: {
                  color: e.detail.includes("Red") ? c.down : c.warning,
                  borderColor: c.card,
                  borderWidth: 1,
                },
              },
        ),
      };
      const goalLines = marks
        .filter((e) => e.type === "Goal")
        .map((e) => ({ xAxis: e.minute - 1, lineStyle: { color: e.side === "home" ? c.home : c.away } }));
      // Trechos sem fotos: barras cinza de cima a baixo nos minutos do buraco (a markArea saía deslocada no eixo de
      // categorias com barras empilhadas). O rótulo "sem dados" vai no minuto do meio de cada trecho.
      const middles = new Set((data.gaps ?? []).map(([a, b]) => Math.round((a + b) / 2)));
      const gapSeries = [120, -120].map((edge) => ({
        name: "Sem dados",
        type: "bar",
        stack: "gap",
        barGap: "-100%",
        barCategoryGap: "12%",
        silent: true,
        z: 1,
        itemStyle: { color: c.muted, opacity: 0.16 },
        data: minutes.map((m) =>
          hidden.has(m)
            ? edge > 0 && middles.has(m)
              ? {
                  value: edge,
                  label: {
                    show: true,
                    position: "insideTop",
                    formatter: "sem dados",
                    color: c.foreground,
                    fontSize: 11,
                  },
                }
              : edge
            : null,
        ),
      }));
      const possessionByMinute = new Map(data.possession_recent);
      const possessionSeries = {
        name: "Posse recente",
        type: "line",
        z: 4,
        symbol: "none",
        connectNulls: false,
        lineStyle: { color: c.muted, width: 1.5, type: "dashed" },
        // 50% fica no zero; 100% do mandante no topo, 100% do visitante embaixo.
        // A linha segue o último valor conhecido entre fotos, mas para no trecho sem dados (não inventa a reta).
        data: (() => {
          let last: number | null = null;
          return minutes.map((m) => {
            if (hidden.has(m)) return (last = null);
            if (possessionByMinute.has(m)) last = (possessionByMinute.get(m)! - 50) * 2;
            return last;
          });
        })(),
      };
      return {
        grid: { left: 40, right: 16, top: 16, bottom: 36 },
        tooltip: {
          trigger: "axis",
          backgroundColor: c.card,
          borderColor: c.border,
          textStyle: { color: c.foreground },
          formatter: (items: { axisValue: string }[]) => {
            const minute = Number(items[0]?.axisValue);
            const p = byMinute.get(minute);
            const lines = [`<b>${minute}'</b>`];
            if (p) lines.push(`Pressão: ${data.home} ${p.home.toFixed(0)} · ${data.away} ${p.away.toFixed(0)}`);
            const pos = possessionByMinute.get(minute);
            if (pos !== undefined)
              lines.push(`Posse recente: ${data.home} ${pos.toFixed(0)}% · ${data.away} ${(100 - pos).toFixed(0)}%`);
            for (const a of data.actions.filter((x) => x.minute === minute)) {
              const team = a.side === "home" ? data.home : data.away;
              const who = a.who.length ? ` · ${a.who.join(", ")}` : "";
              lines.push(`${KIND_LABEL[a.kind]}${a.count > 1 ? ` ×${a.count}` : ""} · ${team}${who}`);
            }
            for (const e of marks.filter((m) => m.minute === minute))
              lines.push(
                `${eventLabel(e)} · ${e.side === "home" ? data.home : data.away}${e.player ? ` · ${e.player}` : ""}`,
              );
            if (peaks.has(`${minute}:home`) || peaks.has(`${minute}:away`)) lines.push("Pico de intensidade");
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
          min: -120,
          max: 120,
          interval: 40,
          axisLabel: { color: c.muted, formatter: (v: number) => (Math.abs(v) <= 100 ? String(Math.abs(v)) : "") },
          splitLine: { lineStyle: { color: c.border } },
        },
        series: [
          {
            ...pressureSeries[0],
            markLine: {
              silent: true,
              symbol: "none",
              label: { color: c.muted, formatter: "intervalo" },
              lineStyle: { color: c.muted, type: "dashed" },
              data: [
                { xAxis: 44 },
                // Linha fina no minuto de cada gol, na cor de quem marcou.
                ...goalLines.map((g) => ({
                  ...g,
                  label: { show: false },
                  lineStyle: { ...g.lineStyle, type: "solid", opacity: 0.5 },
                })),
              ],
            },
          },
          pressureSeries[1],
          ...(hidden.size ? gapSeries : []),
          ...actionSeries,
          eventSeries,
          ...(showPossession ? [possessionSeries] : []),
        ],
      };
    },
    [data, showPossession],
  );
  return (
    <div className="flex flex-col gap-2">
      <label className="text-muted-foreground flex w-fit cursor-pointer items-center gap-1.5 text-xs">
        <input
          type="checkbox"
          checked={showPossession}
          onChange={(e) => setShowPossession(e.target.checked)}
          className="size-3.5"
        />
        Mostrar a posse recente (linha tracejada)
      </label>
      <EChart
        build={build}
        height={300}
        label={`Pressão por minuto: ${data.home} para cima, ${data.away} para baixo`}
      />
      <ChartGuide>
        <p>
          Cada barra é um minuto: para cima, a pressão de <strong>{data.home}</strong>; para baixo, a de{" "}
          <strong>{data.away}</strong>. Barra com contorno é um <strong>pico de intensidade</strong>: o time ficou bem
          acima do próprio nível neste jogo.
        </p>
        <p>
          Nas bordas: círculo cheio é chute no gol, círculo vazado é chute para fora (ou bloqueado), bandeirinha é
          escanteio; mais longe do centro, a bola ⚽ é gol (com uma linha fina no minuto) e o quadrado é cartão. Passe o
          mouse para ver quem chutou.
        </p>
        <p>
          A linha tracejada é a <strong>posse recente</strong> (últimos ~5 minutos): acima do zero, a bola está mais com{" "}
          {data.home}; abaixo, com {data.away}. Ela mostra território, não chance: um time pode ter a bola sem chutar.
        </p>
        <p>
          A pressão soma finalizações (no gol e dentro da área valem mais), escanteios e <Term id="xg">xG</Term> dos
          últimos 10 minutos, com peso maior para o que aconteceu agora. Os pesos são uma hipótese em teste (protocolos
          v1 e v2): a pressão ainda não provou que prevê o próximo gol. O chute do próprio gol também entra na barra
          daquele minuto.
        </p>
        <p>
          Faixa cinza &quot;sem dados&quot;: trecho em que a coleta ficou sem fotos (ex.: o computador desligou). Ali
          não há barra, porque o índice seria só o acumulado repartido pelos minutos, e esses trechos não entram nos
          estudos.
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
        { name: data.home, key: "home", color: c.home },
        { name: "Empate", key: "draw", color: c.muted },
        { name: data.away, key: "away", color: c.away },
        { name: "Mais de 2,5", key: "over_2_5", color: c.primary },
      ].map((s) => ({
        name: s.name,
        type: "line",
        step: "end",
        showSymbol: data.probabilities.length < 30,
        lineStyle: { color: s.color, width: 2, type: s.key === "over_2_5" ? "dashed" : "solid" },
        itemStyle: { color: s.color },
        data: data.probabilities.map((p) => [p.minute, p[s.key as "home" | "draw" | "away" | "over_2_5"]]),
        ...(s.key === "home" ? { markArea: gapAreas(data, c) } : {}),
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
