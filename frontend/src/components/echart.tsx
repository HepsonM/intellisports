"use client";

import { BarChart, LineChart, ScatterChart } from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import type { EChartsCoreOption } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef, useState } from "react";

import { usePrefs } from "@/lib/stores";

// Só os módulos usados, para não carregar o ECharts inteiro.
echarts.use([
  LineChart,
  ScatterChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  DataZoomComponent,
  CanvasRenderer,
]);

export type ChartColors = {
  foreground: string;
  muted: string;
  border: string;
  primary: string;
  up: string;
  down: string;
  home: string;
  away: string;
  warning: string;
  card: string;
};

function readColors(): ChartColors {
  const style = getComputedStyle(document.documentElement);
  const get = (name: string) => style.getPropertyValue(name).trim();
  return {
    foreground: get("--foreground"),
    muted: get("--muted-foreground"),
    border: get("--border"),
    primary: get("--primary"),
    up: get("--up"),
    down: get("--down"),
    home: get("--home"),
    away: get("--away"),
    warning: get("--warning"),
    card: get("--popover"),
  };
}

/** Gráfico ECharts que segue o tema (claro, escuro, daltonismo) e o tamanho do contêiner. */
export function EChart({
  build,
  height = 280,
  label,
}: {
  build: (colors: ChartColors) => EChartsCoreOption;
  height?: number;
  label: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const { theme, colorblind } = usePrefs();
  const [colors, setColors] = useState<ChartColors | null>(null);

  // As variáveis CSS mudam com o tema: relê depois que a classe do <html> é aplicada.
  useEffect(() => {
    const frame = requestAnimationFrame(() => setColors(readColors()));
    return () => cancelAnimationFrame(frame);
  }, [theme, colorblind]);

  // O gráfico é criado uma vez e só destruído ao sair da tela. Antes, era recriado a cada atualização (30 s):
  // piscava, perdia o tooltip aberto e não tinha transição.
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  // Dados novos: atualiza no lugar, com transição curta (nenhuma para quem pede menos movimento no sistema).
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !colors) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    chart.setOption(
      {
        textStyle: { fontFamily: "var(--font-inter), sans-serif", color: colors.foreground },
        animation: !reduced,
        animationDuration: 300,
        animationDurationUpdate: 300,
        animationEasingUpdate: "cubicOut",
        ...build(colors),
      },
      { replaceMerge: ["series"] },
    );
  }, [build, colors]);

  return <div ref={ref} role="img" aria-label={label} style={{ height, width: "100%" }} />;
}
