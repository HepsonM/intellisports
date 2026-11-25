# Sportmonks e API-Football montam o CornerPro pessoal

Nenhuma API resolve sozinha, dentro de ~US$ 100/mês e com licença limpa, a lista completa: ataques perigosos ao vivo, xG ao vivo, eventos, escalações, estatísticas por jogador, índice de pressão e odds ao vivo nas 5 ligas, no Brasileirão e na Champions. A que chega mais perto é a **Sportmonks Starter (€ 29/mês, 5 ligas à escolha)**. Ela tem ataques e ataques perigosos (tipos 43 e 44) entre as estatísticas "Advanced", e a empresa diz que todos os planos pagos têm os mesmos recursos. O Pressure Index vem como add-on barato, junto com o xG pós-jogo (€ 24). O xG **ao vivo**, porém, custa € 199 a mais e estoura o orçamento. A recomendação honesta é uma **combinação de duas APIs**:

- **Sportmonks Starter mais uma liga extra**, para ataques, ataques perigosos e escalações;
- **API-Football Pro (US$ 16)**, que o projeto já conhece, para xG ao vivo, eventos e odds ao vivo.

O custo fica em **~R$ 305/mês**, ou **~R$ 460/mês** com o Pressure Index e o xG pós-jogo da Sportmonks. Com o orçamento de R$ 1.000, isso dá 2 a 3 meses de dados. Por isso o teste grátis de 14 dias tem de responder às dúvidas antes do primeiro pagamento. Há um ponto em aberto que pesa: a frase "ataques perigosos estão no Starter" **não aparece literalmente** em nenhum texto oficial; a conclusão é uma dedução. As alternativas baratas com ataques perigosos bem documentados (apifootball.com, TheStatsAPI, SoccersAPI) não dizem de onde vêm os dados. As que oferecem tudo por pouco dinheiro (BetsAPI, SportsAPI Pro) têm fortes sinais de retransmitir a bet365 ou o Sofascore e ficam fora pela regra 10.

Câmbio usado nas conversões: **~R$ 5,9 por US$** (o mesmo implícito nas estimativas do CLAUDE.md) e **~R$ 6,4 por €** (premissa desta síntese, a conferir). Os preços são de 24/11/2026, sem impostos.

## "Ataque perigoso" é dado de scout de casa de apostas, e isso define o mercado

Antes de comparar fornecedores, vale entender de onde vem a métrica que separa um CornerPro de um placar comum. A Sportradar/Betradar documenta **"Attack" (id 1126), "Dangerous attack" (id 1029) e "Ball safe" (id 1030)** como eventos do feed Live Data. Esse feed é coletado por scouts (iScout, hScout, Hardphone) em níveis de cobertura básico e profundo, e tem eventos `betstart`/`betstop`, isto é, foi feito para abrir e fechar mercados ([Sportradar Live Data](https://docs.sportradar.com/live-data/introduction/information-per-sport/soccer)). As definições são qualitativas. "Dangerous attack" inclui cenários como "Attacking player has a clear run on goal with no defenders in front of them" ([Sportradar team statistics](https://docs.sportradar.com/soccer/statistics/team-statistics)). A LSports tem o mesmo par como incidentes 4 e 5 ([LSports docs](https://docs.lsports.eu/lsports/v/integration/enumerations/statistics-and-incidents)), e a Sportmonks como tipos 43 e 44 ([Sportmonks Football Terms](https://docs.sportmonks.com/v3/definitions/football-terms)).

Isso tem três consequências práticas para o seu modelo. Primeiro, **o ataque perigoso é um rótulo subjetivo de quem coleta**, não uma medida física como o xG. Cada fornecedor tem seu ID e provavelmente seu critério, então um índice de pressão calibrado com o fornecedor A não vale para o B: escolher a fonte também é escolher a definição da variável. Segundo, toda API barata que oferece esse campo o recebe de algum feed de scouts, e quase nenhuma diz qual. A pergunta "de onde vêm os dados" não é burocracia: é exatamente o ponto em que a regra 10 do projeto separa uma fonte aceitável de um revendedor. Terceiro, **nenhum fornecedor com licença verificável vende histórico minuto a minuto de ataques perigosos**. O único que mostra essa série desde 2019 é a BetsAPI, descartada. Assim, a hipótese "a pressão prevê o próximo gol" só pode ser testada com jogos gravados pelo próprio coletor, a partir do dia da assinatura. O gargalo da validação é o tempo de coleta, não o preço.

## Tabela comparativa dado por dado

A primeira tabela traz as candidatas que cabem no orçamento e não têm sinal claro de raspagem. "Doc." quer dizer que o campo aparece com nome na documentação oficial. "Dedução" quer dizer que é inferido, sem texto explícito.

| | **Sportmonks Starter** | **API-Football Pro** | **apifootball.com Worldwide** | **TheStatsAPI Starter** | **SoccersAPI** |
|---|---|---|---|---|---|
| Ataques e ataques perigosos ao vivo | Tipos 43/44 existem; no Starter por **dedução** | **Não** (16 tipos medidos, nenhum de ataques) | **Doc.** ("Attacks", "Dangerous Attacks") | **Doc.** (`/live-stats`, campos só ao vivo) | **Doc.** (`attacks`, `dangerous_attacks`) |
| xG ao vivo | Só no xG Advanced (€ 199 a mais); Basic é pós-jogo | **Sim**, por time, com 3–7 min de atraso no grátis | Não citado | Contraditório (doc. lista; FAQ diz que fecha 1–2 h após o jogo) | Campo `xg`, mas `null` no exemplo ao vivo |
| Eventos e escalações | Sim | Sim | Sim (`lineup`, eventos) | Escalações; alguns jogos só escalação | Sim (Free e Standard) |
| Estatísticas por jogador ao vivo | Não verificado | Sim (já em uso) | `player_statistics` | Pós-jogo (xG por jogador e chute) | Vazias nos testes que a própria doc. relata |
| Índice de pressão pronto | **Sim**, Pressure Index por minuto (add-on) | Não | Não | Não | Não (só `action_areas`, `ball_safe`) |
| Odds ao vivo | Odds & Predictions a partir de € 15 | `odds/live` a cada 5 s (casas e plano não confirmados) | Add-on US$ 15, 65+ casas | "Para jogos suportados", em todos os planos | Pacote Odds a partir de € 50 |
| 5 ligas + Brasileirão + Champions | 5 à escolha + ligas extras a partir de € 4; Brasileirão na lista do xG | Todas, inclusive Brasileirão | 800+ ligas; **Brasileirão não citado** | 5 ligas + Champions; **Brasil não confirmado** | "1.000+"; lista não lida |
| Preço/mês | € 29 (+€ 24 pressão/xG pós-jogo) | US$ 16 + impostos | US$ 42 (+US$ 15 odds) | US$ 50 | ~€ 40 num exemplo; tabela fora do ar |
| Teste grátis | 14 dias | Grátis permanente (100 req/dia) | 15 dias | 7 dias | 7 dias; grátis com 3 ligas |
| Entrega | REST | REST | REST + **WebSocket** | REST (pull, cache de 30 s) | REST |
| Origem declarada | Não lida nas notas | Não declarada | **Não declarada** | **Não declarada** ("the live feed") | **Não declarada** |
| Termos | Não lidos | Estudo pessoal não proibido; revenda proibida | Não lidos (404) | Uso comercial; "betting analytics" como caso de uso | Não lidos |
| Renovação | Não verificada | **Sem renovação automática** | Não informada | "Cancel anytime" | Não informada |

Fontes da tabela: Sportmonks ([planos](https://www.sportmonks.com/football-api/plans-pricing/), [FAQ](https://www.sportmonks.com/faq/), [Pressure Index](https://www.sportmonks.com/football-api/football-pressure-index), [cobertura do xG](https://docs.sportmonks.com/v3/tutorials-and-guides/tutorials/expected/coverage)); API-Football ([documentação v3](https://www.api-football.com/documentation-v3), medição interna em `docs/fase-7-ao-vivo.md`); apifootball.com ([documentação](https://apifootball.com/documentation/), [home](https://apifootball.com/)); TheStatsAPI ([live-stats](https://www.thestatsapi.com/docs/api-reference/matches/live-stats.md), [home](https://www.thestatsapi.com/)); SoccersAPI ([OpenAPI](https://docs.soccersapi.com/openapi.yaml), [home](https://soccersapi.com/)).

A segunda tabela traz as fontes descartadas e o motivo, para não serem reabertas sem fato novo.

| Fonte | Por que fica fora |
|---|---|
| **BetsAPI (b365api)** | Tem tudo, até a série minuto a minuto desde 2019, por US$ 30/mês só de futebol. Mas o endpoint devolve o "raw Bet365 body", o produto é organizado por casa de apostas e a licença não é declarada. Revendedor de dados de casa, regra 10 ([docs](https://betsapi.com/docs/), [Bet365 InPlay](https://betsapi.com/docs/bet365/inplay.html)) |
| **SportsAPI Pro** | Promete 1–2 s, WebSocket, xG e "momentum graphs". O JSON usa os mesmos nomes da API interna do Sofascore, e os termos citam "publicly available sources". Provável proxy do Sofascore ([home](https://sportsapipro.com), [termos](https://sportsapipro.com/terms)) |
| **Goalserve** | US$ 200–550/mês; o marketing cita ataques perigosos, mas a amostra oficial do feed não traz o campo; renovação automática sem reembolso ([preços](https://www.goalserve.com/en/sport-data-feeds/soccer-api/prices), [amostra](https://www.goalserve.com/en/sport-data-feeds/soccer-api/sample/5)) |
| **Entity Sport** | A partir de US$ 250; não cita o Brasileirão ([produto](https://www.entitysport.com/football-api/)) |
| **iSports** | US$ 149 pelas 5 europeias, sem ataques perigosos; Brasileirão só com vendas ([promoção](https://www.isportsapi.com/en/promotion.html)) |
| **Statorium** | Coleta manual "from different video and web based sources"; preço não divulgado; site fora do ar ([snippet](https://statorium.com/football-api)) |
| **football-data.org pago** | Estatísticas básicas por € 15, sem ataques nem xG; não diz se atualiza ao vivo ([preços](https://www.football-data.org/pricing)) |
| **FootyStats** | Atualiza "every 20 minutes": não é ao vivo ([API](https://footystats.org/api/)) |
| **AllSportsAPI** | Parece irmã da apifootball; amostras sem ataques; preço não publicado ([doc.](https://allsportsapi.com/soccer-football-api-documentation)) |
| **SportsDataIO, DSG** | Preço só com vendas; sem ataques perigosos nem xG documentados ([SportsDataIO](https://sportsdata.io/developers/data-dictionary/soccer), [DSG](https://datasportsgroup.com/products-api/)) |
| **Sportradar** | O único trial para pessoa física, de 30 dias e 1.000 requisições, que dá cerca de 8 jogos. Os termos proíbem uso "in a betting... capacity" sem aprovação escrita ([termos](https://developer.sportradar.com/terms-and-conditions), [conta](https://developer.sportradar.com/getting-started/docs/your-account)) |
| **Opta, Genius, LSports, StatsBomb** | Vendem só a organizações e operadores, com preço sob consulta ([Stats Perform FAQ](https://www.statsperform.com/faqs/stats-perform-faqs-pricing-licensing/), [Hudl StatsBomb FAQ](https://www.hudl.com/products/statsbomb/faq)) |
| **SportDataAPI, sportapi.ai** | Sites fora do ar (HTTP 522) durante a pesquisa |

## A recomendação: Sportmonks para a pressão, API-Football para o xG

O argumento a favor da Sportmonks é estrutural, não de preço. É a única fonte de preço acessível que publica, com IDs estáveis, os mesmos tipos de dado do feed de scouts (43 e 44). É também a única que vende um índice de pressão por minuto calculado sobre eles: o Pressure Index sai "live as it happens", com um valor por time por minuto, a partir de ataques, ataques perigosos, posse e chutes ([Sportmonks Pressure Index](https://www.sportmonks.com/football-api/football-pressure-index)). Na página de planos, ela afirma que "All plans include the same professional-grade data features" ([planos](https://www.sportmonks.com/football-api/plans-pricing/)). E a página do Enterprise classifica "dangerous attacks" como estatística **Advanced** ([Enterprise](https://sportmonks.com/football-api/enterprise-plan)). Juntando as duas frases, o Starter de € 29 deve trazer ataques perigosos sem add-on. Isso também bate com o que o plano grátis mostrou ao projeto: só posse, escanteios, gols e cartões, coerente com os recursos "Standard" dele.

O argumento contra é o xG. O pacote de € 24 combina o Pressure Index com o **xG Basic, que só sai depois do jogo**. O xG ao vivo (xG Advanced) atualiza a cada 30 a 60 s, segundo a página de cobertura, ou "every couple of minutes", sem passar de 5 min, segundo o FAQ. Ele custa **€ 199/mês no Starter** ([cobertura do xG](https://docs.sportmonks.com/v3/tutorials-and-guides/tutorials/expected/coverage), [FAQ](https://www.sportmonks.com/faq/)). Ou seja, pela Sportmonks o xG ao vivo sai por ~R$ 1.490/mês, inviável. É aí que entra a API-Football Pro: ela já entrega `expected_goals` ao vivo, inclusive no Brasileirão, por US$ 16, sem renovação automática (verificação de 23/11/2026 no CLAUDE.md; medição em `docs/fase-7-ao-vivo.md`). Um repositório independente também viu xG no Brasileirão em 12 de 12 jogos de 2024 ([GitHub PR #371](https://github.com/mpbarbosa/portal_brasileirao/pull/371)). Além disso, o `odds/live` dela atualiza a cada 5 s ([documentação v3](https://www.api-football.com/documentation-v3)). As duas fontes se complementam sem sobreposição cara: uma traz o rótulo de scout, a outra o xG e as odds.

| Combinação | O que cobre | Custo/mês aprox. |
|---|---|---|
| **A. Mínima (recomendada para começar):** Sportmonks Starter (5 ligas) + 1 liga extra (€ 4) + API-Football Pro | Ataques e ataques perigosos (6 competições), xG ao vivo, eventos, escalações, odds ao vivo da API-Football; pressão calculada pelo índice próprio do projeto | € 33 + US$ 16 ≈ **R$ 305** |
| **B. Com o índice pronto:** A + pacote Pressure Index/xG Basic (€ 24) | A + Pressure Index da Sportmonks como segunda hipótese de pressão + xG pós-jogo dela | € 57 + US$ 16 ≈ **R$ 460** |
| C. Alternativa de risco: apifootball Worldwide + odds + API-Football Pro | Ataques perigosos por WebSocket, odds de 65+ casas, xG da API-Football; origem desconhecida, Brasileirão não confirmado | US$ 73 ≈ R$ 430 |
| D. Tudo numa só, com xG ao vivo: Sportmonks Starter + Pressure Index/xG Advanced | Lista completa numa fonte | € 233 ≈ R$ 1.490 (fora do orçamento) |

O começo deve ser a **A**, não a B. O Pressure Index da Sportmonks é uma caixa-preta de pesos desconhecidos. Pela regra 6, ele teria de provar valor no Avaliador como qualquer outro componente, e só somaria no N de tentativas. O índice próprio do projeto já existe, tem pesos declarados e só precisava de ataques perigosos como insumo. A B passa a valer a pena se, depois de algumas semanas de gravação, você quiser comparar as duas definições de pressão como tentativas pré-registradas. A C só entra se a apifootball responder por escrito de onde vêm os dados e a resposta for aceitável. O perfil dela (ataques perigosos mais odds de 65+ casas, sem origem declarada) é o mesmo dos revendedores de feed de odds. A TheStatsAPI (US$ 50) e a SoccersAPI ficam como reserva da A, pelos mesmos motivos e com as mesmas perguntas.

Dois pontos de orçamento precisam ficar explícitos. Primeiro, a combinação A consome ~30% dos R$ 1.000 por mês, então três meses de assinatura esgotam o orçamento inicial antes de a Fase 9 terminar. É preciso decidir de antemão quantos meses de coleta valem esse dinheiro. Segundo, a API-Football não renova sozinha, mas a renovação da Sportmonks não foi verificada. É preciso conferir antes de cadastrar o cartão.

## O que verificar nos testes grátis antes de pagar

O calendário aperta. O Brasileirão 2026 termina em 02/12, então um teste de 14 dias da Sportmonks iniciado agora pega as últimas rodadas ao vivo. Começado depois, o Brasileirão só pode ser conferido com jogos já encerrados até a temporada de 2027. As ligas europeias e a Champions seguem normalmente.

| # | Teste | Fonte | Critério para seguir |
|---|---|---|---|
| 1 | Com o Starter em teste, escolher Premier League, La Liga, Serie A, Bundesliga e Brasileirão; chamar `fixtures/{id}?include=statistics` em jogos ao vivo e ver se os tipos 43 e 44 vêm preenchidos | Sportmonks | Presentes e mudando ao longo do jogo nas 5 ligas |
| 2 | Conferir se a Champions conta como uma das 5 ligas ou exige o add-on de liga extra (€ 4) e se este funciona no Starter | Sportmonks | Preço final das 6 competições por escrito |
| 3 | Medir a latência: horário do gol no `events` contra o horário real, e frequência de mudança dos tipos 43/44 | Sportmonks | Atraso bem abaixo dos 3–7 min da API-Football grátis |
| 4 | Perguntar por escrito a origem dos ataques perigosos (scouts próprios ou feed licenciado de quem) e se os termos permitem estudo pessoal ligado a apostas no papel | Sportmonks | Resposta com licença clara, guardada em `docs/` |
| 5 | Ler os termos e a política de renovação e reembolso | Sportmonks | Sem renovação automática, ou com cancelamento simples |
| 6 | No Pro, medir o atraso de `fixtures/statistics` e do `expected_goals` contra os 3–7 min do grátis | API-Football | Atraso menor que o do grátis; se igual, o xG ao vivo vale pouco para pressão |
| 7 | Chamar `odds/live`: quais casas (há Pinnacle?), se está no Pro, mercados | API-Football | Pelo menos uma casa de referência, gravável pelo coletor |
| 8 | Se considerar a C: no teste de 15 dias, ver se "Dangerous Attacks" vem preenchido no Brasileirão e na Champions e perguntar a origem dos dados | apifootball.com | Origem licenciada declarada; sem isso, descartar |
| 9 | Registrar no N de tentativas, antes de olhar os dados, a hipótese da pressão com ataques perigosos (pesos, janela, critério) | Projeto | Pré-registro feito antes da primeira gravação |

O teste 9 não é burocracia. Trocar o insumo do índice de pressão (chutes e escanteios por ataques perigosos) muda a hipótese, e a regra 7 exige registrá-la antes de ver o resultado.

## O que não foi possível confirmar

A lacuna mais importante é a **presença literal de ataques perigosos no Starter da Sportmonks**: a recomendação depende de uma dedução a partir de duas frases oficiais, e só o teste 1 resolve. Pelas notas, também não foi confirmado:

- **Sportmonks:** se o add-on de liga extra vale no Starter; se a Champions conta como liga; a origem dos dados; os termos; a renovação. Há ainda uma divergência sobre o xG Basic: logo depois do jogo ou 12 h depois.
- **API-Football:** se o Pro atualiza as estatísticas mais rápido que o grátis; quais casas o `odds/live` cobre; se ele entra no Pro. O site bloqueia leitura automatizada, então tudo veio de trechos do buscador ([guia oficial](https://www.api-football.com/news/post/how-to-get-started-with-api-football-the-complete-beginners-guide)).
- **apifootball.com, TheStatsAPI e SoccersAPI:** origem dos dados, termos completos e Brasileirão ao vivo. Na TheStatsAPI, a própria documentação se contradiz sobre o xG ao vivo. Na SoccersAPI, o preço para 6 competições não foi visto (página de preços fora do ar).
- **Todas:** nenhum fornecedor publica a latência das estatísticas de time, só a do placar. Também não há avaliação independente de qualidade do dado ao vivo para nenhuma das candidatas.
- **Origem do "ataque perigoso" nas APIs baratas:** nenhuma fonte primária diz se Sportmonks, Goalserve, Statscore ou outros usam scouts próprios ou revendem um feed. A licença limpa só se comprova perguntando a cada fornecedor.

## Conclusão

A busca mudou a pergunta. "Qual API tem ataques perigosos" tem várias respostas baratas. "Qual API tem ataques perigosos **com origem que se possa defender**" tem, por enquanto, uma resposta provável e não confirmada, a Sportmonks. As mais completas e baratas são justamente as que retransmitem casas de apostas ou o Sofascore. Para um laboratório que pretende um dia operar no mesmo esquema do IntelliQuant, a fonte limpa vale mais que os segundos de latência ganhos.

A implicação mais importante, porém, é sobre o tempo, não sobre o dinheiro. Como ninguém com licença vende histórico minuto a minuto de ataques perigosos, cada mês de assinatura é também o único jeito de construir a amostra que vai validar ou derrubar o índice de pressão. Uma regra de alerta que dispara, digamos, umas poucas vezes por rodada precisa de muitas rodadas para ter significância depois do N. Pelas mesmas contas da Fase 4, isso indica pagar a combinação mínima, gravar tudo desde o primeiro dia e reservar o dinheiro para meses de coleta, não para add-ons.
