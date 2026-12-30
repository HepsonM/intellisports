"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { RuleVisual } from "@/components/live/rule-visual";
import { Callout } from "@/components/patterns/callout";
import { SampleBadge } from "@/components/patterns/sample-badge";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, formatDateTime, formatPct } from "@/lib/api";
import type { AlertRuleConfig, AlertRules, PreliveRuleConfig } from "@/lib/types";

const fmt = (v: number | null, digits = 1) =>
  v === null ? "–" : v.toLocaleString("pt-BR", { maximumFractionDigits: digits });

// --- Regras de alerta ----------------------------------------------------------------------------------------------

const SCORE_STATES: Record<AlertRuleConfig["score_state"], string> = {
  any: "Qualquer placar",
  level: "Empate",
  home_ahead: "Mandante vencendo",
  away_ahead: "Visitante vencendo",
  not_level: "Alguém vencendo",
};
const PRESSURE_SIDES: Record<AlertRuleConfig["pressure_side"], string> = {
  either: "Qualquer time",
  home: "Mandante",
  away: "Visitante",
  losing: "Quem está perdendo",
  favorite: "O favorito (odds pré-jogo)",
  none: "Sem condição de pressão",
};
const TARGETS: Record<AlertRuleConfig["target"], string> = {
  next_goal_side: "Próximo gol do time em foco",
  over_main: "Mais gols na linha principal",
  next_corner_side: "Próximo escanteio do time em foco",
  corners_over_main: "Mais escanteios na linha asiática",
  cards_over_main: "Mais cartões na linha",
  goals_limit_ft: "Over limite: mais um gol até o fim",
  goals_limit_ht: "Over limite HT: mais um gol até o intervalo",
  corners_limit_ft: "Escanteio limite: mais um até o fim",
  corners_limit_ht: "Escanteio limite HT: mais um até o intervalo",
  corners_asian_next: "Cantos asiáticos: total + 1 até o fim",
  corners_asian_ht: "Cantos asiáticos HT: total + 1 até o intervalo",
  corners_asian_main: "Cantos asiáticos: linha da casa até o fim",
  corners_asian_main_ht: "Cantos asiáticos HT: linha da casa até o intervalo",
  corner_race: "Corrida aos N escanteios (time em foco)",
  pre_over25: "Mais de 2,5 gols (pré-jogo)",
  pre_under25: "Menos de 2,5 gols (pré-jogo)",
  pre_home: "Vitória do mandante (pré-jogo)",
  pre_away: "Vitória do visitante (pré-jogo)",
};

function preliveSummary(c: Partial<PreliveRuleConfig>) {
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  const parts = ["antes do apito"];
  if (c.min_over25) parts.push(`+2,5 em ${pct(c.min_over25)}+`);
  if (c.max_over25 !== undefined && c.max_over25 < 1) parts.push(`+2,5 em até ${pct(c.max_over25)}`);
  if (c.min_over15) parts.push(`+1,5 em ${pct(c.min_over15)}+`);
  if (c.min_btts) parts.push(`ambos marcam em ${pct(c.min_btts)}+`);
  if (c.min_home_win) parts.push(`mandante vence em casa ${pct(c.min_home_win)}+`);
  if (c.min_away_win) parts.push(`visitante vence fora ${pct(c.min_away_win)}+`);
  if (c.min_edge !== null && c.min_edge !== undefined) parts.push(`frequência ${pct(c.min_edge)} acima do mercado`);
  if (c.odd_min && c.odd_min > 1.01) parts.push(`odd ≥ ${c.odd_min}`);
  if (c.odd_max && c.odd_max < 100) parts.push(`odd ≤ ${c.odd_max}`);
  return parts.join(" · ");
}

const PRELIVE_TARGETS = ["pre_over25", "pre_under25", "pre_home", "pre_away"] as const;

function PreliveRuleForm({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [c, setC] = useState<PreliveRuleConfig>({
    kind: "prelive",
    leagues: [],
    target: "pre_over25",
    min_games: 16,
    min_over25: 0.7,
    max_over25: 1,
    min_over15: 0,
    min_btts: 0,
    min_home_win: 0,
    min_away_win: 0,
    min_edge: null,
    odd_min: 1.5,
    odd_max: 2.5,
  });
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => api("/api/live/rules", { method: "POST", body: { name, hypothesis, config: c } }),
    onSuccess: () => {
      toast.success("Regra registrada", { description: `${name} · soma 1 no N de tentativas.` });
      onDone();
    },
    onError: (e) => setError(e.message),
  });
  const set = <K extends keyof PreliveRuleConfig>(key: K, value: PreliveRuleConfig[K]) => setC({ ...c, [key]: value });
  const pctField = (
    key: "min_over25" | "max_over25" | "min_over15" | "min_btts" | "min_home_win" | "min_away_win",
    label: string,
    help: string,
  ) => <NumberField label={label} value={Math.round(c[key] * 100)} onChange={(v) => set(key, v / 100)} help={help} />;
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        create.mutate();
      }}
    >
      <p className="text-muted-foreground text-sm">
        Regra pré-live: avaliada uma vez por jogo, cerca de 1 hora antes do apito, quando as odds pré-jogo são gravadas.
        As frequências vêm dos últimos 10 jogos em casa do mandante e 10 fora do visitante (a tabela de Frequências).
        Também é <Term id="pre-registro">pré-registro</Term> e soma 1 no <Term id="n-tentativas">N</Term>.
      </p>
      <label className="flex flex-col gap-1 text-sm">
        Nome
        <input
          required
          minLength={3}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="bg-background min-h-11 rounded-lg border px-3"
          placeholder="Ex.: Mais de 2,5 entre times de muitos gols"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Hipótese
        <textarea
          required
          minLength={10}
          value={hypothesis}
          onChange={(e) => setHypothesis(e.target.value)}
          className="bg-background min-h-16 rounded-lg border px-3 py-2"
          placeholder="Ex.: Quando os dois times têm muitos gols nos últimos jogos, o mercado subestima o mais de 2,5."
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm">
          Mercado
          <select
            value={c.target}
            onChange={(e) => set("target", e.target.value as PreliveRuleConfig["target"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {PRELIVE_TARGETS.map((t) => (
              <option key={t} value={t}>
                {TARGETS[t]}
              </option>
            ))}
          </select>
        </label>
        <NumberField
          label="Mín. jogos na amostra (8–20)"
          value={c.min_games}
          onChange={(v) => set("min_games", v)}
          help="Somando os dois times. Menos jogos: frequência mais incerta."
        />
        {pctField("min_over25", "Mín. % de jogos com +2,5", "0 = não exige.")}
        {pctField("max_over25", "Máx. % de jogos com +2,5", "100 = não exige. Use para regras de menos gols.")}
        {pctField("min_over15", "Mín. % de jogos com +1,5", "0 = não exige.")}
        {pctField("min_btts", "Mín. % de ambos marcam", "0 = não exige.")}
        {pctField("min_home_win", "Mín. % de vitórias do mandante em casa", "0 = não exige.")}
        {pctField("min_away_win", "Mín. % de vitórias do visitante fora", "0 = não exige.")}
        <label className="flex flex-col gap-1 text-sm">
          Vantagem mínima sobre o mercado (pontos %)
          <input
            type="number"
            value={c.min_edge === null ? "" : Math.round(c.min_edge * 100)}
            placeholder="sem exigência"
            onChange={(e) => set("min_edge", e.target.value === "" ? null : Number(e.target.value) / 100)}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">
            Frequência do mercado escolhido menos a chance do mercado sem a <Term id="margem">margem</Term>.
          </span>
        </label>
        <NumberField
          label="Odd mínima"
          value={c.odd_min}
          onChange={(v) => set("odd_min", v)}
          help="Odd média das casas."
        />
        <NumberField
          label="Odd máxima"
          value={c.odd_max}
          onChange={(v) => set("odd_max", v)}
          help="Odd média das casas."
        />
      </div>
      <Callout tone="honest" title="Prévia da regra">
        {name ? `"${name}": ` : ""}
        {preliveSummary(c)}. Mede no mercado: {TARGETS[c.target].toLowerCase()}, à odd média das casas ~1 h antes do
        apito. Registrar soma 1 no N e não pode ser editada.
      </Callout>
      {error && (
        <p role="alert" className="text-down text-sm">
          {error}
        </p>
      )}
      <div>
        <Button type="submit" className="h-11" disabled={create.isPending}>
          Registrar regra pré-live (soma 1 no N)
        </Button>
      </div>
    </form>
  );
}
const FAMILIES = ["Todas", "Hack", "Hack+P", "Hack+PC", "Solto", "Canto Relâmpago", "Outras"] as const;

/** Família da regra pelo nome (os apelidos de 18/12/2026). */
function familyOf(name: string): (typeof FAMILIES)[number] {
  if (name.startsWith("Hack+PC ")) return "Hack+PC";
  if (name.startsWith("Hack+P ")) return "Hack+P";
  if (name.startsWith("Hack ")) return "Hack";
  if (name.startsWith("Solto ")) return "Solto";
  if (name.startsWith("Canto Relâmpago")) return "Canto Relâmpago";
  return "Outras";
}

const RED_CARDS: Record<AlertRuleConfig["red_card"], string> = {
  any: "Tanto faz",
  opponent_down: "Adversário com um a menos",
  no_red: "Ninguém expulso",
  focus_not_down: "Time em foco sem um a menos",
};

function NumberField({
  label,
  value,
  onChange,
  help,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  help: string;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      {label}
      <input
        type="number"
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
      />
      <span className="text-muted-foreground text-xs">{help}</span>
    </label>
  );
}

/** A regra em uma frase, em português, para conferir antes de registrar. */
function liveSummary(c: AlertRuleConfig, name: string) {
  const parts: string[] = [];
  parts.push(`${name ? `"${name}": a` : "A"}visa entre os minutos ${c.minute_from} e ${c.minute_to}`);
  if (c.score_state !== "any") parts.push(`com ${SCORE_STATES[c.score_state].toLowerCase()}`);
  if (c.max_goal_diff !== null) parts.push(`com até ${c.max_goal_diff} gol(s) de diferença`);
  if (c.pressure_side !== "none")
    parts.push(
      `quando ${PRESSURE_SIDES[c.pressure_side].toLowerCase()} tem pressão de ${c.pressure_min}+ por ${c.pressure_minutes} min`,
    );
  const signals: string[] = [];
  if (c.min_shots_on_10) signals.push(`${c.min_shots_on_10}+ chutes no gol`);
  if (c.min_shots_10) signals.push(`${c.min_shots_10}+ chutes`);
  if (c.min_corners_10) signals.push(`${c.min_corners_10}+ escanteios`);
  if (c.min_xg_10) signals.push(`xG ${c.min_xg_10.toLocaleString("pt-BR")}+`);
  if (signals.length) parts.push(`e ${signals.join(", ")} nos últimos 10 min`);
  if (c.min_possession_5) parts.push(`e ${c.min_possession_5}%+ de posse nos últimos 5 min`);
  if (c.min_shots_on_total) parts.push(`e ${c.min_shots_on_total}+ chutes no gol no jogo`);
  if (c.min_possession_total) parts.push(`e ${c.min_possession_total}%+ de posse no jogo`);
  if (c.max_possession_total != null) parts.push(`e no máximo ${c.max_possession_total}% de posse no jogo`);
  if (c.focus_not_favorite) parts.push("e não é o favorito pelas odds pré-jogo");
  if (c.min_appm_10) parts.push(`e APPM próprio ${c.min_appm_10.toLocaleString("pt-BR")}+ nos últimos 10 min`);
  if (c.min_appm_total) parts.push(`e APPM próprio ${c.min_appm_total.toLocaleString("pt-BR")}+ no jogo`);
  if (c.min_cg_total) parts.push(`e CG ${c.min_cg_total}+ no jogo`);
  if (c.min_corners_5) parts.push(`e ${c.min_corners_5}+ escanteios do time em foco nos últimos 5 min`);
  if (c.min_shots_5) parts.push(`e ${c.min_shots_5}+ chutes do time em foco nos últimos 5 min`);
  if (c.min_activity_10) parts.push(`e ${c.min_activity_10}+ chute ou escanteio do time em foco nos últimos 10 min`);
  if (c.focus_score === "level_or_behind_1") parts.push("e time em foco empatando ou perdendo por 1");
  if (c.focus_score === "level_or_behind") parts.push("e time em foco empatando ou perdendo");
  if (c.focus_score === "behind") parts.push("e time em foco perdendo");
  if (c.focus_score === "ahead") parts.push("e time em foco ganhando");
  if (c.min_peak_pressure_ht) parts.push(`e pico de pressão ${c.min_peak_pressure_ht}+ no 1º tempo`);
  if (c.min_corner_lead_ht) parts.push(`e ${c.min_corner_lead_ht}+ escanteios a mais que o adversário no intervalo`);
  if (c.recent_shots_on_or || c.recent_appm_or)
    parts.push(
      `e ${[
        c.recent_shots_on_or ? `${c.recent_shots_on_or}+ chutes no gol` : "",
        c.recent_appm_or ? `APPM próprio ${c.recent_appm_or.toLocaleString("pt-BR")}+` : "",
      ]
        .filter(Boolean)
        .join(" ou ")} nos últimos 10 min`,
    );
  if (c.min_shot_rate_total)
    parts.push(`e APPM v2 (chutes + chutes no gol) ${c.min_shot_rate_total.toLocaleString("pt-BR")}+ no jogo`);
  if (c.no_goal_from != null)
    parts.push(`e sem gol entre ${c.no_goal_from}' e ${c.no_goal_to ?? 90}' (se sair, aborta)`);
  if (c.scenarios?.length)
    parts.push(
      `num destes placares: ${c.scenarios
        .map((s) =>
          s === "level"
            ? "empate"
            : s === "favorite_behind_by_1"
              ? "favorito perdendo por 1"
              : "time da frente (por 1) com expulsão",
        )
        .join(", ")}`,
    );
  if (c.min_total_corners || c.max_total_corners !== null)
    parts.push(
      `com ${c.min_total_corners}${c.max_total_corners !== null ? ` a ${c.max_total_corners}` : "+"} escanteios no jogo`,
    );
  if (c.min_fouls_10) parts.push(`com ${c.min_fouls_10}+ faltas em 10 min`);
  if (c.red_card !== "any") parts.push(RED_CARDS[c.red_card].toLowerCase());
  if (c.require_strong_pressure) parts.push("com Forte Pressão");
  const market = c.target === "corner_race" ? `corrida aos ${c.race_n} escanteios` : TARGETS[c.target].toLowerCase();
  const repeat =
    c.cooldown_minutes >= 90 ? "Uma entrada por jogo." : `Silêncio de ${c.cooldown_minutes} min entre avisos.`;
  const odd = (v: number) => v.toFixed(2).replace(".", ",");
  const minOdd =
    c.min_odd && c.max_odd
      ? ` Só entra com odd entre ${odd(c.min_odd)} e ${odd(c.max_odd)} (fora disso, espera dentro da janela).`
      : c.min_odd
        ? ` Só entra com odd de ${odd(c.min_odd)} ou mais (abaixo disso, espera dentro da janela).`
        : "";
  const lineAhead = c.max_line_ahead
    ? ` Só entra no limite ou no asiático até ${c.max_line_ahead.toLocaleString("pt-BR")} escanteio acima do total da casa (linha mais alta, espera).`
    : "";
  return `${parts.join(", ")}. Mede no mercado: ${market}.${minOdd}${lineAhead} ${repeat}`;
}

function RuleForm({ defaults, onDone }: { defaults: AlertRuleConfig; onDone: () => void }) {
  const [name, setName] = useState("");
  const [hypothesis, setHypothesis] = useState("");
  const [c, setC] = useState<AlertRuleConfig>({ ...defaults, minute_from: 60, minute_to: 80, score_state: "level" });
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => api("/api/live/rules", { method: "POST", body: { name, hypothesis, config: c } }),
    onSuccess: () => {
      toast.success("Regra registrada", { description: `${name} · soma 1 no N de tentativas.` });
      onDone();
    },
    onError: (e) => setError(e.message),
  });
  const set = <K extends keyof AlertRuleConfig>(key: K, value: AlertRuleConfig[K]) => setC({ ...c, [key]: value });
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        create.mutate();
      }}
    >
      <p className="text-muted-foreground text-sm">
        Registrar uma regra é um <Term id="pre-registro">pré-registro</Term>: ela soma no{" "}
        <Term id="n-tentativas">N de tentativas</Term> (regra 7) e não pode ser editada, só desligada. Escreva antes o
        que espera que ela capture.
      </p>
      <label className="flex flex-col gap-1 text-sm">
        Nome
        <input
          required
          minLength={3}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="bg-background min-h-11 rounded-lg border px-3"
          placeholder="Ex.: Pressão do mandante no empate"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Hipótese
        <textarea
          required
          minLength={10}
          value={hypothesis}
          onChange={(e) => setHypothesis(e.target.value)}
          className="bg-background min-h-16 rounded-lg border px-3 py-2"
          placeholder="Ex.: Pressão sustentada no empate, com finalizações e escanteios, antecede gol nos 15 minutos seguintes."
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="col-span-full flex flex-col border-b pt-3 pb-1">
          <p className="font-heading text-sm font-semibold">Quando e placar</p>
          <p className="text-muted-foreground text-xs">Janela de minutos e situação do placar.</p>
        </div>
        <NumberField
          label="Do minuto"
          value={c.minute_from}
          onChange={(v) => set("minute_from", v)}
          help="Começo da faixa de minutos."
        />
        <NumberField
          label="Até o minuto"
          value={c.minute_to}
          onChange={(v) => set("minute_to", v)}
          help="Fim da faixa (95 = fim do jogo)."
        />
        <label className="flex flex-col gap-1 text-sm">
          Placar
          <select
            value={c.score_state}
            onChange={(e) => set("score_state", e.target.value as AlertRuleConfig["score_state"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(SCORE_STATES).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <div className="col-span-full flex flex-col border-b pt-3 pb-1">
          <p className="font-heading text-sm font-semibold">Time em foco e pressão</p>
          <p className="text-muted-foreground text-xs">Quem está pressionando, quanto e por quanto tempo.</p>
        </div>
        <label className="flex flex-col gap-1 text-sm">
          Pressão de
          <select
            value={c.pressure_side}
            onChange={(e) => set("pressure_side", e.target.value as AlertRuleConfig["pressure_side"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(PRESSURE_SIDES).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <NumberField
          label="Pressão acima de (0–100)"
          value={c.pressure_min}
          onChange={(v) => set("pressure_min", v)}
          help="Maior: menos alertas, só pressão forte. Menor: mais alertas, mais falsos."
        />
        <NumberField
          label="Por quantos minutos seguidos"
          value={c.pressure_minutes}
          onChange={(v) => set("pressure_minutes", v)}
          help="Maior: só pressão em bloco. Menor: reage a lances isolados."
        />
        <div className="col-span-full flex flex-col border-b pt-3 pb-1">
          <p className="font-heading text-sm font-semibold">Sinais do time em foco nos últimos 10 minutos</p>
          <p className="text-muted-foreground text-xs">Exigir sinais juntos reduz alarmes falsos.</p>
        </div>
        <NumberField
          label="Mín. finalizações no gol (10 min)"
          value={c.min_shots_on_10}
          onChange={(v) => set("min_shots_on_10", v)}
          help="Do time pressionando. Exigir sinais juntos reduz alarmes falsos."
        />
        <NumberField
          label="Mín. escanteios (10 min)"
          value={c.min_corners_10}
          onChange={(v) => set("min_corners_10", v)}
          help="Do time pressionando, nos últimos 10 minutos."
        />
        <NumberField
          label="Mín. chutes (10 min)"
          value={c.min_shots_10}
          onChange={(v) => set("min_shots_10", v)}
          help="Todos os chutes do time em foco, inclusive para fora e bloqueados."
        />
        <NumberField
          label="Mín. xG (10 min)"
          value={c.min_xg_10}
          onChange={(v) => set("min_xg_10", v)}
          help="Qualidade das chances do time em foco. 0,3 já é uma chance clara."
        />
        <NumberField
          label="Mín. posse nos últimos 5 min (%)"
          value={c.min_possession_5}
          onChange={(v) => set("min_possession_5", v)}
          help="Território: o time em foco com a bola. 0 = não exige."
        />
        <NumberField
          label="Mín. APPM próprio (10 min)"
          value={c.min_appm_10 ?? 0}
          onChange={(v) => set("min_appm_10", v)}
          help="Lances de perigo por minuto do time em foco. Mediana ~0,20; 0,40+ está entre os 10% mais fortes."
        />
        <NumberField
          label="Mín. APPM próprio (jogo)"
          value={c.min_appm_total ?? 0}
          onChange={(v) => set("min_appm_total", v)}
          help="O mesmo ritmo no jogo todo. Mediana ~0,18; 0,33+ está entre os 10% mais fortes."
        />
        <NumberField
          label="Mín. CG (jogo)"
          value={c.min_cg_total ?? 0}
          onChange={(v) => set("min_cg_total", v)}
          help="Equação de CG do método funil: chutes + escanteios do time em foco, sem os escanteios sequenciais (até 1 min do anterior). O método usa 15+."
        />
        <div className="col-span-full flex flex-col border-b pt-3 pb-1">
          <p className="font-heading text-sm font-semibold">Jogo todo</p>
          <p className="text-muted-foreground text-xs">Escanteios, gols, faltas e cartões dos dois times.</p>
        </div>
        <NumberField
          label="Mín. escanteios no jogo"
          value={c.min_total_corners}
          onChange={(v) => set("min_total_corners", v)}
          help="Escanteios já batidos, somando os dois times. 0 = não exige."
        />
        <label className="flex flex-col gap-1 text-sm">
          Máx. escanteios no jogo
          <input
            type="number"
            value={c.max_total_corners ?? ""}
            placeholder="sem limite"
            onChange={(e) => set("max_total_corners", e.target.value === "" ? null : Number(e.target.value))}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">Útil na corrida: perto do número, a corrida está viva.</span>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Máx. diferença de gols
          <input
            type="number"
            value={c.max_goal_diff ?? ""}
            placeholder="sem limite"
            onChange={(e) => set("max_goal_diff", e.target.value === "" ? null : Number(e.target.value))}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">1 = empate ou um gol de diferença (jogo ainda aberto).</span>
        </label>
        {c.target === "corner_race" && (
          <NumberField
            label="Corrida a quantos escanteios"
            value={c.race_n}
            onChange={(v) => set("race_n", v)}
            help="3, 5, 7 ou 9 são os mais comuns. O time em foco precisa chegar primeiro."
          />
        )}
        <NumberField
          label="Mín. faltas no jogo (10 min)"
          value={c.min_fouls_10}
          onChange={(v) => set("min_fouls_10", v)}
          help="Somando os dois times. Jogo pegado costuma ter 5+ faltas em 10 minutos."
        />
        <NumberField
          label="Mín. cartões já mostrados"
          value={c.min_cards}
          onChange={(v) => set("min_cards", v)}
          help="Amarelos + vermelhos dos dois times até agora. 0 = não exige."
        />
        <label className="flex flex-col gap-1 text-sm">
          Máx. cartões já mostrados
          <input
            type="number"
            value={c.max_cards ?? ""}
            placeholder="sem limite"
            onChange={(e) => set("max_cards", e.target.value === "" ? null : Number(e.target.value))}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">Vazio = sem limite.</span>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Cartão vermelho
          <select
            value={c.red_card}
            onChange={(e) => set("red_card", e.target.value as AlertRuleConfig["red_card"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(RED_CARDS).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
          <span className="text-muted-foreground text-xs">Em relação ao time em foco.</span>
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={c.require_strong_pressure}
            onChange={(e) => set("require_strong_pressure", e.target.checked)}
            className="size-5"
          />
          Exigir Forte Pressão do time em foco
        </label>
        <div className="col-span-full flex flex-col border-b pt-3 pb-1">
          <p className="font-heading text-sm font-semibold">Mercado e repetição</p>
          <p className="text-muted-foreground text-xs">
            Onde a regra é medida e de quanto em quanto tempo pode avisar de novo.
          </p>
        </div>
        <label className="flex flex-col gap-1 text-sm">
          Mercado para medir a regra
          <select
            value={c.target}
            onChange={(e) => set("target", e.target.value as AlertRuleConfig["target"])}
            className="bg-background min-h-11 rounded-lg border px-3"
          >
            {Object.entries(TARGETS).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
          <span className="text-muted-foreground text-xs">
            No disparo, o sistema grava a odd ao vivo desse mercado e depois mostra o que a regra teria rendido.
          </span>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Odd mínima para entrar
          <input
            type="number"
            step="0.05"
            min="1.01"
            value={c.min_odd ?? ""}
            placeholder="qualquer"
            onChange={(e) => set("min_odd", e.target.value === "" ? null : Number(e.target.value))}
            className="bg-background min-h-11 w-28 rounded-lg border px-3 tabular-nums"
          />
          <span className="text-muted-foreground text-xs">
            Abaixo dela a regra espera, dentro da janela, a odd subir. Odd maior pede menos acertos (1,50 precisa de
            67%), mas não é vantagem por si: vale se a regra acerta mais do que a odd paga.
          </span>
        </label>
        <NumberField
          label="Silêncio entre alertas (min)"
          value={c.cooldown_minutes}
          onChange={(v) => set("cooldown_minutes", v)}
          help="Depois de avisar, espera este tempo antes de avisar de novo no mesmo jogo."
        />
      </div>
      <Callout tone="honest" title="Prévia da regra">
        {liveSummary(c, name)} Registrar é um pré-registro: soma 1 no N de tentativas e não pode ser editada, só
        desligada.
      </Callout>
      {error && (
        <p role="alert" className="text-down text-sm">
          {error}
        </p>
      )}
      <div>
        <Button type="submit" className="h-11" disabled={create.isPending}>
          Registrar regra (soma 1 no N)
        </Button>
      </div>
    </form>
  );
}

export function RulesCard() {
  const client = useQueryClient();
  const [family, setFamily] = useState<(typeof FAMILIES)[number]>("Todas");
  const [creating, setCreating] = useState<"live" | "prelive" | null>(null);
  const query = useQuery({ queryKey: ["alert-rules"], queryFn: () => api<AlertRules>("/api/live/rules") });
  const toggle = useMutation({
    mutationFn: (id: number) =>
      api<{ active: boolean; name: string }>(`/api/live/rules/${id}/toggle`, { method: "POST" }),
    onSuccess: (r) => {
      toast.success(r.active ? "Regra ligada" : "Regra desligada", { description: r.name });
      client.invalidateQueries({ queryKey: ["alert-rules"] });
    },
  });
  const defaults = useMutation({
    mutationFn: () => api<unknown[]>("/api/live/rules/defaults", { method: "POST" }),
    onSuccess: (made) => {
      toast.success(`${made.length} regra(s)-modelo registrada(s)`, {
        description: "Cada uma soma 1 no N de tentativas.",
      });
      client.invalidateQueries({ queryKey: ["alert-rules"] });
    },
  });
  let body: React.ReactNode;
  if (query.isPending) body = <LoadingState />;
  else if (query.isError) body = <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
  else {
    const d = query.data;
    body = (
      <div className="flex flex-col gap-4">
        {d.rules.length === 0 ? (
          <EmptyState title="Nenhuma regra ainda">
            Crie a primeira, ou registre as regras-modelo (leituras comuns de analistas, ainda não testadas).
          </EmptyState>
        ) : (
          <ul className="flex flex-col gap-2">
            <li className="flex flex-wrap gap-2" aria-label="Filtrar por família">
              {FAMILIES.map((f) => {
                const n = d.rules.filter((r) => f === "Todas" || familyOf(r.name) === f).length;
                return n === 0 ? null : (
                  <Button
                    key={f}
                    variant={family === f ? "default" : "outline"}
                    className="h-9"
                    onClick={() => setFamily(f)}
                  >
                    {f} ({n})
                  </Button>
                );
              })}
            </li>
            {d.rules
              .filter((r) => family === "Todas" || familyOf(r.name) === family)
              .map((r) => (
                <li
                  key={r.id}
                  className="flex flex-wrap items-start justify-between gap-2 rounded-xl border p-3 text-sm"
                >
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">
                      {r.name} {!r.active && <span className="text-muted-foreground">(desligada)</span>}
                    </p>
                    <p className="text-muted-foreground text-xs">
                      {r.config.kind === "prelive"
                        ? preliveSummary(r.config as unknown as Partial<PreliveRuleConfig>)
                        : `${r.config.minute_from}'–${r.config.minute_to}' · ${r.config.focus_score === "level_or_behind_1" ? "empatando ou perdendo por 1" : SCORE_STATES[r.config.score_state]} · ${
                            r.config.pressure_side === "none"
                              ? "sem pressão"
                              : `pressão de ${PRESSURE_SIDES[r.config.pressure_side].toLowerCase()} ≥ ${r.config.pressure_min} por ${r.config.pressure_minutes} min`
                          }`}
                    </p>
                    <p className="text-muted-foreground text-xs">
                      {r.alerts} alerta(s).{" "}
                      {r.config.kind === "prelive"
                        ? ""
                        : r.evaluated > 0
                          ? `Gol nos ${d.follow_up_minutes} min seguintes em ${r.goal_after} de ${r.evaluated} (${formatPct(r.goal_after / r.evaluated, 0)}).`
                          : "Sem jogos encerrados com alerta ainda."}
                    </p>
                    <p className="text-xs">
                      <span className="text-muted-foreground">Mercado: {TARGETS[r.target]}.</span>{" "}
                      <SampleBadge n={r.settled} min={100} className="mr-1 align-middle" />
                      {r.settled > 0 ? (
                        <>
                          Acertou {fmt(r.wins, 1)} de {r.settled} ({formatPct(r.wins / r.settled, 0)}
                          {r.market_prob !== null && `; o mercado dava ${formatPct(r.market_prob, 0)}`}) · odd média{" "}
                          {r.avg_odd?.toLocaleString("pt-BR", { maximumFractionDigits: 2 })} ·{" "}
                          <strong className={r.profit >= 0 ? "text-up" : "text-down"}>
                            ROI {formatPct(r.profit / r.settled, 1)}
                          </strong>{" "}
                          <span className="text-muted-foreground">
                            (1 unidade por alerta, à odd do disparo). Com menos de 100 alertas, é ruído.
                          </span>
                        </>
                      ) : (
                        <span className="text-muted-foreground">
                          {r.with_odds > 0
                            ? `${r.with_odds} alerta(s) com odd gravada, esperando o resultado.`
                            : "Nenhum alerta com odd ao vivo ainda."}
                        </span>
                      )}
                    </p>
                    <details className="mt-1">
                      <summary className="text-primary cursor-pointer text-xs font-medium">Ver detalhes</summary>
                      <div className="bg-muted/40 mt-2 flex flex-col gap-2 rounded-lg p-3 text-xs">
                        {r.config.kind !== "prelive" && <RuleVisual c={r.config} />}
                        {r.conditions.length > 0 && (
                          <div>
                            <p className="font-medium">Como funciona (texto completo)</p>
                            <ul className="text-muted-foreground mt-1 list-disc pl-4">
                              {r.conditions.map((c) => (
                                <li key={c}>{c}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                        <div>
                          <p className="font-medium">Hipótese registrada</p>
                          <p className="text-muted-foreground mt-1 whitespace-pre-line">{r.hypothesis}</p>
                        </div>
                        <p className="text-muted-foreground">
                          Registrada em {formatDateTime(r.created_at)}. Não pode ser editada: mudar uma condição é
                          registrar uma regra nova (soma 1 no N).{" "}
                          <Link href={`/diario?aba=entradas&regra=${r.id}`} className="text-primary underline">
                            Ver as entradas desta regra
                          </Link>
                        </p>
                      </div>
                    </details>
                  </div>
                  <Button
                    variant="outline"
                    className="h-11"
                    onClick={() => toggle.mutate(r.id)}
                    disabled={toggle.isPending}
                  >
                    {r.active ? "Desligar" : "Ligar"}
                  </Button>
                </li>
              ))}
          </ul>
        )}
        {d.defaults_missing > 0 && (
          <div className="flex flex-col items-start gap-1 rounded-xl border p-3 text-sm">
            <p>
              <strong>Regras-modelo:</strong> {d.defaults_missing} ainda não registrada(s) (gols, escanteios, cartões e
              pré-live), a partir de leituras comuns de analistas. Nenhuma foi testada: cada uma soma 1 no N, e o
              resultado contra o mercado ao vivo é que vai dizer se vale algo.
            </p>
            <Button variant="outline" className="h-11" onClick={() => defaults.mutate()} disabled={defaults.isPending}>
              Registrar as regras-modelo
            </Button>
          </div>
        )}
        {creating === "live" ? (
          <RuleForm
            defaults={d.defaults}
            onDone={() => {
              setCreating(null);
              client.invalidateQueries({ queryKey: ["alert-rules"] });
            }}
          />
        ) : creating === "prelive" ? (
          <PreliveRuleForm
            onDone={() => {
              setCreating(null);
              client.invalidateQueries({ queryKey: ["alert-rules"] });
            }}
          />
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" className="h-11" onClick={() => setCreating("live")}>
              Nova regra ao vivo
            </Button>
            <Button variant="outline" className="h-11" onClick={() => setCreating("prelive")}>
              Nova regra pré-live
            </Button>
          </div>
        )}
      </div>
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bell className="text-primary size-4" aria-hidden="true" /> Regras de alerta
        </CardTitle>
        <CardDescription>
          {query.data ? `N de tentativas: ${query.data.trials_in_n} (testes do Avaliador + regras). ` : ""}O alerta é um
          aviso para olhar o jogo: não registra aposta.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}

// --- Página --------------------------------------------------------------------------------------------------------
