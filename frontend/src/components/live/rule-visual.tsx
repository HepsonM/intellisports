import type { AlertRuleConfig } from "@/lib/types";

/** Quadro "o que precisa acontecer" de uma regra ao vivo, com linha do tempo e emojis (pedido do usuário, 19/12/2026).
 * Só descreve a configuração registrada: não muda nada no motor. */

const TARGET_BET: Partial<Record<AlertRuleConfig["target"], string>> = {
  goals_limit_ht: "🥅 Sai mais um gol até o intervalo",
  goals_limit_ft: "🥅 Sai mais um gol até o fim",
  corners_limit_ht: "🚩 Sai mais um escanteio até o intervalo",
  corners_limit_ft: "🚩 Sai mais um escanteio até o fim",
  corners_asian_ht: "🚩 Cantos asiáticos (total + 1) até o intervalo",
  corners_asian_next: "🚩 Cantos asiáticos (total + 1) até o fim",
  corners_asian_main_ht: "🚩 Cantos asiáticos (linha da casa) até o intervalo",
  corners_asian_main: "🚩 Cantos asiáticos (linha da casa) até o fim",
  next_goal_side: "🥅 Próximo gol é do time em foco",
  over_main: "🥅 Mais gols na linha principal",
  next_corner_side: "🚩 Próximo escanteio é do time em foco",
  corners_over_main: "🚩 Mais escanteios na linha principal",
  cards_over_main: "🟨 Mais cartões na linha principal",
  corner_race: "🚩 Corrida aos escanteios",
};

const num = (v: number) => v.toLocaleString("pt-BR");
const MAX = 95;

function Timeline({ c }: { c: AlertRuleConfig }) {
  const pct = (m: number) => `${(Math.min(m, MAX) / MAX) * 100}%`;
  const abort = c.no_goal_from != null && c.no_goal_to != null;
  return (
    <div className="flex flex-col gap-1">
      <div className="bg-background relative h-6 rounded-md border">
        {abort && (
          <div
            className="bg-down/20 absolute inset-y-0"
            style={{
              left: pct(c.no_goal_from as number),
              width: pct((c.no_goal_to as number) - (c.no_goal_from as number)),
            }}
            title="Gol nesta faixa cancela"
          />
        )}
        <div
          className="bg-primary/70 absolute inset-y-1 rounded"
          style={{ left: pct(c.minute_from), width: `max(6px, ${pct(c.minute_to - c.minute_from)})` }}
          title="Janela em que a regra pode disparar"
        />
        <div className="bg-foreground/40 absolute inset-y-0 w-px" style={{ left: pct(45) }} />
      </div>
      <div className="text-muted-foreground relative h-4 text-[10px]">
        <span className="absolute left-0">0&apos;</span>
        <span className="absolute -translate-x-1/2" style={{ left: pct(45) }}>
          intervalo
        </span>
        <span className="absolute right-0">90&apos;</span>
      </div>
      <p>
        ⏱️ Pode disparar do minuto <strong>{c.minute_from}</strong> ao <strong>{c.minute_to}</strong>
        {abort && (
          <>
            {" "}
            · <span className="text-down">faixa vermelha</span>: gol entre {c.no_goal_from}&apos; e {c.no_goal_to}&apos;
            cancela
          </>
        )}
      </p>
    </div>
  );
}

export function RuleVisual({ c }: { c: AlertRuleConfig }) {
  const rows: [string, string][] = [];
  if (c.focus_score === "level_or_behind_1")
    rows.push(["⚖️", "Time em foco empatando ou perdendo por 1 (nunca 2 gols de diferença; total de gols livre)"]);
  if (c.focus_score === "level_or_behind") rows.push(["⚖️", "Time em foco empatando ou perdendo (nunca ganhando)"]);
  if (c.focus_score === "behind") rows.push(["⚖️", "Time em foco perdendo (por qualquer diferença)"]);
  if (c.focus_score === "ahead") rows.push(["⚖️", "Time em foco ganhando (por qualquer diferença)"]);
  if (c.pressure_side === "favorite") rows.push(["⭐", "Time em foco: o favorito pelas odds pré-jogo"]);
  if (c.min_peak_pressure_ht) rows.push(["🔥", `Pico de pressão ${num(c.min_peak_pressure_ht)}+ no 1º tempo`]);
  if (c.max_line_ahead)
    rows.push(["📏", `Linha de escanteios no limite ou até ${num(c.max_line_ahead)} acima do total da casa`]);
  if (c.min_corner_lead_ht)
    rows.push(["🚩", `${c.min_corner_lead_ht}+ escanteios a mais que o adversário no intervalo`]);
  if (c.max_total_goals != null) rows.push(["🔢", `No máximo ${c.max_total_goals} gol(s) no placar`]);
  if (c.max_goal_diff != null) rows.push(["↔️", `Diferença de no máximo ${c.max_goal_diff} gol(s)`]);
  if (c.pressure_side !== "none" && c.pressure_min > 0)
    rows.push(["🔥", `Pressão ${num(c.pressure_min)}+ por ${c.pressure_minutes} min seguidos`]);
  if (c.recent_shots_on_or || c.recent_appm_or)
    rows.push([
      "⚡",
      `Atacou agora (últimos 10 min): ${[
        c.recent_shots_on_or ? `${c.recent_shots_on_or}+ chute no gol` : "",
        c.recent_appm_or ? `APPM ${num(c.recent_appm_or)}+` : "",
      ]
        .filter(Boolean)
        .join(" OU ")}`,
    ]);
  if (c.min_corners_5) rows.push(["🚩", `${c.min_corners_5}+ escanteio do time em foco nos últimos 5 min`]);
  if (c.min_shots_5) rows.push(["👟", `${c.min_shots_5}+ chute do time em foco nos últimos 5 min`]);
  if (c.min_activity_10)
    rows.push(["💓", `${c.min_activity_10}+ chute ou escanteio do time em foco nos últimos 10 min`]);
  if (c.min_corners_10) rows.push(["🚩", `${c.min_corners_10}+ escanteios nos últimos 10 min`]);
  if (c.min_possession_total) rows.push(["⚽", `Posse de ${c.min_possession_total}%+ no jogo`]);
  if (c.max_possession_total != null) rows.push(["↔️", `Posse de até ${c.max_possession_total}% no jogo`]);
  if (c.focus_not_favorite) rows.push(["🐶", "Time em foco não é o favorito pelas odds pré-jogo"]);
  if (c.min_shots_on_total) rows.push(["🎯", `${c.min_shots_on_total}+ chutes no gol no jogo`]);
  if (c.min_cg_total) rows.push(["📈", `CG ${c.min_cg_total}+ (chutes + escanteios no jogo)`]);
  if (c.min_appm_total) rows.push(["📊", `APPM ${num(c.min_appm_total)}+ no jogo`]);
  if (c.min_appm_10) rows.push(["📊", `APPM ${num(c.min_appm_10)}+ nos últimos 10 min`]);
  if (c.min_shots_on_10) rows.push(["🎯", `${c.min_shots_on_10}+ chutes no gol nos últimos 10 min`]);
  if (c.red_card === "focus_not_down")
    rows.push(["🟥", "Time em foco sem jogador expulso (expulsão só do adversário pode)"]);
  if (c.red_card === "no_red") rows.push(["🟥", "Ninguém expulso"]);
  if (c.red_card === "opponent_down") rows.push(["🟥", "Adversário com um a menos"]);
  if (c.min_odd && c.max_odd)
    rows.push(["💰", `Odd entre ${num(c.min_odd)} e ${num(c.max_odd)} (fora disso, espera dentro da janela)`]);
  else if (c.min_odd) rows.push(["💰", `Odd ${num(c.min_odd)}+ (abaixo disso, espera dentro da janela)`]);
  rows.push(["1️⃣", "No máximo uma entrada desta regra por jogo"]);
  return (
    <div className="flex flex-col gap-2">
      <p className="font-medium">O que precisa acontecer (tudo ao mesmo tempo)</p>
      <Timeline c={c} />
      <ul className="flex flex-col gap-1">
        {rows.map(([icon, text]) => (
          <li key={text} className="flex gap-2">
            <span aria-hidden>{icon}</span>
            <span>{text}</span>
          </li>
        ))}
      </ul>
      {TARGET_BET[c.target] && (
        <p className="bg-primary/10 rounded-md px-2 py-1">
          ✅ Entrada: <strong>{TARGET_BET[c.target]}</strong>
        </p>
      )}
    </div>
  );
}
