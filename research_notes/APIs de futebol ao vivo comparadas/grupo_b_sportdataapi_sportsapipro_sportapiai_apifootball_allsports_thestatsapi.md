# Grupo B: SportDataAPI, SportsAPI Pro, sportapi.ai, apifootball.com, AllSportsAPI e TheStatsAPI (pesquisa de 24/11/2026)

Notas de pesquisa. Legenda: **[oficial]** = confirmado na página ou documentação do próprio fornecedor; **[terceiro]** = fonte secundária; **[não encontrado]** = sem fonte. Todas as páginas foram lidas por ferramenta automatizada em 24/11/2026; erros HTTP estão registrados (nenhuma proteção anti-robô foi contornada).

## 1. Disponibilidade e situação de cada fornecedor

### Takeaway
Dos seis, só três puderam ser verificados nas próprias páginas: SportsAPI Pro, apifootball.com e AllSportsAPI (parcialmente). SportDataAPI, sportapi.ai e TheStatsAPI devolveram HTTP 522 (servidor de origem fora do ar atrás do Cloudflare) em 24/11/2026; da TheStatsAPI só se leu um artigo do blog no domínio `www`.

### Cited Findings
- sportdataapi.com: HTTP 522 em 24/11/2026 na página inicial — [sportdataapi.com](https://sportdataapi.com/). Uma busca não achou anúncio de encerramento; só uma listagem antiga no SourceForge cita o produto — [SourceForge](https://sourceforge.net/software/product/JsonOdds).
- sportapi.ai: HTTP 522 em 24/11/2026 — [sportapi.ai](https://sportapi.ai). A busca não achou nenhuma página do domínio. Um diretório lista um "SportAPI" (REST, ao vivo, eventos, escalações, WebSocket, OpenAPI) sem dizer o domínio; não dá para afirmar que é o mesmo serviço — [freepublicapis.com](https://www.freepublicapis.com/sportapi) (também deu 522 ao abrir).
- thestatsapi.com: HTTP 522 na página inicial e em `/football/xg` em 24/11/2026; o artigo do blog em `www.thestatsapi.com` abriu normalmente — [blog TheStatsAPI](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football).
- SportsAPI Pro: páginas inicial, `/football-stats-api` e `/terms` abriram; `/docs` deu 404 (a documentação fica em docs.sportsapipro.com, que não foi lida) — [sportsapipro.com](https://sportsapipro.com).
- apifootball.com: página inicial e `/documentation/` abriram; `/pricing/` e `/terms/` deram 404 — [apifootball.com](https://apifootball.com/).
- AllSportsAPI: página inicial e documentações abriram; `/pricing` e `/plans` deram 404 — [allsportsapi.com](https://allsportsapi.com/).

### Inferences
- O 522 pode ser instabilidade passageira, mas no SportDataAPI combina com a suspeita de serviço descontinuado. Não há confirmação; tratar como **indisponível/não confiável**.
- Um fornecedor cujo site cai durante a pesquisa é um risco para um sistema ao vivo.

### Gaps
- Nenhum anúncio oficial de encerramento do SportDataAPI foi encontrado.
- Não foi possível identificar quem opera o sportapi.ai nem o que ele oferece.

## 2. Estatísticas ao vivo por time (incluindo ataques e ataques perigosos) e latência

### Takeaway
**apifootball.com** é o único com "Attacks" e "Dangerous Attacks" confirmados na documentação, junto com finalizações dentro e fora da área, escanteios e posse, entregues por WebSocket. A AllSportsAPI usa o mesmo formato, mas a amostra truncada não mostra os ataques. A SportsAPI Pro promete atualização em 1 a 2 s e WebSocket, mas não mostra os campos de estatística da partida.

### Cited Findings
- **apifootball.com [oficial]:**
  - A amostra de `get_events` lista os `type` de estatística: "Throw In", "Free Kick", "Goal Kick", "Penalty", "Substitution", "Attacks", "Dangerous Attacks", "On Target", "Off Target", "Shots Total", "Shots On Goal", "Shots Off Goal", "Shots Blocked", "Shots Inside Box", "Shots Outside Box", "Fouls", "Corners", "Ball Possession", "Yellow Cards", "Saves", "Passes Total", "Passes Accurate". `get_statistics` tem também "Offsides", e há um array `statistics_1half` com os números do primeiro tempo — [documentação apifootball](https://apifootball.com/documentation/).
  - Frequência: a documentação recomenda chamar `get_events` com `match_live=1` "a cada minuto". O WebSocket `wss://wss.apifootball.com/livescore` (filtros `timezone`, `country_id`, `league_id`, `match_id`) empurra mudanças de placar e estatísticas. Não há número de latência — [documentação apifootball](https://apifootball.com/documentation/).
- **AllSportsAPI [oficial]:**
  - O WebSocket `wss://wss.allsportsapi.com/live_events` envia dados "every time an event appears in the live score". Os filtros são `timezone` (padrão Europe/Berlin), `countryId`, `leagueId` e `matchId`. Não há intervalo declarado — [doc socket AllSportsAPI](https://allsportsapi.com/soccer-football-socket-documentation).
  - As amostras mostram só "Shots Total", "Shots On Goal", "Shots Off Goal", "Shots Blocked", "Shots Inside Box" e "Shots Outside Box", com listas truncadas ("..."). Attacks, Dangerous Attacks, Corners e Ball Possession **não aparecem** nas amostras — [doc AllSportsAPI](https://allsportsapi.com/soccer-football-api-documentation).
- **SportsAPI Pro [oficial]:**
  - "Live updates typically reach the API within 1 to 2 seconds of the real event". Entrega por REST e WebSocket, e as mensagens do WebSocket não contam na cota — [sportsapipro.com](https://sportsapipro.com).
  - Endpoint `/v2/football/api/match/{matchId}/statistics`, sem os nomes dos campos na página. Não cita "dangerous attacks" — [Football Stats API](https://sportsapipro.com/football-stats-api).
  - A amostra ao vivo usa `homeScore.current`, `awayScore.current`, `status.description`, `tournament.name` e `startTimestamp` — [sportsapipro.com](https://sportsapipro.com).
- **TheStatsAPI [oficial, blog]:** "Live realtime odds and match stats for supported fixtures". A entrega é REST/JSON, sem WebSocket citado, sem latência declarada e sem menção a ataques perigosos — [blog TheStatsAPI](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football).
- **SportDataAPI e sportapi.ai:** [não encontrado] (sites fora do ar).

### Inferences
- apifootball.com e AllSportsAPI parecem ser **serviços irmãos**: o formato da documentação, os nomes dos parâmetros (`withPlayerStats`), o domínio `wss.*` e a amostra de "Shots Inside/Outside Box" são idênticos. É provável que tenham a mesma base de dados (não confirmado).
- "Attacks" e "Dangerous Attacks" são estatísticas típicas de coletores para casas de apostas (do tipo Betradar/Betgenius). A apifootball não diz a origem.

### Gaps
- Latência real (segundos após o lance) da apifootball e da AllSportsAPI.
- Lista completa de estatísticas da AllSportsAPI e da SportsAPI Pro.
- Em quais ligas "Dangerous Attacks" vem preenchido na apifootball (a amostra não diz a liga).

## 3. xG ao vivo (por time e por jogador)

### Takeaway
Nenhum dos seis confirma **xG ao vivo** na documentação. A TheStatsAPI tem xG por jogo, jogador e chute, mas recomenda usá-lo depois do apito final. A SportsAPI Pro tem `expectedGoals` e mapa de chutes "onde o dado é coletado". A apifootball e a AllSportsAPI não citam xG.

### Cited Findings
- **TheStatsAPI:** xG por jogo, por jogador e por chute, nas competições cobertas e em todos os planos. O artigo recomenda xG "after full time for settled analytics" e não diz se ele atualiza durante o jogo — [blog TheStatsAPI](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football). Segundo a busca, "odds e xG incluídos em todos os planos" — [comparação no site TheStatsAPI](https://www.thestatsapi.com/compare/sportmonks-alternative) (resumo de busca; a página não foi aberta).
- **SportsAPI Pro:** endpoint `/v2/football/api/match/{matchId}/shotmap`; o campo `expectedGoals` aparece só nas estatísticas de temporada do jogador. "Advanced metrics are competition-dependent rather than plan-dependent" — [Football Stats API](https://sportsapipro.com/football-stats-api).
- **apifootball.com:** a documentação não cita xG — [documentação apifootball](https://apifootball.com/documentation/).
- **AllSportsAPI:** xG não aparece — [doc AllSportsAPI](https://allsportsapi.com/soccer-football-api-documentation).

### Gaps
- Se o xG da SportsAPI Pro e da TheStatsAPI atualiza ao vivo e em quais ligas, incluindo o Brasileirão.

## 4. Eventos, escalações, estatísticas por jogador ao vivo, índice de pressão e odds ao vivo

### Takeaway
A apifootball tem eventos, escalações, estatísticas de jogador e odds ao vivo (complemento de US$ 15). A AllSportsAPI tem eventos, escalações e `OddsLive` (a página do WebSocket diz "Coming Soon" para odds, o que contradiz a outra documentação). A SportsAPI Pro cita gráfico de momento ("momentum graphs") e odds atualizadas a cada ~30 s, sem documentar os campos. Nenhum dos seis documenta um índice de pressão pronto com campos.

### Cited Findings
- **apifootball.com:**
  - `get_events` traz o objeto `lineup` (titulares, reservas, técnico, desfalques) e aceita `withPlayerStats`; `get_lineups`; `get_statistics` com `player_statistics` (minutos, nota) — [documentação](https://apifootball.com/documentation/).
  - `get_live_odds_commnets` devolve `live_odds` (name, suspended, type, value, handicap, timestamp) e `live_comments` — [documentação](https://apifootball.com/documentation/).
  - Complemento de odds: US$ 15, com 1X2, ambos marcam, mais/menos e handicap asiático de 65+ casas, odds ao vivo incluídas — [apifootball.com](https://apifootball.com/).
- **AllSportsAPI:**
  - `lineups` com `starting_lineups`, `substitutes` e `coaches`; `withPlayerStats`; endpoint Players (gols, assistências, minutos, cartões, chutes, passes, desarmes, nota; muitos campos vazios na amostra) — [doc](https://allsportsapi.com/soccer-football-api-documentation).
  - `OddsLive` com `odd_name` (ex.: "1x2 - 20 minutes"), `odd_type`, `odd_value`, `is_odd_suspended` e `odd_last_updated` — [doc](https://allsportsapi.com/soccer-football-api-documentation). Na página do socket, as odds ao vivo aparecem como "Coming Soon" — [doc socket](https://allsportsapi.com/soccer-football-socket-documentation).
- **SportsAPI Pro:**
  - Endpoints de escalações (`/match/{matchId}/lineups`) e estatísticas do jogador no jogo (`/match/{matchId}/player/{playerId}/statistics`).
  - A página menciona "momentum graphs", incidentes e odds, sem caminho nem campos.
  - Odds atualizadas "change-gated" a cada ~30 s.

  Fonte: [Football Stats API](https://sportsapipro.com/football-stats-api).
- **TheStatsAPI:** odds ao vivo "for supported fixtures" — [blog](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football).

### Inferences
- Para o gráfico de pressão, a apifootball dá a matéria-prima: "Dangerous Attacks" e "Attacks" acumulados por foto. A série minuto a minuto teria de ser montada pelo nosso coletor, que diferencia as fotos sucessivas, como o IntelliSports já faz com a API-Football.

### Gaps
- Campos do "momentum graph" da SportsAPI Pro (docs.sportsapipro.com não lido).
- Quantas casas têm odds ao vivo em cada fornecedor e se a Pinnacle está entre elas.

## 5. Cobertura de ligas

### Takeaway
apifootball: 60+ ligas no plano European (US$ 21) e 800+ no Worldwide (US$ 42). O Brasileirão não é citado explicitamente na página. SportsAPI Pro: 6.400+ competições de futebol. TheStatsAPI: 150 competições por padrão (até 1.196 a pedido), com as 5 grandes europeias e a Champions; Brasil não confirmado.

### Cited Findings
- **apifootball:**
  - Free: só Championship (Inglaterra) e Ligue 2 (França).
  - European: 60+ ligas principais, mais Champions e Europa League.
  - Worldwide e Premium: 800+ ligas.
  - A página não menciona o Brasileirão.

  Fonte: [apifootball.com](https://apifootball.com/).
- **SportsAPI Pro:** 25.000+ competições em 25+ esportes ([sportsapipro.com](https://sportsapipro.com)); 6.400+ de futebol ([Football Stats API](https://sportsapipro.com/football-stats-api)).
- **TheStatsAPI:** Premier League, La Liga, Serie A, Bundesliga, Ligue 1 e Champions; 150 competições por padrão, até 1.196 a pedido — [blog](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football).
- **AllSportsAPI:** cobertura "worldwide" genérica; a lista de ligas fica numa página não lida — [allsportsapi.com](https://allsportsapi.com/).

### Gaps
- Presença do Brasileirão Série A na apifootball (provável no plano Worldwide, não confirmado), na AllSportsAPI e na TheStatsAPI.
- Profundidade das estatísticas ao vivo por liga.

## 6. Histórico (minuto a minuto ou por jogo)

### Takeaway
Nenhum documenta histórico **minuto a minuto** de estatísticas. A apifootball e a AllSportsAPI guardam estatísticas por jogo (com o 1º tempo separado na apifootball). A TheStatsAPI guarda xG por chute, que dá o minuto de cada chute.

### Cited Findings
- apifootball: `statistics` e `statistics_1half` por jogo — [documentação](https://apifootball.com/documentation/).
- TheStatsAPI: xG por chute — [blog](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football).
- SportsAPI Pro: mapa de chutes por jogo — [Football Stats API](https://sportsapipro.com/football-stats-api).

### Gaps
- Quantas temporadas de estatísticas cada um guarda e se ataques perigosos ficam no histórico.

## 7. Preço, teste grátis e renovação

### Takeaway
Todos os confirmados cabem em US$ 100/mês:
- apifootball Worldwide (US$ 42) + odds (US$ 15) = **US$ 57/mês**;
- SportsAPI Pro Pro **US$ 45** ou Ultra **US$ 89**;
- TheStatsAPI Starter **US$ 50**.

Preços vistos em 24/11/2026.

### Cited Findings
- **apifootball.com:**
  - Free US$ 0 (180 chamadas/hora por endpoint);
  - European US$ 21/mês;
  - Worldwide US$ 42/mês (1.000/hora por endpoint);
  - Premium US$ 63/mês (ilimitado, mais previsões e notícias);
  - complemento de odds US$ 15.

  Teste de 15 dias nos planos pagos. Desconto de 5% (3 meses), 10% (6 meses) e 15% (1 ano). A moeda aparece só como "$". A renovação automática não é mencionada. Fonte: [apifootball.com](https://apifootball.com/).
- **SportsAPI Pro:**
  - Free US$ 0 (100 requisições/dia, 10/min, sem cartão, sem prazo);
  - Pro US$ 45/mês (7.500/dia, 300/min);
  - Ultra US$ 89/mês (75.000/dia);
  - Mega US$ 179/mês (150.000/dia).

  Todos os planos com todos os esportes e endpoints — [sportsapipro.com](https://sportsapipro.com). **Renovação automática** e sem reembolso, nem proporcional. Ao cancelar, volta ao Free ao fim do período; preços podem mudar com aviso de 30 dias — [termos](https://sportsapipro.com/terms).
- **TheStatsAPI:**
  - Starter US$ 50/mês (100.000 requisições/mês, 30/min);
  - Growth US$ 129;
  - Scale US$ 379.

  Sem plano grátis permanente; teste de 7 dias com todos os endpoints — [blog, atualizado em 07/05/2026](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football).
- **AllSportsAPI:** teste grátis de 14 dias. Preços não visíveis nas páginas lidas — [allsportsapi.com](https://allsportsapi.com/).

### Inferences
- Os limites da SportsAPI Pro (100, 7.500, 75.000 e 150.000 requisições/dia) copiam a escada da API-Football (Pro, Ultra e Mega), mas custam mais.
- WebSocket fora da cota (SportsAPI Pro) e 1.000 chamadas/hora (apifootball Worldwide) bastam para acompanhar vários jogos ao mesmo tempo com foto a cada minuto.

### Gaps
- Preços da AllSportsAPI.
- Política de renovação da apifootball e da TheStatsAPI.
- Preços atuais da TheStatsAPI na página oficial de preços (fora do ar).

## 8. Origem dos dados (coletor próprio ou revenda; sinais de raspagem)

### Takeaway
Nenhum dos seis declara ser coletor original. A **SportsAPI Pro tem forte sinal de redistribuir dados do Sofascore**:
- os nomes dos campos (`homeScore.current`, `startTimestamp`, `tournament.name`, `expectedGoals`, shotmap, "momentum graph") são os da API interna do Sofascore;
- os termos dizem que os dados vêm de "fontes publicamente disponíveis".

A apifootball e a AllSportsAPI não dizem a origem.

### Cited Findings
- Termos da SportsAPI Pro, seção 3: os dados vêm de "publicly available sources", processamento próprio e fornecedores licenciados; a empresa "não se apresenta como produto oficial de nenhum provedor de dados"; o Sofascore não é citado; a jurisdição não é informada — [termos SportsAPI Pro](https://sportsapipro.com/terms).
- Amostra ao vivo da SportsAPI Pro com `homeScore.current`, `status.description`, `tournament.name`, `startTimestamp` — [sportsapipro.com](https://sportsapipro.com). Métricas "onde o dado subjacente é coletado" — [Football Stats API](https://sportsapipro.com/football-stats-api).
- O Sofascore diz que não oferece API de dados para terceiros — [ajuda Sofascore](https://sofascore.helpscoutdocs.com/article/129-sports-data-api-availability) (ver também `docs/estudo-sofascore.md` do projeto). Existem raspadores públicos do Sofascore no Apify — [Apify superapis/sofascore](https://apify.com/superapis/sofascore.md) [terceiro].
- apifootball: a página não cita a origem dos dados ao vivo; só diz que o conteúdo de notícias é sintetizado por IA — [apifootball.com](https://apifootball.com/).
- TheStatsAPI e AllSportsAPI: origem não declarada nas páginas lidas.

### Inferences
- **SportsAPI Pro: altíssima probabilidade de ser um proxy do Sofascore.** O esquema JSON é idêntico, o momentum graph e o shotmap são recursos característicos do Sofascore, a cobertura é de 25 esportes e milhares de competições e os termos falam em "fontes publicamente disponíveis". Isso não é prova. Mas usar essa API seria, na prática, usar dados raspados do Sofascore, o que o projeto já vetou (regra 10 e `docs/estudo-sofascore.md`), além do risco de o serviço quebrar com bloqueios.
- A apifootball e a AllSportsAPI têm o perfil de revenda de feed de odds e de livescore ("Dangerous Attacks", 65+ casas), sem declarar a licença.

### Gaps
- Origem dos dados da apifootball, da AllSportsAPI e da TheStatsAPI. Seria preciso perguntar diretamente.

## 9. Termos de uso (uso pessoal, apostas, redistribuição)

### Takeaway
Só os termos da SportsAPI Pro puderam ser lidos. Eles permitem uso comercial e "sua própria análise de apostas", e proíbem redistribuir e republicar dados brutos. Os termos da apifootball (link no rodapé) e da AllSportsAPI não foram lidos (404 no caminho tentado).

### Cited Findings
- **SportsAPI Pro:**
  - seção 4: "your own wagering analysis" é uso interno permitido;
  - proibidos: revender, redistribuir, sublicenciar, republicar publicamente, espelho e feed público, compartilhar chaves;
  - permitido publicar insights agregados e saídas de modelos;
  - seção 6: proíbe uso ilegal.

  Fonte: [termos](https://sportsapipro.com/terms). Planos pagos incluem uso comercial — [Football Stats API](https://sportsapipro.com/football-stats-api).
- **apifootball:** há um link "Terms of Use" no rodapé, mas `/terms/` deu 404 — [apifootball.com](https://apifootball.com/).

### Inferences
- Com a MP 1.394/2026, a cláusula de "análise de apostas" não muda nada para um estudo pessoal no papel. O problema da SportsAPI Pro é a origem provável dos dados, não os termos.

### Gaps
- Termos da apifootball, da AllSportsAPI e da TheStatsAPI.

## 10. Entrega (REST × WebSocket) e conclusão para um sistema tipo CornerPro

### Takeaway
Para um CornerPro pessoal até US$ 100/mês, a **apifootball.com Worldwide (US$ 42, ou US$ 57 com odds)** é a única do grupo com "Attacks" e "Dangerous Attacks" documentados, WebSocket e teste de 15 dias. Faltam:
- xG ao vivo;
- índice de pressão pronto;
- origem dos dados declarada;
- confirmação do Brasileirão.

A SportsAPI Pro é tecnicamente atraente (1–2 s, WebSocket, momentum, xG), mas tem forte indício de ser proxy do Sofascore e deve ser descartada pelas regras do projeto. A TheStatsAPI serve mais para xG depois do jogo do que para ao vivo. SportDataAPI e sportapi.ai estão fora do ar e não são verificáveis.

### Cited Findings
- apifootball: WebSocket `wss://wss.apifootball.com/livescore` e REST — [documentação](https://apifootball.com/documentation/).
- AllSportsAPI: WebSocket `wss://wss.allsportsapi.com/live_events` e REST — [doc socket](https://allsportsapi.com/soccer-football-socket-documentation).
- SportsAPI Pro: REST e WebSocket fora da cota — [sportsapipro.com](https://sportsapipro.com).
- TheStatsAPI: só REST/JSON — [blog](https://www.thestatsapi.com/blog/thestatsapi-vs-api-football).

### Inferences
- Próximo passo sugerido: usar o teste de 15 dias da apifootball para checar quatro coisas:
  - se "Dangerous Attacks" vem preenchido nas 5 ligas e no Brasileirão;
  - a latência real contra a TV;
  - a origem dos dados (perguntar ao suporte);
  - os termos completos.

  Antes, perguntar o mesmo à AllSportsAPI, que parece ser serviço irmão.

### Gaps
- Latência medida de forma independente de qualquer um dos seis.
- Avaliações independentes de qualidade (nenhuma encontrada nesta pesquisa).
