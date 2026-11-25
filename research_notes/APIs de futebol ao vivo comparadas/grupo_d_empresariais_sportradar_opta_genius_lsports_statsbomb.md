# Grupo D: fornecedores empresariais e oficiais (Sportradar/Betradar, Stats Perform/Opta, Genius Sports, LSports, Hudl StatsBomb)

Pesquisa de 24/11/2026. Legenda: **[confirmado]** = lido em fonte primária (documentação ou termos do fornecedor);
**[relatado]** = fonte secundária ou trecho de busca não aberto; **[não encontrado]** = não localizado nesta pesquisa.
Algumas páginas da Stats Perform devolveram 403 (bloqueio); não houve tentativa de contornar.

## 1. Quais dados ao vivo cada fornecedor tem (ataques, ataques perigosos, posse, finalizações, xG, eventos, escalações, estatísticas por jogador, odds ao vivo)

### Takeaway
Só a Sportradar tem documentação pública detalhada: o feed para casas de apostas (Live Data, XML) traz "Attack" (1126),
"Dangerous attack" (1029), "Ball safe" (1030) e posse (110); a API de desenvolvedor (Soccer v4 / Soccer Extended) traz
`match_situation.status` com `safe`/`attack`/`dangerous` e `xg_value` por finalização (Extended). A LSports documenta
"Attacks" (4) e "Dangerous Attacks" (5) como incidentes de futebol. Opta, Genius e StatsBomb não publicam campos ao vivo
equivalentes de forma aberta.

### Cited Findings
**Sportradar / Betradar**
- [confirmado] Feed **Live Data** (XML, Sportradar) de futebol: evento "Attack" (id 1126), "Dangerous attack" (id 1029,
  definido como o time entrar na zona de "dangerous attack" na metade adversária), "Ball safe" (id 1030, time controla a
  bola na própria metade), "Possession" (id 110, só enviado se habilitado pela configuração 17, para iScout e cobertura
  mais profunda), "Shot on target" (155), "Shot off target" (156), "Shot blocked" (172), "Goal keeper save" (157);
  contagem de ataques no elemento da partida via configuração 16. Fontes da coleta listadas: Hardphone, hScout, External
  Feed, iScout e XSA; níveis BC (basic coverage) e DC (deeper coverage). O feed também tem eventos `betstart`/`betstop`
  (sinal de que é produto para casas). xG não aparece nesse feed — [Sportradar Live Data: soccer](https://docs.sportradar.com/live-data/introduction/information-per-sport/soccer)
- [confirmado] Definições na documentação de estatísticas de time da Sportradar: "Attack" = passes ou conduções "into the
  opponents half" pelo time com a posse; "Dangerous attack" = cenários como "Attacking player has a clear run on goal with
  no defenders in front of them"; "Safe" = time ganha a posse "in their own half" sem estar "heavily pressed"; posse ao
  vivo nova (percentual geral e por tempo) no nó `advancedSportStatistics`, disponível a partir de 10/07/2024 nas
  competições "fast path" — [Sportradar team statistics](https://docs.sportradar.com/soccer/statistics/team-statistics)
- [confirmado] Exemplo de evento em outro produto ao vivo da Sportradar: `"fixtureActionType": "Dangerous Attack"`,
  `"fixtureActionTypeId": 103`, `"sendType": "Confirmed"` — [Sportradar live data scenarios: Dangerous Attack](https://docs.sportradar.com/soccer/live-data-scenarios/dangerous-attack)
- [confirmado] API de desenvolvedor **Soccer Extended**, endpoint *Sport Event Extended Timeline*: `sport_event_status.match_situation.status`
  com valores `safe`, `dangerous` e `attack`; por finalização: `xg_value` ("xG value of a shot on goal"), `type_of_play`
  (`set_piece`, `open_play`, `individual`), `outcome` (`on_target`, `off_target`…), `in_penalty_area`, `goalface_x`,
  `goalface_y`. Exemplos de `type`: `goal_kick`, `period_start`, `yellow_card`, `break_start` — [Soccer Extended Timeline](https://developer.sportradar.com/soccer/reference/soccer-extended-sport-event-extended-timeline)
- [confirmado] `shot_saved` e `possible_goal` foram adicionados como tipos de evento no Extended Timeline — [changelog Sportradar](https://developer.sportradar.com/sportradar-updates/changelog/soccer-extended-api-shot-saved-and-possible-goal-event-types)
- [confirmado] Comparação Soccer API × Soccer Extended: a Soccer API tem eventos básicos e estatísticas básicas de jogador
  (gols, assistências, minutos; 41 datapoints); a Extended tem coordenadas XY em todos os eventos, xG por evento, gráficos
  de xG acumulado e 100+ datapoints por jogador (passes, desarmes, dribles, cruzamentos, bloqueios, interceptações,
  chances criadas) por tempo. **Dados Extended exigem contato com vendas.** A página não menciona ataques perigosos nem
  posse — [Soccer API vs Soccer Extended](https://developer.sportradar.com/soccer/docs/soccer-api-vs-soccer-extended-api)
- [confirmado] Probabilities API e Live Odds API estão na lista de produtos cujo trial **não** é autoemitido (exigem vendas) — [Sportradar: your account](https://developer.sportradar.com/getting-started/docs/your-account)

**LSports**
- [confirmado] Enumeração de incidentes de futebol da LSports: 1 Corners, 2 Shots On Target, 3 Shots Off Target,
  4 Attacks, **5 Dangerous Attacks**, 6 Yellow Cards, 7 Red Cards — [LSports docs: Statistics and Incidents](https://docs.lsports.eu/lsports/v/integration/enumerations/statistics-and-incidents);
  mesma tabela no [suporte LSports](https://support.lsports.eu/support/solutions/articles/101000381329-statistics-and-incidents)
- [relatado] O Hyper Feed (livescore) tem página própria de incidentes por esporte; a tabela de futebol não foi lida — [LSports Hyper Feed incidents](https://docs.lsports.eu/u/engage/hyper-livescore/enumerations/incidents-by-sport-type)
- [confirmado] ARENA360 (plataforma unificada TRADE/DEFEND/BOOST/ENGAGE para casas) cita feeds de odds e dados, livescore;
  a página não cita posse, ataques perigosos ou xG — [LSports ARENA360](https://lsports.eu/arena360)
- [relatado] TRADE360 foi lançado em jun/2023 como evolução do STM, com o sistema de risco DEFEND integrado — [European Gaming](https://europeangaming.eu/portal/latest-news/2023/06/21/137879/lsports-launches-sports-trading-platform-trade360/)

**Genius Sports**
- [confirmado] O portal de desenvolvedor da Genius descreve uma API REST de partidas, jogadores e estatísticas, sem
  campos ao vivo detalhados visíveis publicamente — [developer.geniussports.com](https://developer.geniussports.com/)
- [relatado] Distribuidor exclusivo de dados oficiais ao vivo de baixa latência para casas de apostas da Premier League,
  EFL e SPFL (temporadas 2025/26 a 2028/29), mais dados oficiais de mercado de jogadores (finalizações no alvo,
  assistências) a partir de 2025/26; rastreamento esquelético sub-segundo na Premier League (acordo de 2022) — [Business Wire, ago/2024](https://www.businesswire.com/news/home/20240805058740/en/Genius-Sports-and-Football-DataCo-Extend-Exclusive-Official-Data-Partnership-Through-2029); [Business Wire, out/2022](https://www.businesswire.com/news/home/20221026005956/en/Football-DataCo-expands-official-data-partnership-with-Genius-Sports-to-include-sub-second-skeletal-tracking-for-the-English-Premier-League)

**Stats Perform / Opta**
- [relatado] Acesso às APIs Opta é restrito a parceiros, com documentação em portal privado de clientes — [apis.io: Opta/Stats Perform](https://apis.io/providers/opta-stats-perform/)
- [não encontrado] Lista pública de campos ao vivo (F24, xG ao vivo etc.); as páginas da Stats Perform responderam 403.

**Hudl StatsBomb**
- [relatado] Existe um produto de dados ao vivo da Hudl ("Live Football Data") e o IQ Live / Hudl StatsBomb Matchdays,
  voltados a clubes, equipes de conteúdo e parceiros de dados — [Hudl live data](https://www.hudl.com/products/data/live-data); [StatsBomb IQ Live](https://statsbomb.com/?p=85391)
- [relatado] Guia da API ao vivo diz que licenciar o uso dos dados exige conversa com Vendas ou Customer Success — [Hudl StatsBomb live data API guide](https://live-data-api-guide.statsbomb.com/)
- [confirmado] O Open Data é histórico (eventos e 360 de jogos selecionados, pasta `three-sixty`), não ao vivo — [GitHub statsbomb/open-data](https://github.com/statsbomb/open-data)

### Inferences
- Para o gráfico de pressão, os conceitos "attack / dangerous attack / safe" que APIs baratas oferecem têm a mesma
  estrutura do feed de scouts da Betradar (estados de situação de jogo por zona), não do event data de análise (Opta,
  StatsBomb), que trabalha com xG, passes e coordenadas.
- O único caminho com xG ao vivo documentado publicamente é o Soccer Extended da Sportradar, que exige vendas.

### Gaps
- Lista completa de tipos de evento do timeline padrão da Soccer API v4 (fica no FAQ, não lido).
- Campos ao vivo da Opta (F24/F9, xG ao vivo) e da Genius: documentação fechada.
- Se o Soccer Extended Timeline traz `attack`/`dangerous_attack` como eventos (só `match_situation.status` foi confirmado).

## 2. Latência dos feeds ao vivo

### Takeaway
Pouca informação pública. Sportradar: cache/TTL de 1 s no timeline da API de desenvolvedor; LSports anuncia "<50ms";
Opta, Genius e StatsBomb não publicam número verificável aqui.

### Cited Findings
- [confirmado] Sportradar Extended Timeline: "1s Time To Live / Cache"; o campo `time` é a hora de processamento e "may lag
  behind the actual event". Endpoint GET, sem push na página — [Soccer Extended Timeline](https://developer.sportradar.com/soccer/reference/soccer-extended-sport-event-extended-timeline)
- [confirmado] Trial Sportradar: limites de requisição menores, mas os dados "not throttled or updated at a lesser
  frequency" — [Sportradar: your account](https://developer.sportradar.com/getting-started/docs/your-account) (trecho via busca)
- [confirmado] Push Feeds da Sportradar exigem vendas (não entram no trial autoemitido) — [Sportradar: your account](https://developer.sportradar.com/getting-started/docs/your-account)
- [confirmado, marketing] LSports ARENA360: "<50ms data latency", "close to zero latency" — [LSports ARENA360](https://lsports.eu/arena360)
- [relatado] Genius: dados oficiais "low latency" de 4.000+ jogos do Reino Unido por temporada desde 2019 — [Business Wire](https://www.businesswire.com/news/home/20240805058740/en/Genius-Sports-and-Football-DataCo-Extend-Exclusive-Official-Data-Partnership-Through-2029)

### Inferences
- Para um índice de pressão com janela de 10 min, a latência de qualquer um desses (segundos) é muito melhor que os 3–7 min
  do plano grátis da API-Football; o gargalo é acesso e preço, não latência.

### Gaps
- Latência medida do Live Data (scouts) da Sportradar e dos feeds Opta/StatsBomb: não encontrada.

## 3. Modelo de acesso e preço (trial, sandbox, preço, venda a pessoa física, exigência de licença de apostas)

### Takeaway
Só a Sportradar tem trial autoemitido (30 dias, 1.000 requisições, 1 QPS, uso não comercial e só avaliação interna,
sem publicação e sem uso em apostas sem aprovação escrita). Stats Perform declara vender só a organizações; Genius e
Hudl StatsBomb são via vendas; LSports tem botão de "Free Trial" voltado a casas. Nenhum publica preço; nenhum tem plano
de hobby abaixo de US$ 100–200/mês.

### Cited Findings
- [confirmado] Sportradar: "Our trials last 30 days"; padrão de "1,000 requests (quota) per rolling 30 days" e "1 QPS";
  "Not all trials can be self-issued"; produção "is reserved for Sportradar customers"; ao expirar, as chamadas "will no
  longer return data" — [Sportradar: your account](https://developer.sportradar.com/getting-started/docs/your-account)
- [relatado] Na Golf v2, chaves de trial duram 90 dias e cada chave vale para um esporte — [Sportradar Golf FAQ](https://developer.sportradar.com/golf/v2/docs/faqs) (não vale necessariamente para futebol)
- [confirmado] Termos do developer portal da Sportradar (atualizados em 13/11/2026): trial = "non-commercial use … to
  prospective customers for internal testing and evaluation purposes only" (1.14); o cliente pode ser "the person or
  entity" do formulário (1.8), ou seja, não exclui pessoa física; proíbe uso comercial e "any use involving publication or
  display of the Data or Content in any form or media" (3.1); os dados "will not be used in a betting, gaming, gambling,
  or wagering capacity without express, written approval from Sportradar" (8); rescisão a qualquer momento (7.2, 3.3);
  lei de Nova York (16) — [Sportradar developer terms](https://developer.sportradar.com/terms-and-conditions)
- [relatado] Há termos específicos para serviços não ligados a apostas (mar/2024) — [Master terms for non-betting services](https://developer.sportradar.com/sportradar-updates/page/master-terms-and-conditions-for-non-betting-services)
- [relatado] Stats Perform: "As our solutions and services are designed for organisations rather than individual use,
  please contact our expert sales team for a customised quote"; outra página diz que só vendem "at an enterprise level";
  atendem startups e organizações menores via vendas — [Stats Perform FAQ pricing & licensing](https://www.statsperform.com/faqs/stats-perform-faqs-pricing-licensing/) (403 ao abrir; trecho do buscador)
- [relatado, concorrente] Sportmonks cita Opta a partir de "€250+/mo custom" — [Sportmonks: Opta alternative](https://www.sportmonks.com/football-api/alternatives/opta/) (fonte interessada; tratar com cautela)
- [relatado] Portal da Genius (CI, UAT, produção; 6 esportes incluindo futebol): "None of which you can sign up for.
  Access is sales-gated" — [OddsPapi blog](https://oddspapi.io/blog/?p=2935) (concorrente)
- [relatado] Genius não publica especificação OpenAPI — [Jentic: Genius Sports](https://jentic.com/apis/genius-sports)
- [confirmado] LSports ARENA360 tem botão "Free Trial", mas sem prazo nem termos; público: casas em níveis Startup,
  Established e Enterprise — [LSports ARENA360](https://lsports.eu/arena360)
- [relatado] LSports não divulga preço — [G2: LSports pricing](https://www.g2.com/products/lsports/pricing)
- [relatado] Hudl StatsBomb é para "professional football organizations"; preço só via vendas — [Hudl StatsBomb FAQ](https://www.hudl.com/products/statsbomb/faq); [live data API guide](https://live-data-api-guide.statsbomb.com/)

### Inferences
- **Sportradar trial** é o único acesso real para pessoa física, mas serve só para avaliar: 1.000 requisições em 30 dias
  (≈ 8 jogos com uma consulta por minuto, ou ~16 com uma a cada 2 min); o portal oferece Soccer padrão no autoemitido e o
  Extended (xG) só com vendas. O ponto 8 dos termos (sem uso em apostas sem aprovação) conflita com a finalidade do
  IntelliSports, mesmo no papel: seria preciso pedir aprovação por escrito.
- Nenhum dos cinco cabe no orçamento (R$ 1.000 total, gasto mensal mínimo) nem vende planos de hobby; a faixa citada para
  Opta (€ 250+/mês) vem de concorrente e é provavelmente piso.

### Gaps
- Preços reais de Sportradar, Genius, LSports, Hudl StatsBomb: não publicados.
- Se o "Free Trial" da LSports aceita pessoa física e quais são os termos.
- Se a Stats Perform tem qualquer tier de desenvolvedor (não encontrado).

## 4. Cobertura (Premier League, Serie A, La Liga, Bundesliga, Brasileirão Série A, Champions League)

### Takeaway
Os cinco cobrem as grandes ligas europeias no geral; o direito oficial de apostas da Premier League é exclusivo da Genius
até 2028/29. Cobertura do Brasileirão nos produtos ao vivo não foi confirmada nesta pesquisa.

### Cited Findings
- [relatado] Genius: exclusiva para distribuição oficial ao vivo a casas na Premier League, EFL e SPFL até 2028/29 — [Business Wire](https://www.businesswire.com/news/home/20240805058740/en/Genius-Sports-and-Football-DataCo-Extend-Exclusive-Official-Data-Partnership-Through-2029)
- [confirmado] Sportradar Live Data: cobertura por nível BC/DC e por fonte (iScout, XSA etc.); eventos de ataque e posse
  dependem do nível de cobertura do jogo — [Sportradar Live Data: soccer](https://docs.sportradar.com/live-data/introduction/information-per-sport/soccer)
- [confirmado] Posse ao vivo da Sportradar só nas competições "fast path" — [Sportradar team statistics](https://docs.sportradar.com/soccer/statistics/team-statistics)
- [confirmado, marketing] LSports: 100+ esportes, 15.000+ ligas (outro bloco diz ~150K, conflito na própria página) — [LSports ARENA360](https://lsports.eu/arena360)

### Inferences
- Como os dados de "ataque perigoso" da Sportradar dependem do nível de cobertura, nem todo jogo do Brasileirão teria o
  mesmo detalhe; isso deveria ser conferido no endpoint de cobertura do trial.

### Gaps
- Lista de competições com cobertura "fast path"/Extended/xG da Sportradar (inclui Brasileirão? Champions?): não lida.
- Cobertura do Brasileirão por Opta, Genius, LSports e StatsBomb ao vivo: não encontrada.
- Competições do StatsBomb Open Data (`data/competitions.json` não aberto).

## 5. Termos dos dados de trial e do Open Data (uso pessoal, não produção, não apostas); contexto Brasil

### Takeaway
Sportradar: trial só para avaliação interna, sem publicação e sem uso em apostas sem aprovação escrita. StatsBomb Open
Data: para pesquisa e interesse genuíno em análise, com atribuição; histórico, não ao vivo. Os demais vendem a
operadores e empresas; com a MP 1.394/2026, um usuário no Brasil não consegue se apresentar como operador licenciado.

### Cited Findings
- [confirmado] Termos Sportradar (cláusulas 1.14, 3.1, 8) — [Sportradar developer terms](https://developer.sportradar.com/terms-and-conditions)
- [confirmado] StatsBomb Open Data: "for public use for research projects and genuine interest in football analytics";
  pede citar a StatsBomb como fonte e usar o logo; termos completos no `LICENSE.pdf` (não lido) — [GitHub statsbomb/open-data](https://github.com/statsbomb/open-data)
- [relatado] O Open Data é de uso público não comercial; 360 não disponível em todas as partidas — [busca: docs statsbombpy/forks](https://pypi.org/project/statsbombpy)
- [confirmado] Feed Live Data da Sportradar tem `betstart`/`betstop`, produto pensado para casas — [Sportradar Live Data: soccer](https://docs.sportradar.com/live-data/introduction/information-per-sport/soccer)
- [relatado] LSports e Genius vendem a sportsbooks (ARENA360 "Every Tool Your Book Needs"; Genius como distribuidor a casas) — [LSports ARENA360](https://lsports.eu/arena360); [Business Wire](https://www.businesswire.com/news/home/20240805058740/en/Genius-Sports-and-Football-DataCo-Extend-Exclusive-Official-Data-Partnership-Through-2029)

### Inferences
- Exigência explícita de licença de operador não foi encontrada em texto; na prática, os produtos de apostas (Betradar
  Live Data/odds, Genius oficial, LSports TRADE360) são vendidos a operadores, e o Brasil, desde a MP 1.394/2026, não tem
  operadores autorizados. Um indivíduo brasileiro não se encaixa nesse perfil comercial.
- O StatsBomb Open Data serve para pesquisa histórica (ex.: testar a fórmula do índice de pressão com eventos), não para
  o painel ao vivo, e cobre poucas competições/temporadas.

### Gaps
- Texto do `LICENSE.pdf` do StatsBomb (proibições específicas, uso em apostas).
- Termos de trial da LSports, Genius e Hudl StatsBomb.

## 6. Origem do conceito de "ataque perigoso" e como APIs baratas o obtêm

### Takeaway
O conceito é do mundo dos feeds de scouts para casas de apostas: a Sportradar/Betradar o documenta como evento do Live
Data (id 1029, "Dangerous attack"), ao lado de "Attack" e "Ball safe", coletado por scouts (iScout/hScout/Hardphone) ou
feeds externos. LSports, Sportmonks e Statscore têm o mesmo indicador com IDs próprios; esta pesquisa não achou fonte que
diga de onde as APIs baratas o obtêm.

### Cited Findings
- [confirmado] Sportradar Live Data: "Dangerous attack" (1029), "Attack" (1126), "Ball safe" (1030), com fontes de coleta
  Hardphone, hScout, External Feed, iScout, XSA — [Sportradar Live Data: soccer](https://docs.sportradar.com/live-data/introduction/information-per-sport/soccer)
- [confirmado] Definições de Attack / Dangerous attack / Safe — [Sportradar team statistics](https://docs.sportradar.com/soccer/statistics/team-statistics)
- [confirmado] LSports: Attacks (4), Dangerous Attacks (5) — [LSports docs](https://docs.lsports.eu/lsports/v/integration/enumerations/statistics-and-incidents)
- [relatado] Sportmonks usa o tipo 44 "DANGEROUS_ATTACKS"; Statscore o id 11 "Dangerous attacks"; Goalserve também
  oferece Attacks/Dangerous attacks — [Sportmonks types](https://docs.sportmonks.com/football/definitions/types/statistics); [Statscore wiki](https://statscore.atlassian.net/wiki/x/YoBs); [Goalserve](https://www.goalserve.com/v/sport-data-feeds/football-api/description/5)

### Inferences
- Como os estados "safe → attack → dangerous attack" vêm de scouts que registram a zona da bola em tempo real (para abrir e
  fechar mercados), o indicador é subjetivo e varia entre fornecedores (cada um tem seu ID e possivelmente seus critérios).
  Não é xG nem dado de evento Opta/StatsBomb. Um índice de pressão construído sobre ele precisa ser validado pelo
  Avaliador, como a regra 6 do projeto exige.

### Gaps
- Fonte primária que explique como Sportmonks/Goalserve/Statscore/API-Football coletam "ataques perigosos" (scouts próprios
  ou revenda de feed): não encontrada.
- Quem cunhou o termo historicamente (Betradar ou outro) não foi documentado em fonte primária.
