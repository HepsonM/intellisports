# Grupo E: BetsAPI e APIs de "estatísticas in-play", e reverificação de Sportmonks e API-Football (pesquisa de 24/11/2026)

Observações gerais de método:
- Páginas lidas em 24/11/2026. Os sites `betsapi.com/terms`, `api-football.com` (pricing, notícias) e `api-sports.io/documentation` responderam **403**. Não tentei contornar o bloqueio. Nesses casos usei os trechos indexados pelo buscador, marcados como tal.
- Legenda: **[Oficial]** = página do próprio fornecedor; **[Indexado]** = trecho de página oficial visto só pelo buscador; **[Secundário]** = concorrente, terceiro ou desenvolvedor; **[Interno]** = medição do próprio projeto IntelliSports.

## A) BetsAPI (betsapi.com / b365api.com) e APIs parecidas: dados, latência, preço, cobertura, origem e termos

### Takeaway
A BetsAPI tem justamente o que falta para um gráfico tipo CornerPro: ataques e ataques perigosos por minuto, posse, chutes no gol e fora, escanteios e cartões. Custa a partir de ~US$ 10 a 30 por mês. O problema é a origem: o produto é organizado em torno das casas de apostas (bet365, Betfair, BWin, Sbobet, 1xBet), com endpoints que devolvem o "corpo bruto da Bet365". Nenhuma página oficial acessível diz ter licença ou contrato com essas casas, e a bet365 não tem API pública. Na prática, usar a BetsAPI significa depender de dados retransmitidos de uma casa de apostas, muito provavelmente sem autorização. Isso conflita com a regra 10 do projeto (só fontes com licença ou termos que permitam o uso) e com a regra que já descartou "revendedores que raspam sites".

### Cited Findings
**Produto e endpoints**
- **[Oficial]** O endpoint base é `https://api.b365api.com/`, com `https://api.betsapi.com/` como balanceador reserva. Ou seja, "b365api" é o próprio domínio da BetsAPI, não uma empresa separada. A documentação tem seções "Events", "Bet365", "Betfair", "BWin", "Sbobet" e "1xBet" e páginas "Event Stats Trend" e "Event Odds". Ela se descreve como "a PAID service with low price (started with $10 per month)". Limite padrão: 3.600 requisições/hora, até 799.999/h com pacotes de volume. — [BetsAPI Docs](https://betsapi.com/docs/)
- **[Oficial]** `GET /v3/events/inplay` exige `sport_id`, aceita `league_id` opcional e "return all events" sem paginação. A mudança de 09/09/2021 ("upgrade to /v3/") passou a exibir placar do intervalo e estatísticas. — [BetsAPI Events InPlay](https://betsapi.com/docs/events/inplay.html)
- **[Oficial]** `Event Stats Trend` é "Soccer only. Only available for events after Oct 2019." — [BetsAPI Stats Trend](https://betsapi.com/docs/events/stats_trend.html)
- **[Oficial, amostra de resposta]** O JSON de exemplo do Stats Trend tem as chaves `attacks`, `dangerous_attacks`, `possession`, `on_target`, `off_target`, `corners`, `goals`, `yellowcards`, `redcards` e `substitutions`, separadas em mandante e visitante.
  - As séries contínuas (ataques, ataques perigosos, posse, chutes) trazem um valor por minuto (`time_str` de 0 a 93), em contagem acumulada.
  - Os eventos (escanteios, gols e cartões) trazem só os minutos em que aconteceram.
  - Esses dados bastam para montar um gráfico de pressão minuto a minuto, inclusive de jogos antigos (desde out/2019). — [Amostra event_stats_trend.json](https://betsapi.com/docs/samples/event_stats_trend.json)
- **[Oficial]** `GET /v1/bet365/inplay` tem o parâmetro `raw`, descrito como "raw Bet365 body without parsing". — [BetsAPI Bet365 InPlay](https://betsapi.com/docs/bet365/inplay.html)
- **[Oficial]** O FAQ da seção Bet365 trata o campo `SU` ("SUSPENDED… you can NOT bet on it") e odds fracionárias da bet365. Também diz que os minutos de futebol vêm "from /bet365/event". Os dados de jogo aparecem, portanto, ligados ao feed da bet365. — [BetsAPI Bet365 FAQ](https://betsapi.com/docs/bet365/faq.html)

**Preços** (tabela oficial lida em 24/11/2026; moeda presumida USD, o FAQ fala em "$2" e "$1") — [BetsAPI Pricing](https://betsapi.com/mm/pricing_table)

| Pacote | Preço por mês | Requisições/hora |
|---|---|---|
| Events API (todos os esportes) | 150 | 3.600 |
| Events API só Soccer | 30 | 3.600 |
| Bet365 API | 150 | 3.600 |
| Betfair, BWin, Sbobet ou 1xBet API (cada) | 100 | 3.600 |
| Everything API | 300 | 199.999 |

- Testes de 1 dia por US$ 1 (Everything: US$ 2) e de 3 dias por US$ 5 a 8, com a nota "The price will be doubled up after each buy".
- Pacotes de volume, só capacidade e sem dados, de US$ 50 a 600 por mês.
- Acima do limite, a resposta é `429`.

**Origem dos dados e termos**
- **[Oficial]** Não encontrei, nas páginas acessíveis, nenhuma declaração da BetsAPI sobre a origem dos dados (licença, Betradar, contrato com a bet365). A página de termos (`betsapi.com/terms`) respondeu 403 e não foi lida. — [BetsAPI Docs](https://betsapi.com/docs/); [BetsAPI Terms (403)](https://betsapi.com/terms)
- **[Secundário, concorrente, 28/07/2026]** A OddsPapi diz que a BetsAPI "wraps Bet365's inplay and prematch feed into clean JSON". Segundo ela, o endpoint in-play da bet365 traz placar, estatísticas e resultados e é atualizado "every few seconds". O texto não fala de licença. — [OddsPapi, BetsAPI Alternative](https://oddspapi.io/blog/betsapi-alternative/)
- **[Secundário]** Um diretório de APIs (Jentic) descreve a BetsAPI como uma visão normalizada dos mercados da bet365 "without scraping". Isso descreve a experiência de quem consome a API, não a forma como a BetsAPI obtém os dados. Não é evidência de licença. — [Jentic, BetsAPI](https://jentic.com/apis/betsapi)
- **[Secundário]** Fornecedores e guias afirmam que a bet365 não oferece API pública nem chaves de autoatendimento e que raspar a bet365 viola os termos dela. Também há quem diga que ela processa raspadores, sem citar caso concreto. — [OddsPapi, Bet365 API](https://oddspapi.io/blog/?p=2818) (link 404 no momento da leitura; informação vista só no trecho do buscador); [Apify, Bet365 scraper](https://apify.com/zen-studio/bet365-sports-data); [Roundproxies](https://roundproxies.com/blog/scrape-sports-betting-sites/)

**APIs parecidas citadas nas buscas** (só para comparação; não verificadas a fundo)
- **TotalCorner:** API com ataques, ataques perigosos, chutes e posse ao vivo, restrita a membros VIP. — [TotalCorner API](https://totalcorner.com/page/api)
- **Goalserve:** feed com "Attacks/Dangerous attacks" e atualização de 1 s (afirmação do fornecedor). — [Goalserve Football API](https://goalserve.com/en/sport-data-feeds/football-api/description/5)
- **Statscore:** distribui estatísticas in-play em níveis de cobertura (VIP, Gold). — [Statscore](https://coverage.statscore.com/coverage/sportsapi/statistics-levels)

### Inferences
- Vários indícios apontam para uma origem nas casas de apostas: o domínio `b365api`, o parâmetro "raw Bet365 body", o campo `SU` de mercado suspenso, a organização por casa (bet365, Betfair, 1xBet, Sbobet) e o Stats Trend com o mesmo conjunto "attacks / dangerous attacks / on target / off target" que a bet365 mostra no jogo ao vivo. Isso sugere fortemente que as estatísticas ao vivo da BetsAPI vêm do in-play da bet365 (que, por sua vez, compra de fornecedores como Betradar e Genius), retransmitidas sem licença declarada.
- **Usar a BetsAPI significaria, muito provavelmente, depender de dados raspados ou retransmitidos de uma casa de apostas sem autorização.** Essa fonte cai na mesma categoria dos "revendedores que raspam sites", já descartados pelo projeto (regra 10). O preço baixo (US$ 30/mês só futebol) não muda isso.
- "Ataques" e "ataques perigosos" são classificações proprietárias de quem coleta (scouts da Betradar ou da Genius, reproduzidas pela bet365). Fontes com licença (Sportmonks, Statscore, Goalserve) também os oferecem. A métrica, portanto, não é exclusiva da BetsAPI.

### Gaps
- Termos de uso da BetsAPI (403): não confirmei o que eles dizem sobre origem, responsabilidade e uso permitido.
- Latência real da BetsAPI: não há número oficial, só o "every few seconds" do concorrente.
- Cobertura do Brasileirão no Stats Trend: provável, porque a bet365 cobre, mas não verificada.
- Não encontrei discussões no Reddit ou em fóruns sobre a origem dos dados da BetsAPI nas buscas feitas.
- Goalserve e TotalCorner: não verifiquei origem, termos nem preço.

## B1) Sportmonks: ataques e ataques perigosos no plano pago básico, pacote xG + Pressure Index e add-ons no plano grátis

### Takeaway
A Sportmonks diz que "all plans include the same professional-grade data features" e que os planos pagos só diferem em ligas e cota de chamadas. O plano grátis, por outro lado, fica nos recursos "Standard". Por isso é provável, mas **não confirmado por texto oficial explícito**, que o Starter (€ 29/mês, 5 ligas) traga Attacks (43) e Dangerous Attacks (44) sem add-on. O pacote de € 24 é **Pressure Index + xG Basic** (xG só depois do jogo). O xG ao vivo exige o xG Advanced, de € 199/mês no Starter, ou € 204 com Pressure Index.

### Cited Findings
- **[Oficial]** Preços dos planos (IVA à parte):

  | Plano | Mensal | Anual (por mês) | Ligas | Chamadas por entidade/hora |
  |---|---|---|---|---|
  | Starter | € 29 | € 24 | 5 à escolha | 2.000 |
  | Growth | € 99 | € 79 | 30 | 2.500 |
  | Pro | € 249 | € 199 | 120 | 3.000 |
  | Enterprise | sob consulta | sob consulta | todas | 5.000 |

  - Teste grátis de 14 dias nos planos pagos.
  - A página afirma: "All plans include the same professional-grade data features" e lista "Advanced statistics" como "Included in all plans". Não cita ataques nem ataques perigosos nominalmente. — [Sportmonks Plans & Pricing](https://www.sportmonks.com/football-api/plans-pricing/)
- **[Oficial]** O FAQ repete: "All plans include the same professional-grade data features". O plano grátis "covers the Danish Superliga and Scottish Premiership only". — [Sportmonks FAQ](https://www.sportmonks.com/faq/)
- **[Indexado]** A página do plano grátis diz: "The Free API Plan gives you access to Standard data features". A página foi lida só pelo buscador; a leitura direta deu 404. — [Sportmonks Free Plan](https://www.sportmonks.com/football-api/free-plan)
- **[Indexado]** A página do Enterprise lista "Advanced Statistics: All advanced stats. Offsides, dangerous attacks, successful passes and more". A página de recursos Standard cita só "possession, shots on goal, fouls". Os ataques perigosos são, portanto, classificados como estatística **Advanced**. — [Sportmonks Enterprise](https://sportmonks.com/football-api/enterprise-plan); [Sportmonks Standard features](https://sportmonks.com/football-api/football-standard-data-features)
- **[Oficial]** As definições de tipo são "Attacks" (ID 43, `ATTACKS`) e "Dangerous Attacks" (ID 44, `DANGEROUS_ATTACKS`, "classified as dangerous… by analysis"). Não há menção a plano. — [Sportmonks Football Terms](https://docs.sportmonks.com/v3/definitions/football-terms)
- **[Oficial]** O Pressure Index mede "a team's dominance per minute", é calculado a partir de ataques, ataques perigosos, posse e chutes e sai "live as it happens", com um valor por time por minuto. É um add-on que "attaches to any Football API plan". A página não traz preço avulso. — [Sportmonks Pressure Index](https://www.sportmonks.com/football-api/football-pressure-index)
- **[Oficial]** Na página de planos, o "xG & Pressure Index bundle" sai "from €24/month" (contra € 29, "Save 15%") e inclui xG, xGoT, xPTS, npxG e Pressure Index. Outros add-ons:
  - Odds & Predictions: a partir de € 15/mês;
  - Premium Odds Feed: a partir de € 129;
  - ligas extras: a partir de € 4;
  - histórico: a partir de € 29, pagamento único. — [Sportmonks Plans & Pricing](https://www.sportmonks.com/football-api/plans-pricing/)
- **[Oficial]** Tabela de xG por plano-base, por mês (página sem data):

  | Add-on | Starter | Growth | Pro |
  |---|---|---|---|
  | xG Basic | € 19 | € 69 | € 99 |
  | xG Advanced | € 199 | € 299 | € 399 |
  | **Pressure Index + xG Basic** | **€ 24** | € 84 | € 114 |
  | Pressure Index + xG Advanced | € 204 | € 314 | € 414 |

  - O xG Basic fica disponível "immediately after match completion", sem atualização ao vivo.
  - O xG Advanced atualiza ao vivo a cada 30 a 60 s.
  - Premier League (ID 8) e Brasileirão (ID 648) estão na lista de cobertura do xG. — [Sportmonks xG Coverage](https://docs.sportmonks.com/v3/tutorials-and-guides/tutorials/expected/coverage)
- **[Oficial]** O FAQ é um pouco diferente: o xG Basic está disponível "straight after a match" e o Advanced "available live during the match", com atualização "every couple of minutes", "should not exceed 5 minutes". Odds in-play "refresh every second". **Atenção:** o buscador também mostrou uma versão que diz que o Basic sai 12 h depois do jogo, o que diverge dessas duas fontes. — [Sportmonks FAQ](https://www.sportmonks.com/faq/); [Sportmonks xG Coverage](https://docs.sportmonks.com/v3/tutorials-and-guides/tutorials/expected/coverage)
- **[Interno]** No plano grátis, o projeto recebeu só posse, escanteios, gols, amarelos e % de dribles certos, segundo o pedido desta pesquisa e `backend/scripts/check_sportmonks.py`. Isso é coerente com "Standard data features" e com as ligas do grátis (Dinamarca e Escócia).

### Inferences
- A leitura mais consistente é esta: o grátis tem só os recursos Standard, e todo plano pago tem os "same professional-grade data features" (Advanced), onde a Sportmonks coloca os "dangerous attacks". O Starter de € 29, com Premier League e Brasileirão entre as 5 ligas, traria então Attacks e Dangerous Attacks **sem add-on**. Além disso, o Pressure Index (add-on) é calculado a partir desses tipos, o que indica que eles existem na base.
- Para um gráfico tipo CornerPro, Starter + pacote Pressure Index/xG Basic custaria ~€ 53/mês (€ 29 + € 24) ou ~€ 48/mês no anual. O xG ao vivo, porém, exigiria € 204 de add-on: o pacote de € 24 só entrega xG depois do jogo. Para o índice próprio do projeto, bastam ataques, ataques perigosos e chutes ao vivo do Starter, e o xG ao vivo é dispensável.
- Melhor verificação possível: usar o teste grátis de 14 dias do Starter, escolher Premier League e Brasileirão e checar se os tipos 43 e 44 aparecem em `fixtures/{id}?include=statistics` num jogo ao vivo.

### Gaps
- Não achei frase oficial que diga literalmente "Attacks/Dangerous Attacks estão no Starter". A conclusão vem da combinação de "todos os planos pagos têm os mesmos recursos" com "dangerous attacks = Advanced".
- Não achei resposta oficial sobre comprar add-ons no plano grátis. A página do Pressure Index diz "attaches to any Football API plan", e a tabela de xG só lista preços para Starter, Growth e Pro (e Enterprise), o que sugere que **não** há add-on no grátis. Não está confirmado.
- A cobertura de ataques e ataques perigosos por liga, em particular a do Brasileirão, não foi verificada no "Coverage Finder" ou em "data features per league" (`docs.sportmonks.com/v3/tutorials-and-guides/tutorials/data-features-per-league`, não lido).
- Há divergência sobre o momento do xG Basic: logo depois do jogo ou 12 h depois.

## B2) API-Football: odds ao vivo, xG ao vivo, ausência de ataques e frequência de atualização

### Takeaway
A documentação oficial (vista pelo buscador, porque o site deu 403) lista o endpoint `odds/live` ("Odds (In-Play)"), atualizado a cada 5 s, sem histórico. Não confirmei quais casas ele cobre nem se ele entra no Pro. `expected_goals` aparece nas estatísticas por jogo, inclusive ao vivo e no Brasileirão, segundo a medição interna e um repositório no GitHub. Ataques e ataques perigosos **não** aparecem entre os 16 tipos recebidos.

### Cited Findings
- **[Indexado]** A documentação v3 lista `odds/live` em "Odds (In-Play)" com atualização "every 5 seconds" e `odds/live/bets` a cada 60 s. — [API-Football Documentation v3](https://www.api-football.com/documentation-v3)
- **[Indexado]** O guia oficial para iniciantes sugere consultar as odds ao vivo a cada 15 s. Ele diz que **não há histórico** de odds ao vivo ("no historical data is stored whatsoever") e que as odds pré-jogo saem de 1 a 14 dias antes do jogo. — [API-Football, guia para iniciantes](https://www.api-football.com/news/post/how-to-get-started-with-api-football-the-complete-beginners-guide)
- **[Secundário, concorrente]** A OddsPapi afirma que as odds pré-jogo da API-Football são atualizadas uma vez por dia, num conjunto limitado de casas. — [OddsPapi, API-Football Alternative](https://oddspapi.io/blog/?p=3128)
- **[Interno]** O verificado em 23/11/2026 (CLAUDE.md) foi:
  - Pro a US$ 16/mês (7.500 requisições/dia), Ultra a US$ 26 e Mega a US$ 36, mais impostos;
  - sem renovação automática;
  - grátis com 100 requisições/dia.
- **[Interno]** A medição do projeto no plano grátis (`docs/fase-7-ao-vivo.md`) encontrou:
  - 16 tipos de estatística: finalizações (total, no gol, fora, bloqueadas, dentro e fora da área), escanteios, posse, faltas, cartões, defesas, `expected_goals` e outros;
  - **nenhum "Attacks" ou "Dangerous Attacks"**;
  - atraso de 3 a 7 minutos;
  - num caso, o xG de um lance só foi atualizado 6 minutos depois.

  O mapeamento em código está em `backend/intellisports/services/api_football.py` (`STAT_KEYS`).
- **[Secundário]** Um pull request no GitHub mediu que `GET /fixtures/statistics?fixture=<id>` traz `expected_goals` e `goals_prevented` no Brasileirão (liga 71) em 12 de 12 jogos de 2024. Em chamadas seguidas, metade das respostas veio vazia. — [GitHub, portal_brasileirao PR #371](https://github.com/mpbarbosa/portal_brasileirao/pull/371)

### Inferences
- A API-Football não serve para "ataques perigosos": o gráfico de pressão dela teria de ser montado com chutes, chutes na área, escanteios e xG, como o projeto já faz.
- O `odds/live` a cada 5 s pode dar odds ao vivo no Pro. Mesmo assim, as casas cobertas e a licença dessas odds precisam ser conferidas. Sem histórico, as fotos teriam de ser gravadas pelo próprio projeto.
- O atraso de 3 a 7 minutos medido no grátis pode ser propriedade do plano ou da fonte. Não há confirmação de que o Pro atualize as estatísticas mais rápido.

### Gaps
- Não confirmei em fonte oficial legível (o site bloqueia leitura automatizada):
  - a lista de casas do `odds/live`;
  - se o endpoint está no Pro;
  - a frequência oficial de atualização de `fixtures/statistics` ao vivo;
  - as ligas com `expected_goals` declarado.

  Sugestão: o usuário copiar essas seções do painel ou da documentação logado, como já fez com os preços, ou testar `odds/live` com a chave.
- Não há documento oficial dizendo "não temos ataques perigosos". A ausência vem da observação (16 tipos recebidos).
