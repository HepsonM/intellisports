// Nomes dos mercados das regras ao vivo (Regras ao vivo e "Alertas agora").

export const MARKETS: Record<string, string> = {
  next_goal_side: "Próximo gol",
  over_main: "Mais gols",
  next_corner_side: "Próximo escanteio",
  corners_over_main: "Mais escanteios",
  cards_over_main: "Mais cartões",
  goals_limit_ft: "Over limite FT",
  goals_limit_ht: "Over limite HT",
  corners_limit_ft: "Escanteio limite FT",
  corners_limit_ht: "Escanteio limite HT",
  corners_asian_next: "Cantos asiáticos",
  corners_asian_ht: "Cantos asiáticos HT",
  corners_asian_main: "Cantos asiáticos",
  corners_asian_main_ht: "Cantos asiáticos HT",
  corner_race: "Corrida",
  pre_over25: "Pré-jogo: mais de 2,5",
  pre_under25: "Pré-jogo: menos de 2,5",
  pre_home: "Pré-jogo: vitória",
  pre_away: "Pré-jogo: vitória",
};

export function marketLabel(
  e: { market: string | null; line: number | null; side: string | null },
  home: string,
  away: string,
) {
  if (!e.market) return "–";
  const who = e.side === "home" ? home : e.side === "away" ? away : "";
  if (e.market === "pre_over25" || e.market === "pre_under25") return MARKETS[e.market];
  if (e.market === "corner_race") return `Corrida aos ${e.line ?? "?"}: ${who}`;
  if (e.market?.includes("limit") || e.market?.startsWith("corners_asian"))
    return `${MARKETS[e.market]} (+${(e.line ?? 0).toLocaleString("pt-BR")})`;
  if (e.market === "over_main" || e.market === "corners_over_main" || e.market === "cards_over_main")
    return `${MARKETS[e.market]} (+${(e.line ?? 0).toLocaleString("pt-BR")})`;
  return `${MARKETS[e.market]}: ${who}`;
}
