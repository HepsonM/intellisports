# Grupo C: FootyStats, football-data.org (pago), Data Sports Group, SportsDataIO e TheStatsAPI (achado no caminho)

Pesquisa feita em 24/11/2026. Os preços foram vistos nessa data. Legenda: **[oficial]** = confirmado na página ou na documentação do próprio fornecedor; **[terceiro]** = página de concorrente ou diretório; **[não encontrado]** = não apareceu nas fontes. Páginas bloqueadas: a documentação de endpoints da FootyStats (`/api/documentations/match` e `/match-details`) devolveu **HTTP 403** a leitura automatizada, e não houve tentativa de contornar. A página inicial da TheStatsAPI devolveu 522 uma vez e respondeu na segunda tentativa.

## 1. Estatísticas de time ao vivo (finalizações, escanteios, posse, cartões, ATAQUES e ATAQUES PERIGOSOS), frequência e atraso

### Takeaway
Das cinco, só a **TheStatsAPI** documenta `attacks` e `dangerous_attacks` **ao vivo** (endpoint `/live-stats`, cache de até 30 s). A FootyStats tem campos de ataques perigosos, mas como médias e totais, e diz que os resultados atualizam "a cada 20 minutos": não é ao vivo. O football-data.org e a SportsDataIO não têm ataques nem ataques perigosos. A Data Sports Group não publica os campos.

### Cited Findings
**FootyStats**
- [oficial] Página da API: resultados atualizados "Every 20 minutes"; nenhuma menção a ao vivo ou in-play — [FootyStats API](https://footystats.org/api/)
- [oficial] Campos listados na página da API: `dangerous_attacks_num`, `dangerous_attacks_avg`, `attacks_num`, `attacks_avg`, `xg_avg`, `xg_for_avg_overall`; parecem estatísticas agregadas de time ou liga — [FootyStats API](https://footystats.org/api/)
- [oficial, trecho de busca] Endpoint de detalhe do jogo: `GET https://api.football-data-api.com/match?key=...&match_id=...`, com "stats, full odds, and trends", `team_a_card_details`, `h2h`, `odds_comparison` — [Match Details](https://footystats.org/api/documentations/match-details) (página com 403 na leitura direta)

**football-data.org**
- [oficial] Campos de `statistics` por time: `corner_kicks`, `free_kicks`, `goal_kicks`, `offsides`, `fouls`, `ball_possession`, `saves`, `throw_ins`, `shots`, `shots_on_goal`, `shots_off_goal`, `yellow_cards`, `yellow_red_cards`, `red_cards`. O único exemplo é de um jogo encerrado, e a documentação não diz se os campos atualizam ao vivo. Status ao vivo existem (`IN_PLAY`, `PAUSED`), além do campo `lastUpdated` — [docs v4 Match](https://docs.football-data.org/general/v4/match.html)
- [oficial] Essas estatísticas só vêm com o **Statistic Add-On (€ 15/mês)**: "Corners, free-kicks, goal-kicks, offsides, fouls, ball possession, saves, throw-ins, shots on/off goal, and cards" — [Pricing](https://www.football-data.org/pricing)
- [oficial] Nenhum campo de ataques, ataques perigosos ou xG — [docs v4 Match](https://docs.football-data.org/general/v4/match.html)

**SportsDataIO**
- [oficial] Endpoints "Live & Final", com intervalo de chamada recomendado: `BoxScore/{competition}/{gameid}` (1 min); `BoxScoresByDate` (1 min); `BoxScoresDeltaByDate/{competition}/{date}/{minutes}` (5 s); `TeamGameStatsByDate` e `PlayerGameStatsByDate` (5 min); `GamesByDate` (5 s, placar e status). Os intervalos são recomendações de consulta, não atraso garantido — [Soccer API docs](https://sportsdata.io/developers/api-documentation/soccer)
- [oficial] Campos de TeamGame: `Shots`, `ShotsOnGoal`, `Corners`, `CornersWon`, `Crosses`, `Tackles`, `TacklesWon`, `LastManTackle`, `BlockedShots`, `Possession` ("Percentage of ball possession"). **Sem ataques, ataques perigosos ou xG.** Quase todos os campos aparecem como "Scrambled = Yes" (o período de teste recebe dados embaralhados; a página não define o termo) — [Data Dictionary Soccer](https://sportsdata.io/developers/data-dictionary/soccer)

**Data Sports Group (DSG)**
- [oficial] A página de produtos só cita categorias genéricas ("Live scores and statistics", "Sports odds"), sem campos de futebol e sem números de atraso. Fala apenas em "Improved Latencies" num estudo de caso — [DSG Products API](https://datasportsgroup.com/products-api/)

**TheStatsAPI** (achada no caminho)
- [oficial] `/live-stats`: campos `expected_goals`, `total_shots`, `corner_kicks`, `ball_possession`, `dangerous_attacks`. Campos **só ao vivo**: `attacks`, `dangerous_attacks`, `key_passes`, `crosses`, `penalties`, `substitutions`. Resposta "may be cached for up to 30 seconds"; só consulta (pull), sem webhooks — [Live stats docs](https://www.thestatsapi.com/docs/api-reference/matches/live-stats.md)
- [oficial] `/stats` é **só pós-jogo**: durante o jogo devolve 409 `MATCH_IS_LIVE`. Campos: `overview.expected_goals`, `np_expected_goals`, `overview.total_shots`, `overview.shots_on_target`, `overview.corner_kicks`, `overview.ball_possession` e o objeto `attack` (`big_chances_missed`, `touches_in_penalty_area`, `fouled_in_final_third`, `offsides`). Campos sem dado vêm `null`, nunca `0` — [Match stats docs](https://www.thestatsapi.com/docs/api-reference/matches/stats.md)

### Inferences
- Para um gráfico de pressão no estilo CornerPro (ataques perigosos minuto a minuto), só a TheStatsAPI documenta o insumo ao vivo neste grupo. FootyStats, football-data.org e SportsDataIO não servem para isso.
- "Ataques perigosos" é uma métrica típica de feeds de coleta para casas de apostas. Como a TheStatsAPI não diz de onde vêm os dados, a métrica dela provavelmente é revendida (inferência, não confirmada).

### Gaps
- FootyStats: não deu para confirmar se o endpoint `/match` traz campos por jogo (por exemplo `team_a_dangerous_attacks` ou `team_a_xg`), porque a documentação bloqueou a leitura (403).
- football-data.org: não está documentado se o Statistic Add-On atualiza durante o jogo, nem o atraso do placar "ao vivo" nos planos pagos.
- TheStatsAPI: frequência real de atualização da fonte (além do cache de 30 s) e cobertura do ao vivo por liga.
- DSG: nenhum campo de futebol publicado.

## 2. xG ao vivo por time ou jogador; xG só pós-jogo?

### Takeaway
Nenhum dos cinco tem xG ao vivo **confirmado sem contradição**. A documentação da TheStatsAPI lista `expected_goals` no `/live-stats`, mas o FAQ da página inicial diz que o xG "settles within 1-2 hours of the final whistle". A FootyStats só tem médias de xG. O football-data.org e a SportsDataIO não têm xG.

### Cited Findings
- [oficial] TheStatsAPI: o `/live-stats` lista `expected_goals` — [Live stats docs](https://www.thestatsapi.com/docs/api-reference/matches/live-stats.md); o FAQ diz que o xG é verificado e fecha "within 1-2 hours of the final whistle", e a página não afirma que haja xG ao vivo — [TheStatsAPI home](https://www.thestatsapi.com/) (**contradição** entre as duas páginas)
- [oficial] TheStatsAPI pós-jogo: `expected_goals` e `np_expected_goals`; a Sportmonks, concorrente, cita também npxG e xA no plano base — [Match stats docs](https://www.thestatsapi.com/docs/api-reference/matches/stats.md); [Sportmonks vs TheStatsAPI, terceiro/concorrente](https://www.sportmonks.com/football-api/alternatives/thestatsapi/)
- [oficial] FootyStats: `xg_avg` e `xg_for_avg_overall` (médias) — [FootyStats API](https://footystats.org/api/)
- [oficial] football-data.org: sem xG — [Pricing](https://www.football-data.org/pricing); [docs v4 Match](https://docs.football-data.org/general/v4/match.html)
- [oficial] SportsDataIO: sem campo de xG em TeamGame ou PlayerGame — [Data Dictionary Soccer](https://sportsdata.io/developers/data-dictionary/soccer)
- [terceiro, para comparação] Sportmonks: xG Basic (pós-jogo) de € 19 a € 99/mês e xG Advanced (ao vivo) de € 199 a € 399/mês, conforme o plano — [Sportmonks xG pricing](https://www.sportmonks.com/blogs/xg-pricing-explained/)

### Inferences
- xG ao vivo de verdade continua caro no mercado (Sportmonks a partir de ~€ 199/mês). Antes de pagar pela TheStatsAPI por causa do xG ao vivo, é preciso confirmar no teste de 7 dias se `expected_goals` vem preenchido durante o jogo nas 5 ligas.

### Gaps
- xG por jogador ao vivo: não documentado em nenhum dos cinco.
- DSG: nenhuma menção a xG.

## 3. Eventos, escalações e estatísticas de jogador ao vivo

### Takeaway
football-data.org (a partir de € 29, "Deep Data"), SportsDataIO (box score com PlayerGame) e TheStatsAPI cobrem eventos e escalações. Estatísticas de jogador ao vivo estão documentadas só na SportsDataIO (`PlayerGameStatsByDate`, `BoxScoresDelta`).

### Cited Findings
- [oficial] football-data.org: "lineups and substitutions, goal scorers, bookings/cards, squads" a partir do plano Free + Deep Data (€ 29) — [Pricing](https://www.football-data.org/pricing)
- [oficial] SportsDataIO: PlayerGame com `Shots`, `ShotsOnGoal`, `Crosses`, `Tackles` etc. em endpoints "Live & Final"; o Delta devolve só as estatísticas de jogador que mudaram nos últimos X minutos — [Soccer API docs](https://sportsdata.io/developers/api-documentation/soccer); [Data Dictionary](https://sportsdata.io/developers/data-dictionary/soccer)
- [oficial] TheStatsAPI: `/live-stats` inclui `substitutions`; alguns jogos (ligas menores, fases iniciais de copas) têm só escalação, com as estatísticas `null` — [Live stats docs](https://www.thestatsapi.com/docs/api-reference/matches/live-stats.md); [Match stats docs](https://www.thestatsapi.com/docs/api-reference/matches/stats.md)

### Gaps
- FootyStats: eventos e escalações ao vivo não confirmados (documentação bloqueada).
- DSG: nada específico publicado.

## 4. Índice de pressão ou momento pronto? Odds ao vivo de várias casas?

### Takeaway
Nenhum dos cinco documenta um índice de pressão ou de momento pronto. A TheStatsAPI anuncia odds ao vivo em todos os planos. A FootyStats tem comparação de odds no detalhe do jogo, sem indicação de ao vivo. O football-data.org tem só odds pré-jogo 1X2 (add-on de € 15).

### Cited Findings
- [oficial] TheStatsAPI: odds ao vivo listadas em todos os planos; o `/live-stats` não menciona momento — [TheStatsAPI home](https://www.thestatsapi.com/); [Live stats docs](https://www.thestatsapi.com/docs/api-reference/matches/live-stats.md)
- [oficial] football-data.org: Odds Add-On de € 15/mês, 40 competições, "pre-match home/draw/away odds" — [Pricing](https://www.football-data.org/pricing)
- [oficial, trecho] FootyStats: `odds_comparison` no endpoint de detalhe do jogo — [Match Details](https://footystats.org/api/documentations/match-details)
- [oficial] SportsDataIO: tabelas de odds com o aviso de que odds sem atualização "within the last few minutes" podem indicar problema de conexão com a casa — [Data Dictionary](https://sportsdata.io/developers/data-dictionary/soccer)
- [terceiro, para comparação] A Sportmonks vende um "Pressure Index" — [Sportmonks Pressure Index](https://sportmonks.com/football-api/football-pressure-index)

### Inferences
- Em qualquer opção deste grupo, o índice de pressão teria de ser calculado por nós (como já é a hipótese da Fase 7), com `dangerous_attacks`, finalizações e escanteios da TheStatsAPI.

### Gaps
- Quais casas a TheStatsAPI cobre nas odds ao vivo e com que atraso.

## 5. Cobertura (as 5 ligas, Brasileirão, Champions) e número total de ligas

### Takeaway
O football-data.org cobre as 6 competições já no plano grátis (12 competições). A SportsDataIO tem o Brasileirão confirmado, mas o teste grátis só libera a Champions. A FootyStats diz cobrir mais de 1.500 ligas. A TheStatsAPI cobre 150 por padrão, sem detalhe de ao vivo por liga.

### Cited Findings
- [oficial] football-data.org, grátis "Forever": Champions League, Premier League, Bundesliga, Serie A, La Liga, Serie A do Brasil, Ligue 1, Eredivisie, Primeira Liga, Championship, Copa do Mundo e Eurocopa. Planos pagos: 30, 50 e 100 competições — [Coverage](https://www.football-data.org/coverage); [Pricing](https://www.football-data.org/pricing)
- [oficial] FootyStats: "1,500+ leagues"; Hobby até 50 ligas, Serious até 150, Everything todas — [FootyStats API](https://footystats.org/api/)
- [oficial] SportsDataIO: "1,700+ competitions across 75+ sports" (todas as modalidades); o teste "only provides access to the UEFA Champions League" — [Soccer API docs](https://sportsdata.io/developers/api-documentation/soccer); Brasileirão listado na [Soccer API](https://sportsdata.io/soccer-api) (via resultado de busca)
- [oficial] TheStatsAPI: 150 competições em 100+ países, até 1.196 sob pedido; a cobertura por temporada e por tipo de dado está em `GET /coverage/leagues` — [TheStatsAPI home](https://www.thestatsapi.com/); [Match stats docs](https://www.thestatsapi.com/docs/api-reference/matches/stats.md)
- [oficial] DSG: "80 different sports", sem número de ligas de futebol — [DSG Products API](https://datasportsgroup.com/products-api/)

### Gaps
- TheStatsAPI: se `dangerous_attacks` e `expected_goals` ao vivo vêm no Brasileirão.
- football-data.org: quais competições têm o Statistic Add-On (as marcas da tabela não apareceram no texto extraído).

## 6. Histórico (minuto a minuto ou por jogo)

### Takeaway
O histórico é por jogo, não minuto a minuto, em todos os que documentam. TheStatsAPI: 10 anos. football-data.org: 10 temporadas no ML Pack Light. FootyStats: temporadas anteriores (o plano grátis só tem a Premier League antiga).

### Cited Findings
- [oficial] TheStatsAPI: "10 years of historical data", com profundidade variável por competição — [TheStatsAPI home](https://www.thestatsapi.com/); [Match stats docs](https://www.thestatsapi.com/docs/api-reference/matches/stats.md)
- [oficial] football-data.org: ML Pack Light (€ 29) com "10 seasons of history" e dados de tendência e forma — [Pricing](https://www.football-data.org/pricing)
- [oficial] FootyStats: plano grátis "PL only (old seasons)" — [FootyStats API](https://footystats.org/api/)

### Gaps
- Nenhum fornecedor deste grupo documenta séries históricas minuto a minuto (ataques perigosos por minuto). Isso impede validar a pressão contra o histórico sem acompanhar jogos ao vivo.

## 7. Preços, teste grátis e renovação automática (vistos em 24/11/2026)

### Takeaway
Preços publicados: football-data.org (€ 12 a € 199/mês, add-ons de € 15), FootyStats (£ 29,99 / £ 69,99 / £ 389,99) e TheStatsAPI (US$ 50 / US$ 129 / US$ 379). DSG e SportsDataIO só passam preço sob consulta.

### Cited Findings
- [oficial] football-data.org (EUR/mês, "VAT charges may apply"): Free € 0 (atrasado, 10/min); Free w/ Livescores € 12 (20/min); ML Pack Light € 29; Free + Deep Data € 29 (30/min); Standard € 49 (30 competições, 60/min); Advanced € 99 (50 competições, 100/min); Pro € 199 (100 competições, 120/min). Add-ons de Odds e de Statistic, € 15 cada, exigem um plano regular — [Pricing](https://www.football-data.org/pricing)
- [oficial] FootyStats (GBP/mês): Hobby £ 29,99 (50 ligas, 1.800 req/h); Serious £ 69,99 (150 ligas, 3.600 req/h); Everything £ 389,99 (todas, 4.500 req/h). Teste grátis com a EPL — [FootyStats API](https://footystats.org/api/)
- [oficial] TheStatsAPI (USD/mês): Starter US$ 50 (100 mil req/mês, 120/min); Growth US$ 129 (500 mil, 300/min); Scale US$ 379 (5 milhões, 1.000/min). Teste de 7 dias em todos os planos, "Cancel anytime". No teste, a cota é pequena e fixa, com 10% do limite por minuto — [TheStatsAPI home](https://www.thestatsapi.com/); [Match stats docs](https://www.thestatsapi.com/docs/api-reference/matches/stats.md)
- [oficial] DSG: preço "variable and depends on several factors"; "we do not offer a free tier" — [DSG Products API](https://datasportsgroup.com/products-api/)
- [oficial] SportsDataIO: preço só pelo time de vendas; teste só com a Champions League (e dados "Scrambled") — [Soccer API docs](https://sportsdata.io/developers/api-documentation/soccer)

### Inferences
- Dentro do teto de ~US$ 100/mês, só a TheStatsAPI Starter (US$ 50) traz ataques perigosos ao vivo neste grupo. O football-data.org Free + Deep Data + Statistic Add-On (~€ 44/mês) cobre eventos e estatísticas básicas, mas sem ataques perigosos e sem xG.

### Gaps
- Renovação automática: não documentada em nenhum dos cinco (a TheStatsAPI só diz "Cancel anytime").

## 8. Origem dos dados (coletor próprio, revenda, sinais de raspagem)

### Takeaway
Nenhum dos cinco diz claramente de onde vêm os dados ao vivo. A TheStatsAPI fala só em dados "Verified" e "the live feed", sem nomear a fonte. Origem não confirmada em nenhum caso.

### Cited Findings
- [oficial] TheStatsAPI: não nomeia o fornecedor de origem; fala em "Verified" — [TheStatsAPI home](https://www.thestatsapi.com/); o `/live-stats` fala em "the live feed" — [Live stats docs](https://www.thestatsapi.com/docs/api-reference/matches/live-stats.md)
- [terceiro/concorrente] A Sportmonks chama a TheStatsAPI de "newer entrant" e não descreve a origem dos dados dela — [Sportmonks vs TheStatsAPI](https://www.sportmonks.com/football-api/alternatives/thestatsapi/)
- [oficial] DSG: origem não declarada — [DSG Products API](https://datasportsgroup.com/products-api/)

### Inferences
- A combinação de `attacks`, `dangerous_attacks` e `key_passes` ao vivo, com fonte não declarada, num fornecedor novo e barato, pede cautela: pode ser revenda de um feed de coleta, ou derivado de sites de placar. Pela regra 10 do projeto, é preciso perguntar a origem e a licença por escrito antes de assinar (inferência).

### Gaps
- Origem dos dados da FootyStats, da SportsDataIO e do football-data.org: não encontrada nas páginas lidas.

## 9. Termos de uso (uso pessoal, apostas, redistribuição)

### Takeaway
Nenhum termo foi lido diretamente nesta pesquisa. A TheStatsAPI diz que todos os planos pagos permitem uso comercial e lista "betting analytics" como caso de uso. Os demais não trataram do tema nas páginas lidas.

### Cited Findings
- [oficial] TheStatsAPI: "All paid plans ... allow commercial usage"; análise de apostas aparece como caso de uso; regras de redistribuição só em /terms (não lido) — [TheStatsAPI home](https://www.thestatsapi.com/)
- [oficial] FootyStats: casos de uso "websites, machine learning, Python, academia"; nada sobre apostas na página — [FootyStats API](https://footystats.org/api/)

### Gaps
- Termos completos (`/terms`) da TheStatsAPI, da FootyStats, do football-data.org, da DSG e da SportsDataIO: não lidos. Ler antes de qualquer assinatura.

## 10. Entrega (REST por consulta vs WebSocket/push)

### Takeaway
Todos são REST por consulta (pull). Nenhum documenta WebSocket ou push.

### Cited Findings
- [oficial] TheStatsAPI: "pull-only", sem webhooks nem streams — [Live stats docs](https://www.thestatsapi.com/docs/api-reference/matches/live-stats.md)
- [oficial] DSG: "XML or JSON pull services" — [DSG Products API](https://datasportsgroup.com/products-api/)
- [oficial] SportsDataIO: consulta com intervalos recomendados (5 s a 5 min) — [Soccer API docs](https://sportsdata.io/developers/api-documentation/soccer)
- [oficial] football-data.org: só GET com token; sem push documentado — [docs v4 Match](https://docs.football-data.org/general/v4/match.html)

### Inferences
- **Resposta à pergunta central:** neste grupo, a única API que, pela documentação, poderia alimentar sozinha um gráfico de pressão no estilo CornerPro (ataques, ataques perigosos, finalizações, escanteios e talvez xG ao vivo), dentro de ~US$ 100/mês, é a **TheStatsAPI Starter (US$ 50/mês)**. Ela tem três pendências: xG ao vivo contraditório na própria documentação, origem dos dados não declarada e cobertura ao vivo das 5 ligas e do Brasileirão não confirmada. O teste de 7 dias deve verificar exatamente esses três pontos. A FootyStats não é ao vivo (atualiza a cada 20 min). O football-data.org não tem ataques perigosos nem xG. A SportsDataIO e a DSG não publicam preço e não documentam ataques perigosos nem xG.

### Gaps
- Atraso real ponta a ponta (do lance até o dado na API) não documentado por nenhum fornecedor.
