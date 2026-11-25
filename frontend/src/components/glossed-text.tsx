import { Fragment } from "react";

import { Term } from "@/components/term";

// Termos reconhecidos automaticamente em textos vindos da API (justificativas dos sinais, explicações do Professor).
const PATTERNS: [RegExp, string][] = [
  [/\bCLV\b/, "clv"],
  [/\bxG\b/, "xg"],
  [/\bROI\b/, "roi"],
  [/\bodds? de fechamento\b/i, "odd-fechamento"],
  [/\bprobabilidades? implícitas?\b/i, "probabilidade-implicita"],
  [/\bmargem\b/i, "margem"],
  [/\bhandicap asiático\b/i, "handicap-asiatico"],
  [/\bKelly\b/, "kelly"],
  [/\bvariância\b/i, "variancia"],
  [/\bcalibra(?:ção|do|da)\b/i, "calibracao"],
  [/\bdrawdown\b/i, "drawdown"],
  [/\bwalk-forward\b/i, "walk-forward"],
  [/\boverfitting\b/i, "overfitting"],
  [/\bvazamento\b/i, "vazamento"],
  [/\bvalor esperado\b/i, "valor-esperado"],
  [/\bElo\b/, "elo"],
  [/\bPoisson\b/, "poisson"],
  [/\bDixon-Coles\b/, "dixon-coles"],
  [/\bBrier\b/, "brier"],
  [/\blog loss\b/i, "log-loss"],
];
const COMBINED = new RegExp(PATTERNS.map(([re]) => `(${re.source})`).join("|"), "gi");

/**
 * Texto com os termos técnicos ligados ao glossário (explicação ao passar o mouse).
 * Só a primeira ocorrência de cada termo é marcada, para o texto não virar um mar de sublinhados.
 */
export function GlossedText({ text, seen }: { text: string; seen?: Set<string> }) {
  const used = seen ?? new Set<string>();
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(COMBINED)) {
    const word = match[0];
    const id = PATTERNS.find(([re]) => new RegExp(`^(?:${re.source})$`, re.flags).test(word))?.[1];
    const start = match.index ?? 0;
    if (!id || used.has(id)) continue;
    used.add(id);
    parts.push(
      text.slice(last, start),
      <Term key={`${id}-${start}`} id={id}>
        {word}
      </Term>,
    );
    last = start + word.length;
  }
  parts.push(text.slice(last));
  return (
    <>
      {parts.map((part, i) => (
        <Fragment key={i}>{part}</Fragment>
      ))}
    </>
  );
}
