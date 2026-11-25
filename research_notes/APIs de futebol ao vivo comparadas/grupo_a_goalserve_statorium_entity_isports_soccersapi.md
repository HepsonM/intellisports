# Grupo A: Goalserve, Statorium, Entity Sport, iSports API e SoccersAPI (ao vivo, para um sistema pessoal no estilo CornerPro)

Pesquisa feita em 24/11/2026. Os preços abaixo foram vistos nessa data, salvo indicação.
Legenda:
- **[oficial]**: página ou documentação do próprio fornecedor.
- **[terceiro]**: agregador, avaliação ou blog de outra empresa.
- **[não encontrado]**: a informação não apareceu.

**Acesso automatizado bloqueado ou falho (registrado, sem tentativa de contornar):**
- statorium.com: HTTP 520/522 em todas as páginas (pricing, football-api, documentação).
- soccersapi.com/page/pricing: HTTP 522. A home e a documentação abriram.
- isportsapi.com/en/pricing.html: 404, assim como páginas de produto antigas.
- entitysport.com/football-api-pricing/: 404. A documentação doc.entitysport.com não mostrou a seção de futebol.

## 1. Estatísticas de time ao vivo e frequência/latência (finalizações, escanteios, posse, cartões, ATAQUES e ATAQUES PERIGOSOS)

### Takeaway
Só a **SoccersAPI** tem `attacks`, `dangerous_attacks` e `xg` com nomes de campo e valores de exemplo na própria documentação, mas não publica a latência. A **Goalserve** cita "Attacks/Dangerous attacks" no marketing, porém a amostra oficial do feed de estatísticas não traz esses campos. Statorium, Entity Sport e iSports não mostram ataques perigosos.

### Cited Findings

**SoccersAPI**
- **[oficial]** A especificação OpenAPI oficial (v2.2) traz o bloco `stats` por time (`team_id`), obtido com `include=stats` (ex.: `fixtures?t=info&id=XXXX&include=events,stats`). Os campos são:
  - `key_passes`, `passing_accuracy`, `fouls`, `injuries`, `corners`, `crosses`, `crossing_accuracy`, `offsides`;
  - `shots_total`, `shots_on_target`, `shots_off_target`, `shots_blocked`;
  - `possessiontime`, `possessionpercent`;
  - `yellowcards`, `yellowredcards`, `redcards`, `substitutions`;
  - `goal_kick`, `goal_attempts`, `free_kick`, `throw_in`, `ball_safe`, `goals`, `penalties`;
  - `attacks`, `dangerous_attacks`, `action_areas`, `xg`.

  — [SoccersAPI OpenAPI](https://docs.soccersapi.com/openapi.yaml)
- **[oficial]** Há exemplos com valores na mesma especificação:
  - um jogo "Inplay" com `attacks: '134'`, `dangerous_attacks: '68'` e `xg: null`;
  - outro jogo com `attacks: '58'`, `dangerous_attacks: '23'` e `xg: '2.96'`.

  Não há campo de finalizações dentro da área. — [SoccersAPI OpenAPI](https://docs.soccersapi.com/openapi.yaml)
- **[oficial]** Não há frequência de atualização nem latência publicadas: a home não as informa e a especificação não as menciona. A especificação só diz que as escalações não trazem estatísticas por jogador por padrão "to avoid latency". — [SoccersAPI home](https://soccersapi.com/); [OpenAPI](https://docs.soccersapi.com/openapi.yaml)

**Goalserve**
- **[oficial]** A página do produto "Live game stats API" lista "Corners total", "Possession pct", "Attacks/Dangerous attacks" e "Yellow/red cards". Não traz nomes de campo. — [Goalserve football API, description/5](https://goalserve.com/en/sport-data-feeds/football-api/description/5)
- **[oficial]** A amostra oficial do feed Live Stats (final da Copa de 2022) traz no bloco `stats` de `localteam`/`visitorteam`:
  - `corners` (`total`, `total_h1`, `total_h2`);
  - `fouls`, `offsides`, `passes` (`accurate`, `total`);
  - `possestiontime` (grafado assim no feed), `redcards`, `yellowcards`, `saves`;
  - `shots` (`total`, `ongoal`, `offgoal`, `blocked`, `insidebox`, `outsidebox`).

  **Sem `attacks`, `dangerous_attacks` nem `xg` na amostra.** — [Goalserve sample/5](https://www.goalserve.com/en/sport-data-feeds/soccer-api/sample/5)
- **[oficial]** As estatísticas por jogador na amostra incluem `shots_total`, `shots_on_goal`, `keyPasses`, `big_chance_created`, `big_chance_missed`, `rating`, `duelsWon`, `tackles` e `minutes_played`, entre outros. — [Goalserve sample/5](https://www.goalserve.com/en/sport-data-feeds/soccer-api/sample/5)
- **[oficial]** As frequências de atualização divergem entre páginas:

  | Dado | Atualização declarada | Página |
  |---|---|---|
  | Placar ao vivo | "Refresh time 2-5 seconds" | description/5 |
  | Odds e match tracker | "every 1 second" | description/5 |
  | Placar | "every 2-4 seconds" | live-game-stats |
  | Estatísticas de jogador | a cada 20 s | página de preços |
  | Escalações | 45–60 s antes do início | página de preços |

  Não há número específico para as estatísticas de time. — [description/5](https://goalserve.com/en/sport-data-feeds/football-api/description/5); [live-game-stats](https://www.goalserve.com/en/sport-data-feeds/soccer-api/live-game-stats); [preços](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices)
- **[oficial]** A página de amostras descreve o match tracker com "possession, corners and cards" e "game state updates" como "dangerous attack, throw in, shot". — [Goalserve all-samples](https://www.goalserve.com/en/sport-data-feeds/all-samples)

**Entity Sport**
- **[oficial]** A página do produto lista estatísticas de jogador na partida (chutes, passes, desarmes, notas). Não menciona ataques, ataques perigosos ou escanteios.
- **[oficial]** A empresa afirma latência de placar "<1s" e entrega por WebSocket em menos de 1 segundo.

  — [Entity Sport Football API](https://www.entitysport.com/football-api/)

**iSports API**
- **[oficial]** A página de promoção diz que todos os planos de futebol trazem livescores com status, placar, escanteios e cartões, e "events and stats" com chutes, chutes no alvo e passes-chave. Na La Liga, esses três últimos não vêm. — [iSports promoção](https://www.isportsapi.com/en/promotion.html)
- **[oficial]** A página do produto "Football - Stats" (16 endpoints) não lista ataques, ataques perigosos, posse nem xG, nem informa a frequência ao vivo. — [iSports Football Stats](https://www.isportsapi.com/products/detail/football-api-product-48.html)
- **[oficial]** No trial, o ao vivo tem cerca de 2 minutos de atraso. — [iSports FAQ trial](https://www.isportsapi.com/faq/free-trial-20.html)
- **[terceiro]** Latência típica "under 10 seconds", segundo um guia de desenvolvedor de terceiros citado na busca, sem verificação. — (snippet de busca, fonte não identificada com clareza; tratar como não confirmado)

**Statorium**
- **[oficial, via snippet de busca; site fora do ar para leitura]** Os placares ao vivo são "collected manually by its scouts from different video and web based sources", com checagens manuais e automáticas. A documentação cita estatísticas de eventos por jogador (gols, assistências, gols contra, pênaltis, amarelos). — [Statorium football API](https://statorium.com/football-api) (snippet); [Statorium documentação](https://statorium.com/football-api-documentation) (snippet)

### Inferences
- Para um gráfico de pressão no estilo CornerPro, que depende de ataques perigosos minuto a minuto, só a SoccersAPI documenta o campo de forma verificável. A Goalserve promete, mas a amostra não confirma.
- Nenhum dos cinco publica a latência específica das estatísticas de time, só a do placar.
- A coleta manual a partir de "video and web based sources" da Statorium sugere latência maior e poucas estatísticas de time.

### Gaps
- Frequência de atualização do bloco `stats` da SoccersAPI.
- Confirmação de que `dangerous_attacks` vem preenchido nas 5 ligas e no Brasileirão.
- Nomes de campo de ataques na Goalserve: a página de documentação documentation.goalserve.com não foi lida.
- Campos de estatísticas de time da Entity Sport, porque a documentação de futebol não carregou.
- Campos ao vivo da Statorium, porque o site estava fora do ar.

## 2. xG ao vivo por time e por jogador; só pós-jogo? Quais ligas?

### Takeaway
A SoccersAPI tem o campo `xg` por time, mas o exemplo ao vivo traz `null`; não está claro se é ao vivo. A Entity Sport anuncia xG por chute, jogador, time e partida em mais de 100 ligas (sem dizer se é ao vivo), só em planos a partir de US$ 250. Goalserve, iSports e Statorium não mostram xG.

### Cited Findings
- **[oficial] SoccersAPI:** campo `xg` no bloco `stats` por time; no exemplo "Inplay" vem `xg: null`, em outro jogo `xg: '2.96'`. Não encontrei xG por jogador. — [SoccersAPI OpenAPI](https://docs.soccersapi.com/openapi.yaml)
- **[oficial] Entity Sport:** "shot-level expected goals per player, team, and match across 100+ leagues", além de xA, xGOT e mapas de calor. — [Entity Sport Football API](https://www.entitysport.com/football-api/)
- **[oficial] Goalserve:** nem a página de produto nem a amostra de estatísticas mencionam xG. — [description/5](https://goalserve.com/en/sport-data-feeds/football-api/description/5); [sample/5](https://www.goalserve.com/en/sport-data-feeds/soccer-api/sample/5)
- **[oficial] iSports:** xG não aparece nas páginas de produto e de promoção. — [iSports promoção](https://www.isportsapi.com/en/promotion.html)
- **[terceiro] Statorium:** busca sem evidência de xG. — (resultado da busca; site oficial inacessível)

### Inferences
- O `null` no jogo ao vivo da SoccersAPI sugere que o xG pode ser preenchido só depois do jogo ou só em algumas ligas. Precisa ser testado no trial.

### Gaps
- Se o xG da SoccersAPI e o da Entity Sport são ao vivo ou pós-jogo, e em quais ligas.

## 3. Eventos, escalações e estatísticas por jogador ao vivo

### Takeaway
Os cinco oferecem eventos e escalações em algum nível. Goalserve e Entity Sport têm estatísticas detalhadas por jogador. Na SoccersAPI, as estatísticas por jogador vieram vazias nos testes que a própria documentação relata.

### Cited Findings
- **[oficial] SoccersAPI:**
  - os datasets "Lineups, events, commentary, sidelined" estão nos planos Free, Standard e World Cup;
  - "Player Stats by Match ID" existe;
  - uma nota de verificação diz que `t=match_lineups&include=stats` "returned no per-player statistics on the matches tested".

  — [Planos SoccersAPI](https://docs.soccersapi.com/guides/plans-and-data-access/); [OpenAPI](https://docs.soccersapi.com/openapi.yaml)
- **[oficial] Goalserve:**
  - escalações e formações ao vivo, de 45 a 60 s antes do início;
  - "detailed live player stats" a cada 20 s;
  - `commentaries` e `player_stats` na amostra.

  — [Preços Goalserve](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices); [sample/5](https://www.goalserve.com/en/sport-data-feeds/soccer-api/sample/5)
- **[oficial] Entity Sport:** endpoints Live Score, Player, Roster e Fantasy; dados de jogador na partida (chutes, passes, desarmes, notas). — [Entity Sport](https://www.entitysport.com/football-api/)
- **[oficial] iSports:** "lineups/injuries", "player stats" e "events and stats" nos planos de liga. — [iSports promoção](https://www.isportsapi.com/en/promotion.html)
- **[terceiro] Statorium:** escalações e estatísticas de jogador e time, segundo um catálogo de terceiros na busca; eventos por jogador, segundo a documentação (snippet). — [apis.io Statorium](https://apis.io/providers/statorium/)

### Gaps
- Latência dos eventos (gol, cartão) em cada fornecedor.
- Estatísticas por jogador da Statorium ao vivo.

## 4. Índice de pressão/momento pronto? Odds ao vivo de várias casas?

### Takeaway
Nenhum dos cinco documenta um índice de pressão ou momento pronto. Odds ao vivo:
- Entity Sport: 30+ casas, mas só no plano de US$ 250.
- SoccersAPI: pacote Odds com `odds_inplay`.
- Goalserve: odds ao vivo de baixa latência, no pacote completo de US$ 550.
- iSports: não aparece nos planos listados.

### Cited Findings
- **[oficial] Índice de pressão:** nenhuma das páginas e especificações lidas cita "pressure", "momentum" ou índice equivalente. O mais próximo:
  - SoccersAPI: os campos `action_areas` e `ball_safe`;
  - Goalserve: o "Live Match Tracker", com estados "dangerous attack, throw in, shot" atualizados a cada 1 s.

  — [OpenAPI SoccersAPI](https://docs.soccersapi.com/openapi.yaml); [Goalserve all-samples](https://www.goalserve.com/en/sport-data-feeds/all-samples)
- **[oficial] SoccersAPI:**
  - include `odds_inplay` nos livescores e na operação `match_oddsinplay`;
  - filtro `bookmaker_ids`;
  - pacote Odds separado, "from €50/mo";
  - mercados: 1X2, linha de gols, handicap asiático, primeiro tempo, escanteios asiáticos e resultado no intervalo.

  — [SoccersAPI home](https://soccersapi.com/); [OpenAPI](https://docs.soccersapi.com/openapi.yaml)
- **[oficial] Goalserve:**
  - "Low Latency Inplay Odds";
  - odds pré-jogo de 20+ casas, com atualização a cada 30 s;
  - "connects your platform with 18 of the world's leading bookmakers";
  - WebSocket de odds ao vivo como add-on de US$ 200/mês, que exige o Full Package.

  — [Preços Goalserve](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices); [description/5](https://goalserve.com/en/sport-data-feeds/football-api/description/5)
- **[oficial] Entity Sport:** "60+ bookmakers for prematch" e "30+ bookmakers for in play". — [Entity Sport](https://www.entitysport.com/football-api/)
- **[oficial] iSports:** os planos de futebol da promoção não listam odds ao vivo. O "Historical Database" tem índices (handicap asiático, 1X2, mais/menos). — [iSports promoção](https://www.isportsapi.com/en/promotion.html)

### Inferences
- O índice de pressão terá de ser calculado pelo próprio sistema, a partir de `dangerous_attacks`, chutes e escanteios, como já está planejado no IntelliSports.

### Gaps
- Lista de casas e latência das odds ao vivo da SoccersAPI.
- Se a Statorium tem odds.

## 5. Cobertura (Premier League, Serie A, La Liga, Bundesliga, Brasileirão, Champions; total de ligas)

### Takeaway
SoccersAPI ("1,000+") e Goalserve (400+ a 1.000+) anunciam cobertura ampla; iSports anuncia 2.000+ ligas, mas só vende as 5 ligas europeias como planos fixos. A Entity Sport **não cita o Brasileirão**. Nenhum confirmou o Brasileirão ao vivo com ataques perigosos.

### Cited Findings
- **[oficial] SoccersAPI:** "1,000+" ligas e competições; plano grátis com 3 ligas à escolha; planos Standard de "Soccer API 3" a "Soccer API +1000". A lista oficial de cobertura não foi lida. — [SoccersAPI home](https://soccersapi.com/); [Planos](https://docs.soccersapi.com/guides/plans-and-data-access/)
- **[oficial] Goalserve:** números conflitantes entre páginas:
  - "400+ football leagues in live data coverage" e "more than 1000 leagues" (description/5);
  - 400+ e "more than 500" (página de preços).

  — [description/5](https://goalserve.com/en/sport-data-feeds/football-api/description/5); [preços](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices)
- **[oficial] Entity Sport:**
  - cita Premier League, La Liga, Bundesliga, Serie A, Ligue 1, MLS, Copa do Mundo, Eredivisie, Primeira Liga, CAF e CONMEBOL;
  - **Brasileirão não listado**;
  - ligas por plano: Starter 10, Pro 35, Elite 65+, Gold 100+.

  — [Entity Sport](https://www.entitysport.com/football-api/)
- **[oficial] iSports:**
  - planos por liga: Premier League, La Liga, Serie A, Bundesliga e Ligue 1 (US$ 49 cada), "European Top Leagues" (US$ 149) e "European Top Cups" (US$ 99);
  - Brasileirão só em "Need More?" (falar com vendas);
  - o site diz "1600+" e "2,000+" ligas em páginas diferentes.

  — [iSports promoção](https://www.isportsapi.com/en/promotion.html); [iSports Football Stats](https://www.isportsapi.com/products/detail/football-api-product-48.html)
- **[terceiro] Statorium:**
  - "more than 200 football leagues" (snippet da página oficial);
  - planos "Football 1 / 9 / 25 / 100+ Leagues";
  - lista de ligas não verificada.

  — [PricingSaaS Statorium](https://pricingsaas.com/companies/statorium)

### Gaps
- Confirmação ao vivo, liga a liga, do Brasileirão e da Champions em cada fornecedor. As listas de cobertura não foram lidas ou estavam inacessíveis.

## 6. Histórico (minuto a minuto ou por jogo)

### Takeaway
Goalserve (estatísticas desde 2016) e iSports (banco histórico de 20 anos, preço sob consulta) oferecem histórico por jogo. Nenhum documenta histórico minuto a minuto de ataques perigosos.

### Cited Findings
- **[oficial] Goalserve:** resultados "since 2006" e estatísticas detalhadas de jogador e time "from 2016". Outra página diz "Historical Data Since 2010". — [description/5](https://goalserve.com/en/sport-data-feeds/football-api/description/5); [live-game-stats](https://www.goalserve.com/en/sport-data-feeds/soccer-api/live-game-stats)
- **[oficial] iSports:** "Historical Database", com 20 anos, 2.000+ ligas, estatísticas e índices (handicap asiático, 1X2, mais/menos); "Contact Sales". — [iSports promoção](https://www.isportsapi.com/en/promotion.html)
- **[oficial] SoccersAPI:** os datasets "Statistics, head to head, leaders" estão nos planos Free e Standard. A profundidade histórica não é informada. — [Planos](https://docs.soccersapi.com/guides/plans-and-data-access/)

### Gaps
- Profundidade histórica da SoccersAPI e da Entity Sport.
- Existência de série temporal minuto a minuto, que a especificação da SoccersAPI só mostra como totais.

## 7. Preço por plano, teste grátis e renovação automática

### Takeaway
- **iSports:** a opção mais barata para as 5 ligas europeias, US$ 149/mês (ou US$ 49 por liga), mas sem ataques perigosos nem Brasileirão no plano fixo.
- **SoccersAPI:** a única com ataques perigosos documentados, a partir de ~€ 40/mês num exemplo; o preço exato por número de ligas não foi lido (página de preços fora do ar).
- **Goalserve:** US$ 200 a 550/mês.
- **Entity Sport:** US$ 250+.
- **Statorium:** preço de futebol não divulgado.

### Cited Findings

**SoccersAPI [oficial, home; vista em 24/11/2026]**
- Preço por número de ligas e faixa de requisições (Basic/Advanced/Premium). Exemplo: "€40/mo for 4,000 requests per hour".
- Grátis: 3 ligas e 100 requisições/dia, sem cartão.
- World Cup a partir de € 30/mês; Odds a partir de € 50/mês; Broadcast a partir de € 60/mês.
- Anual com 20% de desconto; primeiro mês pago com 50% de desconto; preços em EUR sem IVA.
- Trial de 7 dias em todos os planos.
- Renovação automática não informada.

— [SoccersAPI home](https://soccersapi.com/)

**SoccersAPI [terceiro]** Um comentário de desenvolvedor no dev.to chama o serviço de "super expensive" (opinião isolada, sem data clara). — [dev.to](https://dev.to/dan4v/comment/k6fj)

**Goalserve [oficial, página de preços, vista em 24/11/2026; moeda "$" sem código]**

| Plano | 1 mês | 6 meses | 12 meses |
|---|---|---|---|
| Soccer Live Score | US$ 150 | US$ 800 | US$ 1.000 |
| Soccer Live Game Stats | US$ 200 | US$ 900 | US$ 1.500 |
| Full Stats Package (sem odds) | US$ 300 | US$ 1.500 | US$ 2.500 |
| Full Soccer Package | US$ 550 | US$ 2.550 | US$ 3.100 |
| Add-on WebSocket | US$ 200 | — | — |

O add-on de WebSocket exige o Full Package.

- Trial de 30 dias "full access".
- Termos (atualizados em 30/11/2020): renovação automática ("automatically renew under the exact same conditions unless You cancel it"); o trial vira assinatura paga se não for cancelado; "paid Subscription fees are non-refundable".

— [Preços Goalserve](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices); [Termos Goalserve](https://www.goalserve.com/en/terms-and-conditions)

**Entity Sport [oficial, vista em 24/11/2026]**

| Plano | Mensal | Anual |
|---|---|---|
| Developer | grátis | grátis |
| Starter (10 ligas) | US$ 250 | US$ 2.500 |
| Pro (35 ligas) | US$ 450 | US$ 4.500 |
| Elite (65+ ligas) | US$ 750 | US$ 7.500 |
| Gold (100+ ligas) | US$ 1.600 | US$ 16.000 |

O Developer dura 15 dias, sem cartão, com 2.000 chamadas e só Ligue 1 e Eredivisie. A renovação automática não foi verificada.

— [Entity Sport](https://www.entitysport.com/football-api/)

**iSports [oficial, vista em 24/11/2026]**
- Planos fixos:

  | Plano | Preço |
  |---|---|
  | European Top Leagues | US$ 149/mês |
  | European Top Cups | US$ 99/mês |
  | Cada liga (Premier League, La Liga, Serie A, Bundesliga, Ligue 1) | US$ 49/mês |

  Promoção "$49 per Top league" com contagem regressiva de 14 dias e sem data final.
- "Football - Stats": US$ 299/mês, US$ 799/trimestre e US$ 2.699/ano.
- Trial de 15 dias, sem cartão, com 200 chamadas/dia por esporte e ~2 min de atraso no ao vivo; não cobra sozinho ao acabar.
- Os termos dizem: "This is an auto-renewing subscription" e "we do not accept refund requests for any reason".

— [iSports promoção](https://www.isportsapi.com/en/promotion.html); [Football Stats](https://www.isportsapi.com/products/detail/football-api-product-48.html); [FAQ trial](https://www.isportsapi.com/faq/free-trial-20.html); [Termos iSports](https://www.isportsapi.com/en/home/terms.html)

**Statorium [terceiro, PricingSaaS, tabela de 23/11/2026]**
- "Football 100+ Leagues Basic/Premium": "Contact".
- "Football 1/9/25 Leagues": sem preço exibido.
- Outros esportes vão de US$ 19 a 199/mês; o anual custa 10× o mensal.
- Um snippet de busca da página oficial cita ~€ 39/mês (placar sem estatísticas de jogador) e € 49–69/mês (com estatísticas de jogador), sem deixar claro se é futebol.

— [PricingSaaS Statorium](https://pricingsaas.com/companies/statorium); [Statorium pricing](https://statorium.com/pricing) (inacessível, só snippet)

### Inferences
- Dentro do teto de ~US$ 100/mês, só cabem a SoccersAPI (provavelmente, a depender do número de ligas, cujo preço exato não foi lido) e a iSports (sem ataques perigosos). Goalserve e Entity Sport ficam acima.

### Gaps
- Preço exato da SoccersAPI para 5 a 6 ligas e para os planos Advanced/Premium.
- Preço de futebol da Statorium.
- Renovação automática da SoccersAPI e da Entity Sport.

## 8. Origem dos dados (coletor próprio × revenda; sinais de raspagem)

### Takeaway
Só a iSports e a Statorium admitem coleta humana. A Goalserve declara uma mistura de coleta própria e troca com outros provedores. SoccersAPI e Entity Sport não dizem a origem. Nenhum sinal explícito de raspagem de casas ou do Sofascore/Flashscore foi encontrado, mas a Statorium coleta de "web based sources".

### Cited Findings
- **[oficial] Goalserve:** dados agregados por "live stadium and TV reporting, statistical data collection, and data exchange with other providers"; fundada em 2005, com "three independent data centres". — [Goalserve terms/FAQ](https://www.goalserve.com/en/terms); [description/5](https://goalserve.com/en/sport-data-feeds/football-api/description/5)
- **[oficial] iSports:** "the data are fed by humans and that they are liable to various kinds of errors". — [Termos iSports](https://www.isportsapi.com/en/home/terms.html)
- **[oficial, snippet] Statorium:** "collected manually by its scouts from different video and web based sources". — [Statorium football API](https://statorium.com/football-api)
- **[oficial] SoccersAPI e Entity Sport:** as páginas lidas não dizem a origem. — [SoccersAPI](https://soccersapi.com/); [Entity Sport](https://www.entitysport.com/football-api/)

### Inferences
- "Web based sources" e "data exchange with other providers" deixam aberta a possibilidade de os dados virem de terceiros. Para a regra 10 do projeto, vale perguntar por escrito a origem antes de assinar.

### Gaps
- Origem dos ataques perigosos da SoccersAPI (scout próprio ou revenda).

## 9. Termos: uso pessoal, restrições ligadas a apostas, redistribuição

### Takeaway
Nenhum dos termos lidos proíbe o estudo pessoal nem o uso ligado a apostas; Goalserve e Entity Sport inclusive vendem para casas de apostas. A redistribuição não aparece nos termos da Goalserve e da iSports. Os termos da SoccersAPI, da Entity Sport e da Statorium não foram lidos.

### Cited Findings
- **[oficial] Goalserve:**
  - exige 18+;
  - não trata de redistribuição nem de apostas;
  - não garante a exatidão ("cannot and do not guarantee the accuracy");
  - responsabilidade limitada ao valor pago ou US$ 100;
  - "soccer betting" aparece como caso de uso.

  — [Termos Goalserve](https://www.goalserve.com/en/terms-and-conditions); [Preços](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices)
- **[oficial] iSports:**
  - conta individual, que não pode ser compartilhada;
  - não trata de redistribuição;
  - não cita apostas, exceto ao isentar-se de perdas de "winnings".

  — [Termos iSports](https://www.isportsapi.com/en/home/terms.html)
- **[oficial] SoccersAPI:** a home só traz links para os Terms of Service e não os resume; a documentação tem uma tag "Betting" (catálogo de mercados). — [SoccersAPI](https://soccersapi.com/); [OpenAPI](https://docs.soccersapi.com/openapi.yaml)

### Gaps
- Termos completos da SoccersAPI, da Entity Sport e da Statorium.

## 10. Entrega (REST × WebSocket/push)

### Takeaway
SoccersAPI, iSports e Statorium (JSON) entregam por REST, com polling. Goalserve só tem push (WebSocket) para odds, num add-on de US$ 200 sobre o pacote de US$ 550. A Entity Sport só oferece WebSocket a partir do Gold (US$ 1.600).

### Cited Findings
- **[oficial] SoccersAPI:**
  - REST em `https://api.soccersapi.com/v2.2/`;
  - o saldo de requisições vem em `meta.requests_left`, e o excesso devolve `429`;
  - WebSocket não é mencionado.

  — [OpenAPI](https://docs.soccersapi.com/openapi.yaml)
- **[oficial] Goalserve:** XML e JSON; WebSocket só para odds ao vivo, como add-on do Full Package. — [Preços](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices)
- **[oficial] Entity Sport:** REST JSON em todos os planos; WebSocket a partir do Gold; fluxo prioritário no Enterprise. — [Entity Sport](https://www.entitysport.com/football-api/)
- **[oficial] iSports:** o formato de entrega não aparece na página de produto. — [Football Stats](https://www.isportsapi.com/products/detail/football-api-product-48.html)
- **[terceiro] Statorium:** JSON (snippet). — [Statorium football API](https://statorium.com/football-api)

### Inferences
- **Conclusão para a decisão:** dos cinco, só a **SoccersAPI** tem chance de, sozinha e dentro de ~US$ 100/mês, alimentar um gráfico de pressão com ataques perigosos por polling REST. É preciso validar no trial de 7 dias:
  - a latência;
  - se `dangerous_attacks` e `xg` vêm preenchidos nas 5 ligas e no Brasileirão;
  - o preço exato;
  - os termos e a origem dos dados.

  Os outros quatro não servem: a Goalserve é cara e não confirma ataques perigosos na amostra; a Entity Sport é cara e não cita o Brasileirão; a iSports não tem ataques perigosos nem Brasileirão nos planos fixos; a Statorium tem coleta manual, preço não divulgado e site fora do ar.

### Gaps
- A latência real de todos só pode ser medida em teste.
