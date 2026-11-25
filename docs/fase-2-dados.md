# Fase 2 — Dados históricos

Concluída em 22/11/2026.

## Como rodar

Todos os comandos rodam dentro do container da API, que já tem o banco e o cofre. As chaves vêm do cofre (cadastro em
Configurações > Conexões) ou do `.env`, e nunca são impressas.

```powershell
# Histórico de resultados, estatísticas e odds (football-data.co.uk). Uma requisição a cada 4 s, com cache.
docker compose exec api-dev python scripts/import_football_data_co_uk.py
docker compose exec api-dev python scripts/import_football_data_co_uk.py --refresh   # temporada atual de novo

# Calendário da temporada atual (football-data.org): 5 requisições. Também há o botão no Painel.
docker compose exec api-dev python scripts/sync_football_data_org.py

# Fechamento da Pinnacle desde 13/01/2026 (OddsPapi). ~5,5 s por jogo; retoma de onde parou.
docker compose exec api-dev python scripts/import_oddspapi_history.py
docker compose exec api-dev python scripts/import_oddspapi_history.py --league EPL --limit 20
```

Os arquivos brutos ficam em `backend/data/raw/` (fora do Git).

## 1. football-data.co.uk: o histórico

- **20.539 jogos disputados e ~1,08 milhão de odds.** Europa de 2016/17 a 2026/27; Brasileirão de 2012 a 2026.
  (Antes eu tinha citado ~21.900 jogos e ~1,25 milhão de odds: estava errado. Os números certos são os totais
  registrados em cada importação, conferidos no banco.)
- Rodar o importador de novo só regrava temporadas cujo arquivo mudou (`--force` regrava tudo).
- Odds em dois momentos: **pré-fechamento** (coletado na sexta ou terça à tarde) e **fechamento**. Mercados 1X2,
  mais/menos 2,5 e handicap asiático. No Brasil, só 1X2.
- Estatísticas por jogo: finalizações, no alvo, escanteios, faltas, cartões. xG (`HxG`/`AxG`) só em 2026/27 na
  Premier League e na La Liga.
- Único jogo pulado: Chapecoense × Atlético-MG de 2016, que não aconteceu (acidente aéreo).
- Margens medidas: tabela em `docs/fase-0-fundamentos.md` e na tela Dados.

## 2. football-data.org: calendário da temporada atual

- Uma requisição por liga traz a temporada inteira (jogos passados e futuros), com horário em UTC, rodada e status.
- Plano grátis: 10 requisições por minuto, placar e status com atraso. Sem odds (o pacote de odds é pago).
- **Fuso horário do football-data.co.uk confirmado:** o horário convertido de Europe/London bateu exatamente com
  o UTC do football-data.org em **todos os 410 jogos europeus** de 2026/27 e em 347 de 350 do Brasileirão 2026 (os
  3 restantes são jogos remarcados).
- Jogos futuros entram no banco com `status = scheduled`. Quando o football-data.co.uk importa o resultado, o mesmo
  jogo é atualizado (sem duplicar). Os dados do football-data.co.uk (placar, estatísticas, odds) têm prioridade.
- Painel: "Jogos de hoje e dos próximos dias", com horário de Brasília e o botão "Atualizar calendário" (no máximo
  uma atualização a cada 5 minutos).

## 3. OddsPapi: o fechamento da Pinnacle a partir de 2026

### 3.1 O que foi confirmado na API (22/11/2026)

| Item | Resultado |
|---|---|
| Cota grátis | 250 requisições por mês (zera no dia 1º, 00:00 UTC) |
| Chamadas grátis | `/v4/account` (contadores da conta) e `/v4/historical-odds` (histórico de um jogo encerrado) |
| Chamadas pagas usadas | `/v4/tournaments`, `/v4/markets` e `/v4/fixtures` (1 por liga). Total gasto até agora: 6 |
| Início do histórico | **13/01/2026.** Jogos anteriores (testados: 26/12/2024, 13/09/2025, 07/01/2026) devolvem 404 |
| Nome da Pinnacle | `pinnacle` funciona no histórico do plano grátis; `pinnacle+30` traz os mesmos preços 30 s depois |
| IDs das ligas | Premier League 17, Serie A 23, LaLiga 8, Bundesliga 35, Brasileirão 325 |
| IDs dos mercados | 1X2 = 101 (101 casa, 102 empate, 103 fora); mais/menos 2,5 = 1010 (1010 mais, 1011 menos); handicap asiático = um mercado por linha (ex.: 1068 = −0,5) |
| Sinal do handicap | Handicap do mandante, igual ao football-data.co.uk (conferido em Aston Villa × Brentford: −0,5 a 2,00 com 1X2 a 1,99) |
| Formato | Série completa de mudanças de preço (`createdAt`, `price`, `limit`, `active`), em ordem cronológica, inclusive durante o jogo |
| Tamanho e velocidade | A resposta traz ~110 mercados com a série completa: 1 a 40 MB de JSON por jogo. Sem gzip, ~16 a 37 s por jogo; com gzip (~10× menos dados) e a espera de 5 s contada do início da chamada anterior, ~5,5 s, o limite da própria API |

### 3.2 Duas armadilhas encontradas nos dados

1. **O mercado ao vivo começa no horário marcado, não no apito real.** Em Liverpool × Burnley (17/01/2026,
   marcado para 15:00 UTC, apito às 15:01:08), às 15:00:08 a margem do 1X2 saltou de 3,7% para 7,2% e o limite caiu
   de ~85 mil para ~17 mil. Usar o apito real como corte misturaria preço ao vivo com fechamento. O primeiro teste
   fez exatamente isso e apareceu como um viés sistemático (o favorito sempre ~3 p.p. menos provável que na
   Betfair). **Corte adotado: o último preço antes do horário marcado.**
2. **A coleta da fonte tem buracos**, sobretudo nas primeiras semanas (logo depois de 13/01). Em alguns jogos, o
   último preço era de 6 a 11 dias antes. **Regra adotada:** só é fechamento se algum preço do mercado mudou na
   última hora antes do horário marcado. Os jogos que não passam ficam sem fechamento da Pinnacle, em vez de ganhar
   um preço velho.

### 3.3 O que é gravado

- Fechamento da Pinnacle (`source = oddspapi`, `bookmaker = pinnacle`, `phase = closing`) em 1X2, mais/menos 2,5 e
  na linha principal do handicap asiático (a de preços mais equilibrados, como no football-data.co.uk).
- A série completa de cada jogo, só desses mercados, comprimida em `backend/data/raw/oddspapi/historical/`.
  Ela permite derivar depois outros momentos (por exemplo, o preço 24 h antes do jogo) sem nova chamada.
- A margem da tela Dados continua só com o football-data.co.uk, para não misturar momentos de coleta diferentes.

### 3.4 Resultado e conferência (22/11/2026)

Download completo: 1.509 jogos encerrados entre 13/01/2026 e 22/11/2026, ~2,5 h com gzip, cota gasta 11 de 250.

| Liga | Jogos na fonte | Pareados | Fechamento 1X2 | Mais/menos 2,5 | Handicap |
|---|---|---|---|---|---|
| Premier League | 279 | 279 | 259 (93%) | 258 | 260 |
| Serie A | 303 | 303 | 274 (90%) | 271 | 274 |
| La Liga | 319 | 319 | 295 (92%) | 274 | 295 |
| Bundesliga | 255 | 253 | 228 (90%) | 198 | 228 |
| Brasileirão | 355 | 355 | 347 (98%) | 347 | 347 |

- **Pareamento:** os 2 jogos sem par na Bundesliga são o playoff de rebaixamento (Wolfsburg × Paderborn, maio de
  2026), que não é jogo da liga. O "Borussia Monchengladbach" ficou sem par na primeira rodada por 1 voto (27 contra
  14, a regra pede o dobro): em horários com até 5 jogos simultâneos, só o horário divide os votos. Corrigido com
  eliminação progressiva (os times já pareados deixam de ser candidatos), com teste reproduzindo o caso.
- **Jogos sem fechamento (2% a 10%):** quase todos nas primeiras semanas depois de 13/01, quando a coleta da fonte
  ainda tinha buracos (Serie A em janeiro: 5 de 28). De fevereiro em diante a cobertura fica perto de 100%.
- **Mais/menos com menos fechamentos** que o 1X2 na Bundesliga e na La Liga: em alguns jogos a fonte parou de
  atualizar esse mercado antes do jogo. A regra da última hora vale para cada mercado separadamente.

Conferência do 1X2, probabilidades sem margem, nos mesmos jogos (também na tela Dados):

| Liga | Contra a Betfair: jogos, diferença média, viés no mandante | Contra a média do mercado | Margem da Pinnacle |
|---|---|---|---|
| Premier League | 229 · 0,48 p.p. · −0,12 p.p. | 250 · 0,58 · +0,11 | 2,82% |
| Serie A | 244 · 0,54 · −0,14 | 265 · 0,66 · −0,02 | 2,96% |
| La Liga | 255 · 0,52 · −0,15 | 286 · 0,62 · +0,10 | 2,94% |
| Bundesliga | 201 · 0,55 · −0,25 | 219 · 0,63 · −0,00 | 3,00% |
| Brasileirão | 313 · 0,47 · −0,21 | 342 · 0,69 · +0,31 | 3,10% |

**Veredito: os dados são confiáveis.** A Pinnacle da OddsPapi discorda da Betfair em ~0,5 p.p. por resultado, o
esperado entre duas casas afiadas. O viés é pequeno e muda de sinal conforme a referência: a Pinnacle fica entre a
Betfair e a média do mercado, como deveria. Antes da correção do corte no horário marcado, o viés era de ~3 p.p.

Margem da Pinnacle no fechamento (OddsPapi): 1X2 2,8–3,1%, mais/menos 3,0–3,6%, handicap asiático 2,0–2,1%. Um
pouco acima dos 2,5–2,6% do 1X2 no football-data.co.uk.

**Cobertura do fechamento da Pinnacle (as duas fontes somadas), jogos disputados:**

| Temporada | Premier League | Serie A | La Liga | Bundesliga | Brasileirão |
|---|---|---|---|---|---|
| 2024/25 (Brasil 2025) | 100% | 100% | 100% | 100% | 88% |
| 2025/26 (Brasil 2026) | 95% | 93% | 94% | 94% | 97% |
| 2026/27 (até agora) | 100% | 100% | 99% | 98% | — |

Antes da OddsPapi, 2025/26 tinha só ~50–55% (a Pinnacle sumiu do football-data.co.uk em janeiro). Depois dela:
~91% a 95%. O buraco que sobra são as primeiras semanas depois de 13/01, quando a coleta da OddsPapi ainda falhava.

**Para manter atualizado:** rodar `import_oddspapi_history.py` depois de cada rodada. Ele só baixa os jogos novos e
gasta 1 requisição por liga. As 3 rodadas finais do Brasileirão (até 02/12) entram assim.

## 4. The Odds API: o que ela entrega para a Fase 5

Teste de 22/11/2026 na Premier League, com `pinnacle` e `betfair_ex_eu` (3 créditos; restam 497 de 500):

- **Handicap asiático da Pinnacle: sim.** O mercado `spreads` traz a linha principal, inclusive as de quarto
  (±0,25, ±0,75). Só a linha principal.
- **Mais/menos: só a linha principal.** Nos 21 jogos, a linha era 2,75 ou 3,0 na maioria; **2,5 em só 4 jogos.**
  Para o mais/menos 2,5 ao vivo, a Fase 5 precisa ou do mercado `alternate_totals` (por jogo, mais créditos), ou
  de um modelo que avalie a linha principal de cada jogo. Decisão adiada para a Fase 4/5.
- **Betfair Exchange:** só 1X2 (`h2h` e `h2h_lay`) na região `eu`.

## 5. Pareamento dos times entre as fontes

Cada fonte escreve os nomes de um jeito ("Arsenal FC", "Arsenal"; "Club Atlético de Madrid", "Ath Madrid"). O nome
canônico é o do football-data.co.uk, e os outros ficam na tabela de apelidos (`team_aliases`).

- **Pareamento pelos jogos, não pelos nomes:** um jogo da outra fonte e um jogo já gravado no mesmo horário (e com o
  mesmo placar, quando a fonte traz placar) são votos de que os mandantes são o mesmo time, e os visitantes também.
  O par só é aceito com pelo menos 2 votos e o dobro do segundo colocado.
- Na OddsPapi, sem placar, a evidência é só o horário (até 15 min). Jogos simultâneos geram votos falsos, mas o par
  verdadeiro se repete muito mais ao longo da temporada.
- Sem jogos em comum (início de temporada), vale a semelhança de nomes, só se for alta e sem empate.
- Eliminação progressiva: a cada rodada de votação, os times do banco já pareados deixam de ser candidatos. Foi o que
  resolveu o Gladbach (seção 3.4).
- Resultado: **98 de 98 times** do football-data.org e todos os times das 5 ligas na OddsPapi, conferidos
  manualmente, incluindo os difíceis (Athletic Club → Ath Bilbao, Club Atlético de Madrid → Ath Madrid).

## 6. Armazenamento e compressão

Medido em 22/11/2026, depois da migração 0004:

| O quê | Antes | Depois |
|---|---|---|
| Tabela de odds (`odds_quotes`) | 261 MB | 32 MB (partes antigas: 261 → 21 MB, ~12×) |
| Banco inteiro | 277 MB | 51 MB |
| Arquivos brutos (`backend/data/raw`) | ~132 MB | sem mudança (OddsPapi deve chegar a ~210 MB) |

- `odds_quotes` é uma hypertable do TimescaleDB, particionada pelo horário do jogo em partes de 90 dias.
- Compressão agrupada por casa e mercado (`segmentby = bookmaker, market`), ordenada por jogo. É como os relatórios
  leem: uma casa, um mercado, muitos jogos.
- Política automática: comprime as partes com jogos de mais de 120 dias. A temporada atual fica sem comprimir porque
  ainda recebe atualizações. Inserir ou apagar numa parte comprimida funciona, só que mais devagar.
- A coluna `id` saiu (nada a usava) e a chave passou a ser a natural, incluindo o horário do jogo, que o TimescaleDB
  exige em toda chave única.
- Consultas da tela Dados conferidas depois da migração: mesmos números, 1 a 3 s.
- A migração não tem volta automática: para desfazer, recria-se a tabela e reimportam-se os dados de
  `backend/data/raw`.

## 7. Testes

175 testes no backend (eram 119), ruff e mypy limpos; lint, tipos e Prettier do frontend passando. Novos:

- `test_http.py`: pedido e leitura de resposta comprimida (gzip), inclusive em respostas de erro.

- `test_football_data_org.py`: leitura da resposta, status, pareamento por placar e data, gravação sem duplicar,
  remarcação vence cancelamento, apelido gravado reaproveitado, erros traduzidos, intervalo entre atualizações.
- `test_team_matching.py`: nomes, votos, jogos simultâneos, janela de horário, dois times apontando para o mesmo,
  **eliminação progressiva** (o caso do Gladbach).
- `test_oddspapi.py`: **o corte no horário marcado ignora o preço ao vivo** (o caso real de Liverpool × Burnley),
  série velha não vira fechamento, mercado incompleto ou suspenso é descartado, linha principal do handicap,
  reserva de cota, erros, cache, importação de ponta a ponta e segunda rodada só do cache, nova tentativa quando a
  fonte pede calma (só no histórico, que é grátis), espera de 5 s descontando o tempo de resposta.
- `test_credentials.py`: cofre primeiro, `.env` depois, credencial de outro usuário não vaza.
- `test_data_quality.py`: conferência de fontes com probabilidades sem margem; margem só do football-data.co.uk.

## 8. Limitações e pontos em aberto

- **Origem dos dados da OddsPapi** (empresa e licença) segue sem confirmação. Os termos proíbem redistribuição; aqui
  o uso é pessoal e os dados não saem da máquina.
- **Pinnacle de jun/2025 a 12/01/2026:** o football-data.co.uk tem cobertura parcial (~50–55% em 2025/26) e a
  OddsPapi não tem histórico antes de 13/01/2026. Nesse período o CLV usa a Betfair e a média do mercado.
- **xG:** só 2026/27 na Premier League e na La Liga. Fontes grátis com licença limpa não existem (Fase 0).
- **Pré-fechamento da OddsPapi:** ainda não gravado. A série completa está em disco para isso.
- **Placar do football-data.org** no plano grátis chega com atraso; serve para o calendário, não para o ao vivo.
