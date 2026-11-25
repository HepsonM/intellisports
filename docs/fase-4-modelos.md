# Fase 4 — Modelos pré-jogo contra o mercado: veredito

Concluída em 23/11/2026.

## Veredito honesto

**Nenhum dos dois modelos clássicos tem valor contra o mercado.** O Elo e o Dixon-Coles erram mais que a média do
mercado de sexta/terça (que nem é a casa mais afiada) em todas as medidas, em 8 temporadas e ~11.600 jogos, com
intervalos de confiança inteiros do lado ruim. Apostando onde discordam do mercado, perdem mais que apostar sempre no
favorito: a banca quebra em menos de uma temporada e meia. Pela regra 6, os dois ficam **desligados** para apostas.

Isso era o esperado, e foi escrito antes de rodar. Os dois modelos só veem resultados (e, no Dixon-Coles, gols). O
mercado vê tudo isso **e** lesões, escalações, mudança de técnico, calendário e o dinheiro de apostadores profissionais.

## 1. Os modelos

| Modelo | Arquivo | Como funciona | Hiperparâmetros (da literatura, fixos) |
|---|---|---|---|
| Elo | `forecasting/elo.py` | Rating por time atualizado jogo a jogo, com peso pelo saldo de gols; vira 1X2 por regressão logística ordinal ajustada só com jogos passados | K = 20, vantagem de casa 65, regressão de 1/3 à média entre temporadas |
| Dixon-Coles | `forecasting/dixon_coles.py` | Ataque e defesa por time, gols Poisson com correção para placares baixos (ρ), peso maior para jogos recentes; dá a matriz de placares (1X2, mais/menos, handicap) | ξ = 0,0018/dia (artigo original), janela de 3 anos, ridge 2 |

Os dois tratam o time que sobe: ele começa com a força dos 3 piores da temporada anterior, não com a média da liga
(que o superestimaria). Testes: o Dixon-Coles recupera forças conhecidas numa liga simulada; o Elo é de soma zero,
premia mais a zebra que vence e só prevê depois de ter jogos suficientes para a regressão.

**xG:** não foi testado. Histórico de xG com licença limpa e grátis só existe em 2026/27, para duas ligas: pouco
demais para treinar e avaliar com honestidade (Fase 0).

## 2. Pré-registro e N

Dois testes, registrados antes de rodar em `backend/trials/modelo_*.json`, com o palpite escrito. **N = 2.**
Aquecimento 2016/17 e 2017/18; avaliação 2018/19 a 2025/26; Premier League, Serie A, La Liga e Bundesliga; aposta
quando o lucro esperado pelo modelo passa de 3%, à odd da média do mercado no pré-fechamento, 1% da banca por aposta.

Um modelo de verdade não pode ser registrado como "controle" (senão fugiria do N), e parâmetros desconhecidos são
recusados no registro.

## 3. Resultados

### Qualidade das probabilidades (8 temporadas, todos os jogos)

Log loss: quanto menor, melhor. Diferença = modelo − mercado (positiva = o modelo erra mais), com IC de 95%.

| Mercado | Modelo | Log loss do modelo | Mercado de sexta (média) | Diferença | Fechamento da Pinnacle |
|---|---|---|---|---|---|
| 1X2 | Elo | 0,9873 | 0,9675 | +0,0198 (+0,0167 a +0,0229) | 0,9644 |
| 1X2 | Dixon-Coles | 0,9846 | 0,9675 | +0,0170 (+0,0142 a +0,0199) | 0,9644 |
| Mais/menos 2,5 | Dixon-Coles | 0,6804 | 0,6707 | +0,0097 (+0,0073 a +0,0121) | 0,6680 |

O Dixon-Coles é melhor que o Elo, mas os dois ficam claramente atrás até do mercado de sexta. O fechamento da
Pinnacle é ainda mais difícil.

### Apostas (regra de valor, 3%)

| Modelo | Apostas até a banca quebrar | Quebrou em | ROI (IC 95%) | CLV contra a Pinnacle |
|---|---|---|---|---|
| Elo | 905 | set/2019 | −11,0% (−19,6% a −2,8%) | −5,3% (só 21% das apostas com CLV positivo) |
| Dixon-Coles | 1.352 | abr/2019 | −7,3% (−13,1% a −1,4%) | −5,1% (no 1X2) |

Veredito pelos critérios pré-registrados: **reprovado** nos dois (CLV negativo, Sharpe deflacionado ~0, nenhuma
temporada positiva).

## 4. Por que perdem mais do que apostar sem critério: seleção adversa

| Regra | CLV contra a Pinnacle |
|---|---|
| Controle: sempre no favorito | −3,8% |
| Controle: mercado com ruído aleatório | −5,4% |
| Elo (aposta onde discorda do mercado) | −5,3% |
| Dixon-Coles (idem) | −5,1% |

Os modelos escolhem as apostas tão mal quanto o ruído aleatório, e pior que apostar sempre no favorito. Quando o
modelo discorda muito do mercado, quase sempre é o mercado que sabe de algo (um desfalque, uma escalação), e a linha
anda contra a aposta até o apito. É a **seleção adversa**: o "valor" que o modelo vê é, na maioria, informação que
falta a ele.

## 5. O que não é achado

- **Handicap asiático do Dixon-Coles com ROI de +0,3%** (496 apostas): uma única temporada (2018/19, a banca quebrou
  em abril de 2019), sem fechamento da Pinnacle para medir o CLV, e escolhido depois de olhar o resultado. Não vale
  nada como evidência. Testar isso exigiria um pré-registro novo (soma no N).
- Qualquer liga, faixa de odds ou fase da temporada que "pareça boa" nos recortes da tela segue a mesma regra.

## 6. Limitação do método

A regra da quebra encerra as apostas cedo (as duas bancas quebraram em 2019), então o backtest de apostas cobre
pouco mais de uma temporada. O que cobre as 8 temporadas é a qualidade das probabilidades, e ela basta para o
veredito: um modelo que erra mais que o mercado em todas as temporadas não tem de onde tirar valor.

## 7. Estratégia 1: contexto da tabela na reta final (pedida pelo usuário, 23/11/2026)

**Hipótese pré-registrada** (`trials/estrategia_1_contexto_tabela.json`, N = 3): quando um time já não disputa mais
nada e o adversário ainda disputa, o mercado de sexta subestima o time motivado. "Sem objetivo" é matemático
(`forecasting/table_context.py`): a melhor e a pior colocação ainda possíveis, calculadas só com jogos já disputados,
ficam do mesmo lado de todas as fronteiras (título, 4º, 6º e os 3 últimos). Regra fixa, sem parâmetro: apostar na
vitória do motivado no 1X2, à odd da média de sexta, 1% da banca. 4 ligas, 2016/17 a 2025/26.

**Palpite antes de rodar:** CLV perto de zero ou negativo, reprovação; sinal real só se o CLV fosse positivo.

**Resultado: reprovada.**

| Medida | Valor |
|---|---|
| Apostas | 446 (cerca de 45 por temporada nas 4 ligas) |
| ROI | +1,2% (IC 95%: −9,6% a +12,4%): compatível com sorte |
| CLV contra a Pinnacle | −4,7% (t = −9,6): a odd de sexta do motivado foi pior que a justa de fechamento |
| Temporadas com lucro | 5 de 10 |
| Sharpe deflacionado (N = 3) | 0,26 |

**Diagnóstico (mesmas apostas, sem parâmetro novo):** e se até o fechamento subestimasse o motivado? O motivado
venceu 47,8% das vezes, contra 45,5% que o fechamento da Pinnacle previa: diferença pequena e com **p = 0,18** (teste
binomial), que aparece por acaso com frequência.

| Recorte | Jogos | Esperado pelo fechamento | Vitórias reais |
|---|---|---|---|
| Todos | 446 | 45,5% | 47,8% |
| Motivado em casa | 206 | 49,5% | 48,1% |
| Motivado fora | 240 | 42,1% | 47,5% |

O recorte "motivado fora" parece forte, mas foi visto **depois** de olhar os dados: não é achado. A leitura honesta:
o preço de sexta não erra a favor de quem aposta no motivado (CLV negativo), e não há evidência de que o fechamento
erre. A amostra é pequena por natureza (poucos jogos por temporada cumprem a condição): para detectar uma vantagem de
2 pontos com segurança seriam necessários uns 2.000 jogos.

**Se quiser insistir nessa hipótese**, o caminho honesto é uma **replicação independente**, com pré-registro novo
(soma no N): o Brasileirão de 2012 a 2026 (15 temporadas que não foram olhadas), à odd de fechamento, testando
"o fechamento subestima o time motivado, sobretudo fora de casa". Ou acompanhar a regra no papel, daqui para a frente,
na Fase 9.

### 7.1 Replicação no Brasileirão (Estratégia 2, 23/11/2026)

**Pré-registro** (`trials/estrategia_2_contexto_tabela_brasileirao.json`, **N = 4**): mesma regra, em dados não
olhados para esta hipótese (Brasileirão 2012 a 2026), com as fronteiras do Brasil (título, G4, G6, 12º/Sul-Americana
e Z4). O histórico do Brasil não tem odd de sexta, então a aposta é no apito, à odd de fechamento da média, e o
critério principal muda (pré-registrado): **o motivado vence mais do que o fechamento da Pinnacle previa** (teste
unilateral, p < 0,05). Com preço de fechamento, o CLV é a margem por construção e não serve; o motor exige esse
critério nesse caso e proíbe usá-lo com preço de sexta. Resultado secundário declarado antes (não decide): o
motivado fora de casa.

**Resultado: inconclusivo (107 apostas, abaixo das 300), e sem sinal do efeito.**

| Medida | Valor |
|---|---|
| Apostas em 15 temporadas | 107: com 5 fronteiras (inclusive Sul-Americana e Z4), quase todo time disputa algo até o fim |
| Motivado venceu | 45,8% contra 45,4% previstos pelo fechamento (p = 0,47) |
| ROI à média de fechamento | −6,4% (IC −26% a +16%) |
| Secundário: motivado fora | 55 jogos, 45,5% contra 41,5% previstos (p = 0,27) |
| Motivado em casa | 52 jogos, 46,2% contra 49,6% |

**Leitura honesta:** o efeito principal não replicou (de +2,3 pontos na Europa para +0,4 no Brasil). O recorte
"motivado fora" aparece na mesma direção, mas com 55 jogos isso não é evidência. **Juntar Europa e Brasil num teste
só seria trapaça**: a Europa foi onde o padrão foi visto e não pode servir de prova dele (daria p ≈ 0,04 por
construção do viés).

**Se quiser seguir com o recorte "motivado fora de casa"**, o caminho limpo é um teste novo (N = 5) com muito mais
jogos que nunca foram olhados: o football-data.co.uk tem, de graça e com odd de sexta, outras ligas (França,
Holanda, Portugal, Escócia, Bélgica, Turquia, Grécia) e as segundas divisões (Championship, Serie B, Segunda,
2. Bundesliga). Ou acompanhar a regra no papel daqui para a frente (Fase 9).

### 7.2 Motivado fora de casa em 11 ligas não olhadas (Estratégia 3, 23/11/2026)

**Dados novos:** 11 ligas importadas do football-data.co.uk só para pesquisa (`RESEARCH_LEAGUES`; não entram no
calendário, na OddsPapi nem no painel): Ligue 1, Eredivisie, Primeira Liga, Süper Lig, Championship, League One,
League Two, Serie B, Segunda, 2. Bundesliga e Ligue 2. 2016/17 a 2026/27, ~44.400 jogos, fechamento da Pinnacle em
~94%. Ficaram de fora Escócia, Bélgica e Grécia (a liga se divide no meio da temporada e a conta da tabela não vale).

**Pré-registro** (`trials/estrategia_3_motivado_fora_outras_ligas.json`, **N = 5**), escrito antes de importar: só o
recorte "visitante motivado contra mandante sem objetivo", com as fronteiras de cada liga fixadas antes
(`RESEARCH_BOUNDARIES`: acesso, playoff, Europa e rebaixamento), aposta no apito à odd de fechamento da Pinnacle,
critério principal "vence mais que o fechamento previa".

**Resultado: reprovada, com o efeito na direção contrária.**

| Medida | Valor |
|---|---|
| Apostas | 536 em 10 temporadas e 11 ligas |
| Visitante motivado venceu | **39,6% contra 41,6% previstos pelo fechamento** (p = 0,84) |
| ROI à odd de fechamento da Pinnacle | −10,0% (IC −20,1% a +0,6%) |
| Temporadas com lucro | 4 de 9 |

**Conclusão sobre o contexto da tabela (três testes, N = 3 a 5):** o recorte "motivado fora" nasceu de olhar os
dados (+5,4 pontos na Europa), apareceu menor e sem significância na replicação do Brasil (+4,0, p = 0,27) e
**desapareceu, com sinal trocado, em 11 ligas novas (−2,0)**. É o padrão clássico de um achado de sorte: encolhe a
cada amostra nova. O mercado precifica a situação da tabela, ao menos no fechamento. A hipótese fica **encerrada**;
voltar a ela só com uma ideia nova e outro pré-registro.

**Manutenção:** odds de jogos antigos importadas depois da compressão incham os índices (896 MB depois desta
importação). `scripts/compact_odds.py` recomprime e reindexa: 896 MB → 135 MB, com 4,2 milhões de odds no banco.

## 8. Caminhos possíveis (cada um é um teste novo e soma no N)

1. **Contexto da tabela na reta final** (o que cada time ainda disputa, calculado dos resultados): testa se o mercado
   precifica mal os jogos de quem não disputa mais nada. É a hipótese que o usuário já apontou e a que mais faz
   sentido testar antes de qualquer ajuste de modelo.
2. **Modelo + mercado combinados** (o modelo como correção do preço, não como substituto): é como os modelos costumam
   ser úteis na prática; o ganho esperado é pequeno.
3. **Brasileirão:** margem maior (6,8% na média do mercado) e, em tese, mercado menos eficiente. O histórico não tem
   odd de pré-fechamento, então só a qualidade das probabilidades contra o fechamento é testável agora.
4. **Seguir para a Fase 5** (Agente de Risco, apostas no papel, Modo Aprovação) sabendo que, hoje, nenhum sinal tem
   valor provado: a infraestrutura fica pronta e os sinais continuam desligados até algo passar pelo Avaliador.
