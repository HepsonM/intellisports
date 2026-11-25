# Grupo F — Origem dos dados dos apps e fornecedores médios

Pesquisa de 24/11/2026 (web, sem contornar bloqueios). Uso pessoal, não comercial. Ligas: PL, Serie A, La Liga,
Bundesliga, Brasileirão, Champions.

## 1. De onde os apps tiram os dados

| App | Fornecedor | Nível |
|---|---|---|
| Flashscore (Livesport) | "For football, we use Opta as the primary data provider" — https://www.flashscore.com/faq/data. Rating com Opta (jun/2026): https://europeangaming.eu/portal/press-releases/2026/06/17/207256/flashscore-launches-opta-powered-player-rating-system-across-250-leagues/ . A Livesport tem participação na Enetpulse desde 2015 (Wikipedia) e aparece como cliente: https://enetpulse.com/client-cases/ | Confirmado |
| FotMob | FAQ: nota do jogador com 300+ estatísticas da Opta; xG explicado com link "More from Opta" — https://fotmob.com/faq . Post do xG ao vivo não nomeia fornecedor: https://www.fotmob.com/topnews/3627-live-xg-data-is-now-fotmob | Opta confirmada para estatísticas; xG da Opta é inferência forte |
| 365Scores | Contrato de 5 anos com a Stats Perform (ago/2021, vence ~2026): https://www.statsperform.com/press/stats-perform-partners-with-365scores-to-deliver-unmatched-sports-data-to-fans-in-real-time ; Live Match Tracker da Sportradar integrado (sem data) | Confirmado (renovação não encontrada) |
| Sofascore | Não divulga. Help center: "due to agreements with our data providers, we are unable to share the data sources in the form of API endpoints" e "we do not supply sports data to bookmakers" — https://sofascore.helpscoutdocs.com/article/129-sports-data-api-availability . Sportradar só citado no acordo da NHL | Confirmado que não vende API |
| OneFootball | Nada encontrado | Não encontrado |
| TotalCorner/CornerPro | Nada encontrado sobre a origem de "dangerous attacks" (métrica típica dos feeds de casas/Sportradar) | Não encontrado |

## 2. Venda B2B pelos próprios apps

- Livesport/Flashscore: nenhuma oferta pública de API de dados encontrada; o braço B2B ligado é a Enetpulse.
- Sofascore: B2B só de mídia (infográficos grátis, widgets) — https://corporate.sofascore.com/b2b/media-partnerships . API: não.
- FotMob e 365Scores: nenhuma oferta de dados encontrada (eles compram da Opta/Stats Perform).

## 3. Fornecedores médios

- **Statscore** (scouts no estádio + TV): dangerous attacks no tracker e xG ao vivo (time e jogador) no LivematchPro —
  https://www.statscore.com/news-center/products/scoutsfeed/statscore-xg-turning-numbers-into-narratives-for-your-sports-business .
  900+ competições, histórico desde 2020, SLA 99,9%. Preço: "There is no price list, and that is on purpose", só demo,
  sem trial — https://www.statscore.com/?p=37813 . Público: casas de apostas e mídia. Confirmado (campos); preço não.
- **Enetpulse**: xG por time "as part of our live event statistics" e por jogador desde 2023/24, cobrindo PL, Bundesliga,
  Serie A, La Liga, Ligue 1, Eredivisie e UCL — **sem Brasileirão** — https://enetpulse.com/news/product-release-expected-goals-xg/ .
  Widget "Momentum" de pressão; dangerous attacks não encontrado. Preço sob consulta.
- **Nami (纳米数据, Xangai)**: "dados em tempo real" de futebol, 6000+ competições; sem campos, preço ou trial públicos;
  origem não declarada — https://www.nami.com/ . Não verificável.
- **SportDevs**: domínio sportdevs.com não resolve (DNS) em 24/11/2026; nada indexado. Provavelmente fora do ar.
- **Bzzoiro Sports Data (BSD)**: futebol grátis, inclui as 6 competições; WebSocket ao vivo é add-on.
  Esquema OpenAPI (https://sports.bzzoiro.com/api/schema/): `/api/v2/events/{id}/stats/` com shotmap, momentum,
  xG por minuto (com flag `xg_estimated`), escalações, estatísticas de jogador, heatmaps. O campo `sr_stats` traz
  "Provider-only counters at full time: ball_safe, attack, dangerous_attack" — **só no fim do jogo**, e o prefixo
  `sr_` + "ball_safe" é o vocabulário da Sportradar. Licença: dados "from publicly available sources, third party
  providers and Bzzoiro's own calculations" — https://sports.bzzoiro.com/docs/api-license/ . Origem não licenciada
  declarada; momentum + shotmap + heatmap lembram o Sofascore (inferência). **Licença suja/duvidosa.**
- **Hudl (Wyscout/StatsBomb)**: "Hudl Live Football Data" com xG StatsBomb ao vivo via API, para clubes e parceiros de
  modelagem, preço sob consulta — https://www.hudl.com/blog/introducing-live-football-data-by-hudl . Wyscout: "Contact
  Us For Pricing" — https://www.hudl.com/products/wyscout/pricing . Sem dangerous attacks. Enterprise.
- **RapidAPI**: o mais popular é API-Football (já avaliado). As APIs "Sofascore"/"Flashscore"/"FlashLive" de terceiros
  (RapidAPI e Apify, ex.: https://apify.com/superapis/sofascore.md , https://apify.com/romy/flashscore-all-in-one-api)
  são **proxies de raspagem** — descartadas.
- **Scoreaxis**: nada encontrado sobre API.
- **Kambi/Abelson**: feed de odds para casas (B2B de apostas) — fora do escopo.
- **Spiideo**: gravação de vídeo/câmeras, não dados — fora do escopo.
- **Opta via Perform Content**: canal enterprise da Stats Perform (já avaliada) — sem preço acessível.

## Veredito

Nenhum fornecedor novo entrega, numa API, dangerous attacks + xG ao vivo + Brasileirão por ≤ US$ 250/mês com licença
limpa. Statscore tem os campos e cobertura provável, mas é B2B para casas, sem tabela de preço (esperar 4 dígitos).
Enetpulse não cobre o Brasileirão no xG. Bzzoiro é grátis, mas dangerous attacks só no fim e origem sem licença
declarada. Os apps (Flashscore, FotMob, 365Scores) compram de Opta/Stats Perform e não revendem.
