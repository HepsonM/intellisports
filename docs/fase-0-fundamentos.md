# Fase 0 — Fundamentos

Verificação feita em **21/11/2026**. Tudo que diz respeito a lei, preço ou termos de uso pode mudar: refazer a
verificação antes de cada fase que dependa disso e atualizar a data.

Legenda: **[verificado]** = lido na página oficial em 21/11/2026; **[não confirmado]** = só por busca, terceiros ou
página inacessível.

---

## 1. Situação legal no Brasil

### 1.1 A mudança principal: MP nº 1.394, de 25/09/2026

A Lei 14.790/2023 criou o mercado regulado de apostas de quota fixa (operadores autorizados pela Secretaria de Prêmios e
Apostas do Ministério da Fazenda, domínio `.bet.br`). **Esse regime foi substituído.** A Medida Provisória 1.394/2026:

- **proíbe** no país a exploração, a oferta, a intermediação e a publicidade de apostas de quota fixa, inclusive por
  operadores sediados no exterior que atendam pessoas no Brasil (art. 1º) **[verificado]**;
- extingue as autorizações federais em 30 dias, sem indenização (art. 4º), e veda novas (art. 6º) **[verificado]**;
- revoga a maior parte da Lei 14.790/2023 (art. 29). As leis revogadas continuam valendo para os fatos anteriores à MP
  (parágrafo único) **[verificado]**;
- proíbe bancos e instituições de pagamento de processar transações de apostas (art. 14) e manda o Banco Central criar
  um mecanismo para rejeitar Pix ligados a elas (art. 15) **[verificado]**;
- permite o bloqueio de sites (Anatel e CGI.br) e manda as lojas retirarem os aplicativos (arts. 21 e 23)
  **[verificado]**;
- proíbe a publicidade "independentemente da forma de remuneração" (art. 16, §1º), com multa de até 10% do faturamento
  (art. 22) **[verificado]**.

Cronograma da Fazenda: depósitos proibidos desde 25/09/2026; sites fora do ar desde 06/10; devolução dos saldos de 09 a
14/10.

**Tramitação:** a MP ainda **não foi votada**. A vigência foi prorrogada pelo Ato 118/2026 e vai até **04/03/2027**.
Tem dezenas de emendas, uma delas para incluir também os slots. No STF (ADI 8027), o ministro Fux suspendeu os
processos que questionam a MP, mas não a própria MP; a decisão ainda depende do Plenário.

Fontes:
- MP 1.394/2026, texto: <https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/mpv/mpv1394.htm>
- Tramitação no Congresso: <https://www.congressonacional.leg.br/materias/medidas-provisorias/-/mpv/175871>
- Ministério da Fazenda, explicação das regras:
  <https://www.gov.br/fazenda/pt-br/composicao/orgaos/secretaria-de-premios-e-apostas/medida-provisoria-ndeg-1-394-2026-entenda-as-novas-regras-para-as-apostas-de-quota-fixa>
- Agência Câmara: <https://www.camara.leg.br/noticias/1306939-governo-lula-edita-medida-provisoria-que-acaba-com-as-bets-no-pais>
- STF, ADI 8027:
  <https://noticias.stf.jus.br/postsnoticias/stf-suspende-processos-que-questionam-constitucionalidade-de-mp-das-bets/>
- Lei 14.790/2023 com as anotações de revogação: <https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14790.htm>

### 1.2 Pontos pedidos, no estado atual

| Ponto | Situação em 21/11/2026 |
|---|---|
| Quem pode operar (`.bet.br`) | Ninguém. As autorizações foram extintas e a lista de autorizados agora é só histórica. Domínio `.bet.br` (IN SPA/MF 11/2024) **[não confirmado]**, hoje irrelevante |
| Idade mínima e vedações | O art. 26 da Lei 14.790 (menores de 18, atletas, árbitros etc.) foi revogado junto com o resto. O sistema mantém **18+** como regra própria |
| Imposto sobre prêmios | O art. 31 (15% sobre o ganho líquido anual acima da faixa de isenção do IRPF, apuração anual) foi revogado, mas continua valendo para prêmios anteriores à MP **[verificado no planalto]**. Detalhes da Receita (Cosit 157/2026) e valor da isenção **[não confirmado]** |
| Apostar em casa não autorizada | A MP **não prevê infração nem crime para o apostador pessoa física** **[verificado no texto]**. Mas os pagamentos são bloqueados, os sites derrubados, e não existe nenhuma proteção ao consumidor |
| Jogo responsável dos operadores | A Portaria SPA/MF 1.231/2024 (limites, autoexclusão, alertas) ficou sem operadores para regular. A **Plataforma Centralizada de Autoexclusão** continua no ar <https://www.gov.br/pt-br/servicos/plataforma-centralizada-de-autoexclusao-apostas> **[verificado]** |

### 1.3 Ferramenta de análise × sistema que aposta

Nenhuma norma trata expressamente de ferramentas de análise, tips ou alertas **[não confirmado]**. Pelo texto da MP:

- **Sistema que coloca apostas** por alguém: é "intermediação", proibida (art. 1º). **Fora de questão.**
- **Serviço público de tips, afiliado, links para casas:** provavelmente cai em "promova, divulgue ou facilite o acesso"
  (art. 16, §1º). **Fora de questão.**
- **Ferramenta pessoal de estudo, banca fictícia, sem divulgação e sem links para casas:** não aparece em nenhuma
  vedação. É o que o IntelliSports.AI é. *(Leitura própria, não é parecer jurídico.)*

Consequências para o projeto:

1. A banca fictícia continua compatível com a lei.
2. O objetivo de dinheiro real **não tem caminho legal no Brasil hoje**. Só volta a ser discutido se a MP caducar ou for
   rejeitada (prazo 04/03/2027), alterada no Congresso, ou derrubada no STF.
3. Regras técnicas que passam a valer: nenhum link, logo, nome de casa em destaque ou código de afiliado na interface;
   nomes de casas aparecem só como origem de dados ("odd de fechamento: média do mercado"); nada de compartilhar sinais
   publicamente.

---

## 2. Fontes de dados

Câmbio de referência (PTAX de venda do BCB, 19/11/2026): **US$ 1 = R$ 5,89; € 1 = R$ 6,47.**

### 2.1 football-data.co.uk (grátis)

- **Cobertura:** as 5 ligas. Europa: resultados desde 1993/94, odds desde 2000/01. Brasil (arquivo `new/BRA.csv`):
  2012 a 2026.
- **Mercados:** Europa tem 1X2, mais/menos 2,5 e handicap asiático, com abertura e **fechamento desde 2019/20**
  (colunas com "C": `PSCH`, `AvgCH`, `MaxCH`, `BFECH`…). **Brasil: só 1X2 de fechamento.**
- **Casas:** Bet365, Betfred, BetVictor, Bet&Win, Paddy Power, Sky Bet, Betfair Exchange (`BFE*`), máximo e média do
  mercado, e Pinnacle (`PS*`).
- **Problema: a Pinnacle sumiu.** O site avisa que a API da Pinnacle "se tornou instável" desde 23/07/2025. Na Premier
  League 2025/26, `PSCH` fica vazio a partir de 17/01/2026; na 2026/27 não há coluna da Pinnacle. No Brasil, `PSCH`
  está completo de 2012 a 2024 e zerado em 2026.
- **Novo:** xG por jogo (`HxG`/`AxG`) na Premier League e La Liga a partir de 2026/27.
- **Termos:** uso apenas por pessoas físicas; não comercial; sem redistribuição. O texto menciona "bots/scrapers/AI"
  no contexto de produtos comerciais; se um script de download lento é aceito **[não confirmado]**.
- Fontes: <https://www.football-data.co.uk/data.php>, <https://www.football-data.co.uk/notes.txt>

### 2.1b football-data.org (API, conta grátis do usuário)

Serviço **diferente** do football-data.co.uk. Verificado em <https://www.football-data.org/pricing> e
<https://www.football-data.org/coverage> em 21/11/2026, e confirmado pela tela do plano na conta do usuário.

- **Free:** 12 competições, incluindo PL, Serie A, La Liga, Bundesliga e Brasileirão. Placar e calendário com atraso,
  fixtures e tabela. 10 requisições por minuto.
- **Planos pagos:** com placar ao vivo € 12; ML Pack Light € 29 (10 temporadas de histórico); Deep Data € 29
  (escalações, gols e cartões); Standard € 49. Add-ons de odds (só 1X2 pré-jogo, € 15) e de estatísticas (€ 15).
- **Sem odds no grátis.** Casas e fechamento não confirmados no add-on.
- **Histórico no grátis:** não confirmado.
- **Termos:** a página não foi encontrada (404); não confirmado.
- **Papel no projeto:** calendário, resultados e tabela da temporada corrente, de forma legítima (API com token). Não
  substitui os CSVs do .co.uk, que continuam sendo a fonte de odds e fechamento.

### 2.1c OddsPapi (candidata, a testar)

Lido em <https://oddspapi.io/>, <https://oddspapi.io/docs/get-historical-odds> e <https://oddspapi.io/us/legal/terms>
em 21/11/2026.

- API REST de odds de "300+" casas, incluindo **Pinnacle** e **Betfair Exchange**. O próprio site traz contagens
  inconsistentes (300+, 350+, 247).
- **Histórico desde janeiro de 2026**, como série de mudanças de preço (`createdAt`, `price`). No plano grátis, o
  histórico só funciona para jogos já encerrados e não consome cota. Odd de fechamento explícita: não confirmado.
- Grátis: 250 requisições por mês. Preços dos planos pagos: não confirmado. Pagamentos não são reembolsáveis.
- Ao vivo: por polling na v4. WebSocket só na v5, para clientes enterprise.
- Mercados de futebol e cobertura das 5 ligas: não confirmado. O site menciona a proibição no Brasil e diz que alguns
  feeds ainda cotam o Brasileirão.
- Empresa (aparentemente 55-tech) e origem dos dados (licença ou coleta): não confirmado. Os termos proíbem
  redistribuição e raspagem da própria API.
- **Papel possível:** cobrir o buraco da Pinnacle no football-data.co.uk a partir de 2026. Antes de confiar nos dados,
  conferir contra o `BFECH`/`AvgCH` do .co.uk nos jogos em comum.

### 2.1d Comparação de fontes de odds para tempo real (21/11/2026)

Critério: banca fictícia, então a fonte precisa (1) dar a odd do momento com data e hora, (2) dar o fechamento de uma
casa afiada e (3) ter termos que permitam guardar os dados para estudo. Velocidade de nível profissional não é exigida.

| Fonte | Preço útil | Pinnacle | Betfair Exchange | Atualização | Situação |
|---|---|---|---|---|---|
| The Odds API | Grátis (500 créditos); US$ 30 (20 mil) | Sim (região `eu`, tirada do site público, pode atrasar) | Sim | 60 s pré-jogo, 40 s ao vivo | **Recomendada** |
| OddsPapi | Grátis (250 req/mês) + histórico grátis desde jan/2026 | Sim | Sim | Polling; WebSocket só pago | Segunda fonte, para conferência |
| football-data.co.uk | Grátis | Até ~jun/2025 | Sim (1X2) | Semanal (CSV) | Histórico e fechamento do backtest |
| API Betfair, Matchbook, Betdaq, Pinnacle oficial | Grátis ou de pagamento único | — | — | Tempo real | **Descartadas:** exigem conta numa casa de apostas, o que a MP 1.394 inviabiliza |
| odds-api.io, SharpAPI, SportsGameOdds, Unabated, OpticOdds | £ 49 a US$ 2.999/mês ou sob consulta | Casas afiadas só nos planos caros | — | — | Acima do orçamento |
| "bet365 API"/"Pinnacle" na RapidAPI e no Apify | US$ 10+ | — | — | — | **Descartadas:** dados vêm de raspagem |

Conta de créditos da The Odds API: cada chamada custa mercados × regiões e traz todos os jogos de uma liga. Com 2
mercados (`h2h`, `totals`) na região `eu`, cada chamada custa 2 créditos.

Agenda econômica para o pré-jogo, por liga e por rodada: 1 foto de manhã (para os sinais) mais 1 foto alguns minutos
antes de cada horário de início (fechamento). Isso dá cerca de 7 chamadas × 2 créditos = 14 créditos. Para as 5 ligas,
são ~70 créditos por rodada e ~300 por mês: **cabe no plano grátis**. O plano de US$ 30 só se justifica com mais
mercados, fotos mais frequentes ou o ao vivo (Fase 7).

Pendências: confirmar se `spreads` traz o handicap asiático da Pinnacle no futebol; medir o atraso da Pinnacle "do
site público" comparando com a Betfair Exchange na mesma foto.

### 2.2 API-Football (API-Sports)

Site oficial bloqueou o acesso automatizado; números abaixo **[não confirmado]**, a conferir no navegador.

- Planos: Free 100 req/dia, Pro 7.500 (~US$ 19 ≈ R$ 112), Ultra 75.000 (~US$ 29 ≈ R$ 171), Mega 150.000 (~US$ 39).
  Todos com todas as ligas; plano grátis com temporadas históricas limitadas.
- **Odds:** pré-jogo de 1 a 14 dias antes, atualizadas a cada 3 h, **só 7 dias de histórico**. Ao vivo sem histórico.
  Não serve como fonte de fechamento histórico: teremos de gravar as odds nós mesmos.
- Casas disponíveis, latência do ao vivo e qualidade do xG: **[não confirmado]**.
- Fontes: <https://www.api-football.com/pricing>, <https://www.api-football.com/documentation-v3>

### 2.3 The Odds API

- **Planos [verificado]:** grátis 500 créditos/mês; US$ 30 (20 mil ≈ R$ 177); US$ 59 (100 mil ≈ R$ 348); US$ 119;
  US$ 249.
- **Custo:** odds atuais = mercados × regiões por chamada (cada chamada traz todos os jogos de uma liga). Histórico
  = 10 × mercados × regiões, só em plano pago, desde 06/06/2020, com fotos a cada 10 min (até set/2022) e 5 min
  depois.
- **Casas:** `pinnacle` na região `eu` (com aviso de que vem do site público e pode atrasar), `betfair_ex_eu`,
  `betfair_ex_uk`.
- **Ligas:** `soccer_epl`, `soccer_italy_serie_a`, `soccer_spain_la_liga`, `soccer_germany_bundesliga`,
  `soccer_brazil_campeonato`.
- **Mercados:** `h2h` (1X2) confirmado; `totals` e `spreads` no futebol **[não confirmado]**, testar no plano grátis.
- **Termos [verificado]:** permite guardar e treinar modelos; proíbe revender ou redistribuir.
- Fontes: <https://the-odds-api.com/>, <https://the-odds-api.com/liveapi/guides/v4/>,
  <https://the-odds-api.com/sports-odds-data/bookmaker-apis.html>, <https://the-odds-api.com/terms-and-conditions.html>

### 2.4 Sportmonks

- Starter € 29/mês (5 ligas à escolha; Brasileirão entre elas **[não confirmado]**), Growth € 99, Pro € 249.
  Complementos: xG + índice de pressão € 29/mês; odds € 15–24/mês (preço ambíguo); histórico a partir de € 29 (único).
  Teste grátis de 14 dias com cartão. Pinnacle no feed padrão de odds.
- **Só faz sentido na Fase 7**, se o índice de pressão e o xG ao vivo da API-Football forem fracos.
- Fonte: <https://www.sportmonks.com/football-api/plans-pricing/>

### 2.5 xG histórico

| Fonte | Situação | Usar? |
|---|---|---|
| Understat | 5 ligas europeias desde 2014/15; sem termos publicados; só por raspagem; estava fora do ar | **Não** (regra de não raspar) |
| FBref | Perdeu o xG (Opta) em jan/2026; os termos proíbem usar os dados em modelos de previsão | **Não** |
| StatsBomb open data | Licença com atribuição; cobertura esparsa das nossas ligas; nada do Brasil | Só para estudo pontual |
| football-data `HxG/AxG` | Premier League e La Liga, a partir de 2026/27 | Sim, daqui para frente |
| Sportmonks (complemento) | Pago | Só se precisar |

**Conclusão honesta:** não há xG histórico longo com licença limpa e grátis. Os modelos da Fase 4 começam com gols e
finalizações; o xG entra como hipótese a testar quando houver dado legítimo.

### 2.6 Referência "afiada" para o fechamento

A **odd de fechamento da Pinnacle** (margem baixa, aceita apostadores profissionais, ajusta a linha pelo dinheiro
informado) é o padrão da literatura. Proposta, dado o buraco a partir de 2025:

| Período | Referência de fechamento sem margem |
|---|---|
| Até ~jun/2025 | Pinnacle (`PSC*`) |
| De jul/2025 em diante | Betfair Exchange (`BFEC*`, ajustada pela comissão) e média do mercado (`AvgC*`), as duas registradas |
| Ao vivo (Fase 5+) | Gravada por nós via The Odds API (`pinnacle` + `betfair_ex_eu`), no último instante antes do apito |

O Avaliador vai reportar o CLV separado por referência, para nunca misturar uma régua com outra.

### 2.7 Combinação mais barata por fase (orçamento R$ 1.000)

| Fase | Fontes | Custo mensal |
|---|---|---|
| 0–3 | football-data | R$ 0 |
| 4 | football-data + The Odds API grátis (testar mercados e casas) | R$ 0 |
| 5–6 (apostas no papel com a odd do momento) | The Odds API 20K para capturar odds e fechamento | ~R$ 177 |
| 7–9 (ao vivo) | + API-Football Pro (ou Ultra) | ~R$ 290 a 350 |

Com cerca de R$ 300/mês, R$ 1.000 cobrem ~3 meses de ao vivo, que é exatamente o mínimo da Fase 9. O custo da API do
Claude sai do mesmo orçamento. **Proposta:** só pagar algo a partir da Fase 5, e só se a Fase 4 mostrar algum sinal.
Se a Fase 4 não mostrar valor, o gasto com dados pode continuar em zero.

---

## 3. Honestidade sobre o mercado

### 3.1 Margem (overround)

A soma das probabilidades implícitas passa de 100%; o excesso é a margem.

**Medido na Fase 2 (21/11/2026)** com ~21.900 jogos do football-data.co.uk, margem média no fechamento:

| Mercado | Pinnacle | Betfair Exchange (sem comissão) | Bet365 | Média do mercado |
|---|---|---|---|---|
| 1X2, ligas europeias | 2,5–2,6% | 0,5% | 5,5–5,6% | 4,3–4,9% |
| Mais/menos 2,5 | 3,0–3,1% | 0,5–0,6% | 5,0–5,1% | 5,0–5,3% |
| Handicap asiático | 2,1–2,2% | 0,5–0,6% | 2,8–2,9% | 4,0–4,2% |
| 1X2, Brasileirão | 3,1% | 0,6% | 6,6% | 6,8% |

No pré-fechamento as margens são um pouco maiores (Pinnacle +0,2 ponto). Tabela completa na tela Dados.

Faixas estimadas antes da medição (mantidas para registro):

| Mercado | Casa afiada (Pinnacle) | Casa comum (Bet365 e similares) |
|---|---|---|
| 1X2, ligas grandes | ~2–3% | ~4–6% |
| Mais/menos 2,5 | ~2–3% | ~5–7% |
| Handicap asiático | ~1,5–2,5% | ~4–6% |
| Brasileirão | um pouco maior que nas europeias | ~5–8% |

Betfair Exchange não tem margem embutida, mas cobra comissão sobre o lucro líquido (tipicamente 2–5%).

Remover a margem não é só dividir pela soma (método proporcional): a margem não se distribui igualmente. A casa
carrega mais nas zebras (o **viés favorito–zebra**), por isso os métodos de Shin e power costumam calibrar melhor. É o
análogo a calibrar um classificador cujas saídas não somam 1: a normalização ingênua preserva a ordem mas distorce as
caudas.

### 3.2 O que a literatura diz

Referências de memória; não verifiquei os textos hoje.

- **Dixon & Coles (1997):** o modelo de Poisson com correção de placares baixos chegou a dar retorno positivo no
  mercado inglês dos anos 1990, quando as casas eram bem menos eficientes.
- **Forrest, Goddard & Simmons (2005):** as odds das casas superaram um modelo estatístico bem especificado como
  previsoras, e a vantagem do mercado cresceu com o tempo.
- **Hvattum & Arntzen (2010):** modelos baseados em Elo ficaram atrás das probabilidades implícitas nas odds.
- **Štrumbelj (2014):** o método de Shin dá probabilidades melhores que a normalização simples.
- **Kaunitz, Zhong & Kreiner (2017):** apostar quando uma casa comum oferece odd acima do consenso deu lucro no papel e
  com dinheiro, até as contas serem limitadas. O lucro veio do erro de preço das casas comuns em relação ao consenso,
  não de prever melhor o jogo.
- **Wunderlich & Memmert (2020):** retorno de apostas é uma medida ruidosa de qualidade de previsão. Acertar mais não
  implica ganhar.

**Resumo honesto:** o fechamento da Pinnacle (e da Betfair) é um dos melhores previsores públicos que existem. Um
modelo feito só com resultados públicos (Elo, Poisson) provavelmente **empata com o mercado antes da margem e perde
depois dela**. Onde costuma haver alguma vantagem: odds de abertura ou antigas que ainda não absorveram informação,
casas comuns atrasadas em relação ao consenso, ligas menos líquidas (o Brasileirão é candidato) e notícias (escalação)
antes de o mercado reagir. Um **veredito "sem valor"** na Fase 4 é um resultado legítimo e provável.

**Expectativa realista:** CLV médio entre 0% e +2% contra o fechamento sem margem já seria muito bom; ROI de longo
prazo de poucos por cento, com variância enorme. Qualquer backtest com ROI de dois dígitos e muitas apostas é suspeita
de vazamento até prova em contrário.

### 3.3 CLV: por que é a métrica principal

```
CLV = odd_apostada / odd_justa_de_fechamento − 1
odd_justa_de_fechamento = 1 / p_fechamento_sem_margem
```

Analogia: o fechamento é a previsão do "modelo de consenso" com a maior quantidade de informação e de dinheiro
informado. Comprar sistematicamente acima desse preço é como entrar em um ativo abaixo do preço justo que o mercado
confirma logo depois: o lucro esperado existe antes de o resultado sair.

O motivo estatístico é a variância. Uma aposta a odd 2,0 tem retorno de +1 ou −1: desvio-padrão ≈ 1 por aposta.

- O erro-padrão do ROI depois de N apostas é ≈ 1/√N. Com 1.000 apostas, ±3,2 pontos percentuais.
- Para distinguir um ROI verdadeiro de +2% de zero com dois erros-padrão: N ≈ (2/0,02)² = **10.000 apostas**. Anos de
  dados.
- O CLV por aposta varia poucos pontos percentuais (desvio-padrão da ordem de 5%). Com 100–300 apostas já dá para ver se
  o CLV médio é positivo.

O CLV é um estimador de baixa variância do valor esperado; o ROI é o estimador ruidoso. A decisão "este componente
prova valor" vai usar CLV como critério principal, ROI e calibração (Brier, log loss, curva) como critérios de apoio, e
o N de tentativas no desconto (Deflated Sharpe ou teste de White).

---

## 4. Jogo responsável desde o primeiro dia

Mesmo no papel, o produto treina hábitos. A partir da Fase 1, o sistema tem:

1. **Faixa fixa no painel:** "Somente banca fictícia. A maioria dos apostadores perde dinheiro por causa da margem das
   casas." Não pode ser fechada.
2. **Confirmação de 18+** no cadastro.
3. **Página "Onde pedir ajuda"** sempre acessível no menu: UBS (porta de entrada), CAPS, Meu SUS Digital (autoteste),
   Disque 136, CVV 188 e SAMU 192 em emergência. Plataforma Centralizada de Autoexclusão (se o serviço continuar ativo).
   Fontes: <https://www.gov.br/saude/pt-br/campanhas-da-saude/2026/apostas-online> **[verificado]** e
   <https://www.gov.br/saude/pt-br/assuntos/saude-de-a-a-z/s/suicidio-prevencao> (CVV) **[não confirmado]**.
4. **Pausa voluntária:** o usuário trava o sistema por X dias; a trava não pode ser desfeita antes do prazo.
5. **Regras no código, com teste:** proibido martingale, "recuperar perdas", aumentar a aposta depois de perder; pausa
   obrigatória depois do stop diário (a partir da Fase 5).
6. **Sem gamificação:** nada de sequências de vitórias, confete, ranking, "dica quente" ou contagem regressiva para o
   jogo. Linguagem neutra ("sinal", "valor estimado").
7. **Sem links, logos ou códigos de afiliado de casas de apostas** (exigência também da MP 1.394).
8. **Notificações com horário de silêncio** e nunca chamando para apostar.
9. **Relatório de realidade:** o resultado no papel sempre ao lado da margem paga no período.

---

## 5. Plano da Fase 1 (Base)

### 5.1 Estrutura

```
IntelliSports/
├── compose.yaml                 # name: intellisports, perfis dev e prod
├── .env.example                 # sem segredos
├── .pre-commit-config.yaml      # gitleaks, ruff, prettier
├── .github/workflows/ci.yml
├── docs/                        # um arquivo por fase + pré-registros
├── backend/
│   ├── pyproject.toml / uv.lock / Dockerfile (dev e prod) / alembic.ini
│   ├── intellisports/
│   │   ├── config.py            # get_settings(), SecretStr, assert_paper_mode
│   │   ├── logging_config.py    # JSON com lista de campos permitidos
│   │   ├── risk_limits.py       # tetos fixos (constantes já na Fase 1; motor de risco na Fase 5)
│   │   ├── models.py
│   │   ├── security/            # passwords, tokens, totp, vault
│   │   ├── api/                 # main, deps, auth, connections, onboarding, health
│   │   └── services/            # connections, onboarding
│   ├── alembic/versions/
│   ├── scripts/
│   └── tests/
└── frontend/
    └── src/
        ├── app/                 # login, (app)/{page, onboarding, configuracoes/{conexoes,seguranca}, aprendizado, ajuda}
        ├── components/          # ui/, app-shell, auth-gate, states, term, glossed-text, chart-guide, onboarding/
        └── lib/                 # api, stores, glossary, types, utils
```

### 5.2 O que reaproveitar do IntelliQuant (copiar e adaptar, sem importar)

| Peça | Origem no IntelliQuant | Adaptação |
|---|---|---|
| Senhas Argon2 com tempo constante | `security/passwords.py` | Igual |
| JWT access 15 min + refresh opaco rotativo com detecção de reuso | `security/tokens.py`, `api/auth.py` | Cookie `is_refresh` |
| 2FA TOTP com proteção contra reuso de código | `security/totp.py` | Igual |
| Limite de tentativas de login (5 em 15 min) | tabela `login_failures` | Igual |
| Cofre Fernet + mascaramento `****a1b2` | `security/vault.py`, `api/connections.py` | Provedores: football-data (sem chave), API-Football, The Odds API, Sportmonks, Anthropic |
| Guarda do modo demo | `config.assert_demo_mode` | `BETTING_MODE`: qualquer valor ≠ `paper` → `RealBettingForbiddenError` |
| Tetos de risco "só aperta" | `risk_limits.py`, `services/risk.py` | Os tetos desta área (1%, 3%, 15%, ¼ de Kelly, faixa de odds 1,40–5,00) |
| Erros `{"detail": {"code","message"}}`, logs JSON, `/api/health` | `api/deps.py`, `logging_config.py`, `api/main.py` | Igual |
| Compose com TimescaleDB, Redis, limites, polling no Windows | `compose.yaml` | `name: intellisports`; API 18100, painel 3100; Postgres 15433 e Redis 16380 (só em 127.0.0.1) |
| Painel: shell, tema, estados, glossário, "Como ler este gráfico" | `app-shell.tsx`, `globals.css`, `states.tsx`, `glossary.ts`, `term.tsx`, `glossed-text.tsx`, `chart-guide.tsx` | Cor de destaque verde-gramado; glossário com os termos de futebol e apostas |
| Onboarding com progresso salvo | `onboarding/`, `api/onboarding.py` | Os 9 passos do CLAUDE.md como esqueleto; conteúdo dos passos 1–4 já na Fase 1 |
| Qualidade | `pyproject.toml`, `.pre-commit-config.yaml`, `ci.yml` | Versões fixadas, conferidas no momento da instalação |

### 5.3 Testes da Fase 1

- **Segurança:** hash e verificação de senha; expiração e tipo do JWT; rotação de refresh e revogação total quando um
  token antigo reaparece; TOTP com janela e sem reuso; 429 depois de 5 falhas; cadastro fechado depois da primeira
  conta.
- **Cofre:** cifra e decifra; chave errada falha sem vazar nada; a API nunca devolve segredo (só `****xxxx`); segredos
  não aparecem em `repr` nem nos logs.
- **Modo papel:** `BETTING_MODE=paper` sobe; qualquer outro valor (`real`, `live`, vazio, `PAPER ` com espaço) falha
  com erro explícito.
- **Tetos de risco:** as constantes existem e a validação recusa qualquer valor do usuário acima do teto.
- **API:** formato de erro em português; `/api/health`; configuração incompleta impede a API de subir.
- **Frontend:** `tsc` estrito, lint e build; estados de carregamento, vazio e erro nas telas da fase.
- **Infra:** `docker compose --profile dev up` sobe sem conflito com o IntelliQuant rodando; gitleaks no pre-commit e
  na CI.
