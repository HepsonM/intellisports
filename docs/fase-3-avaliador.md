# Fase 3 — Motor de avaliação (Avaliador)

Concluída em 23/11/2026. Entrega: o motor de backtest, as métricas, o pré-registro com contagem de tentativas, a
tela Avaliação e os 4 controles que provam que o motor não inventa lucro. Nenhum modelo de verdade ainda: eles entram
na Fase 4, já medidos por esta régua.

## Como rodar

```powershell
# Pelo painel: Avaliação > Registrar um controle (registra e roda).
# Pela linha de comando (registra se ainda não existir, roda e imprime o veredito):
docker compose exec api-dev python scripts/run_trial.py trials/controle_2_favorito.json
```

Os pré-registros dos controles ficam em `backend/trials/*.json`, versionados com o código.

## 1. Como o motor funciona

| Parte | Arquivo | O que faz |
|---|---|---|
| Remoção da margem | `services/odds_math.py` | Proporcional, Shin e power. Shin e power tiram mais margem da zebra (viés favorito-zebra) |
| Plausibilidade | `services/odds_math.py` | Mercado com soma de probabilidades fora de 100–120% (99,5–120% na Betfair) é erro de dado e fica de fora |
| Dados | `evaluation/dataset.py` | Separa `MatchInfo` (o que se sabia antes do jogo) de `MatchResult` (placar) e do fechamento (só para as métricas) |
| Linha do tempo | `evaluation/engine.py` | Evento "decidir" no momento da coleta da odd; evento "revelar" 2h15 depois do apito; em ordem de horário |
| Apostas | `evaluation/staking.py` | Regra de valor (EV ≥ folga mínima) ou regras de controle; tetos de `risk_limits.py` em cada aposta |
| Liquidação | `evaluation/settlement.py` | 1X2, mais/menos e handicap asiático, com linhas de quarto (meio ganho, meia perda) e devolução |
| Métricas | `evaluation/metrics.py`, `stats.py` | Log loss, Brier e calibração contra o mercado; ROI com IC; CLV por referência; PSR e DSR |
| Pré-registro e N | `evaluation/config.py`, `trials.py` | Configuração congelada com hash; critérios só podem apertar; N conta todo teste que não é controle |

### Decisões e o porquê

1. **Momento da decisão = coleta da odd de pré-fechamento** (sexta 12:00 UTC para jogos de sábado a segunda; terça
   para os de terça a quinta). Saber o resultado de sábado para "apostar" no domingo com a odd de sexta seria usar o
   futuro em relação ao preço. Teste: `test_engine_never_reveals_a_result_before_the_decision`.
2. **Preço da aposta = média do mercado no pré-fechamento** (uma casa típica). Pinnacle e Bet365 também são aceitas.
   A **máxima do mercado foi descartada**: ela soma menos de 100% em 45% dos jogos (preços velhos e casas obscuras) e
   faria qualquer backtest parecer lucrativo.
3. **CLV contra três referências de fechamento, sempre separadas:** Pinnacle, Betfair Exchange e média. No handicap,
   se a linha mudou entre a aposta e o fechamento, o CLV daquela aposta fica "não comparável" em vez de inventado.
4. **Baseline = o próprio mercado.** As probabilidades do modelo são comparadas jogo a jogo com as do mercado sem margem
   no momento da decisão e no fechamento da Pinnacle (diferença de log loss com intervalo de 95%).
5. **Tetos de risco por aposta já no backtest:** 1% da banca, 1/4 de Kelly, odds de 1,40 a 5,00, uma aposta por
   mercado por jogo. Não se aposta dinheiro já preso em apostas abertas, e a banca **quebra** quando não cobre mais
   uma aposta mínima: a partir daí, nenhuma aposta nova. As pausas por perda diária (3%) e por queda (15%) chegam com
   o Agente de Risco na Fase 5, no mesmo motor.
6. **Critérios de aprovação (mínimos, só podem apertar):** pelo menos 300 apostas; CLV médio positivo contra a
   referência escolhida com p < 0,05; Sharpe deflacionado ≥ 0,95; ROI positivo em pelo menos 60% das temporadas
   (com 20+ apostas cada). Controles nunca são aprovados.
7. **N de tentativas:** conta todo teste registrado que não é controle, inclusive os que nunca rodaram (registrar já é
   tentar). O Sharpe deflacionado usa esse N e, com 5 ou mais tentativas com resultado, a variância real dos Sharpes
   delas; antes disso, a variância de amostragem sem vantagem (1/T).
8. **Resultado oficial = a primeira execução concluída.** Rodar de novo não troca o resultado (impede escolher a
   execução mais bonita). Uma execução com defeito descoberto depois fica no histórico como **invalidada**, com o motivo.
9. **Brasileirão:** não tem odd de pré-fechamento no football-data.co.uk. Entra na avaliação das probabilidades
   (contra o fechamento), mas não no backtest de apostas, a não ser 2026 (série da OddsPapi, a derivar).

## 2. Os controles (pré-registrados com o resultado esperado)

4 ligas europeias, temporadas 2016/17 a 2025/26, aposta fixa de 1% da banca inicial (10 de 1.000), preço da média
do mercado no pré-fechamento. Controles não contam no N.

| Controle | Esperado (antes de rodar) | Resultado oficial |
|---|---|---|
| 1. O próprio mercado | Zero apostas; pré-fechamento pior que o fechamento | **0 apostas.** Log loss 1X2: 0,9606 (sexta) contra 0,9578 (fechamento da Pinnacle), diferença +0,0028 (IC +0,0016 a +0,0040) |
| 2. Sempre no favorito | ROI de −3% a −5%, CLV levemente negativo | **ROI −2,2%** (IC −5,3% a +0,8%), CLV −3,8% (Pinnacle); a banca quebrou em set/2020, depois de 4.509 apostas |
| 3. Sempre na zebra (até 5,00) | Pior que o favorito | **ROI −11,5%** (IC −21,8% a −0,9%), CLV −6,1%; quebrou em abr/2017, depois de 862 apostas |
| 4. Mercado com ruído | Perde a margem, CLV negativo | **ROI −2,9%**, CLV −5,4%; probabilidades piores que as do mercado; quebrou em ago/2018 |

O que eles provam:

- **O motor não inventa lucro:** nenhuma regra sem vantagem deu CLV positivo, e todas quebraram a banca.
- **O CLV aponta antes do ROI:** o ROI do favorito tem intervalo que ainda toca o zero, mas o CLV de −3,8% em milhares
  de apostas não deixa dúvida (t ≈ −69).
- **Viés favorito-zebra:** a zebra perde muito mais que o favorito, como na literatura.
- **Chega informação entre sexta e o apito:** o fechamento da Pinnacle erra menos que a média de sexta. É a régua mais
  difícil de vencer.

## 3. Problemas que os controles encontraram (e que um modelo real teria escondido)

1. **Dado corrompido na fonte.** O controle 1 deveria ter zero apostas e fez 38, com CLV médio de +29%. Causa: a
   média do mercado no handicap asiático de 2025/26 tem odds impossíveis (ex.: Brentford × Burnley, mandante 1,97 e
   visitante 4,32, soma 74%). Um modelo de verdade teria "lucrado" em cima desses erros. Correção: regra de
   plausibilidade na importação, na leitura do Avaliador e na tabela de margens. São 70 mercados em ~600 mil
   (0,01%). **Não foram apagados do banco** (a regra do projeto pede confirmação); o script
   `scripts/clean_implausible_odds.py` lista e, com `--apply`, apaga. A execução afetada ficou como invalidada.
2. **"Máxima do mercado" irreal:** descartada como preço de aposta (seção 1).
3. **Memória:** a primeira leitura das odds derrubou o Postgres (limite de 1 GB) ao pedir 5.000 jogos de uma vez a
   uma tabela comprimida; agora a leitura é por liga e temporada, pelo intervalo de datas (~50 ms cada). O bootstrap
   do intervalo do ROI com 14 mil apostas derrubou o container da API; agora é feito em lotes.
4. **Banca negativa:** sem a regra de quebra, a queda máxima passava de 100%. Agora a banca quebra como na vida real.

## 4. Tela Avaliação

- **N de tentativas** em destaque e "Como o Avaliador funciona".
- **Testes registrados:** ROI, CLV contra a Pinnacle e veredito; controles marcados "fora do N".
- **Registrar um controle:** registra e roda (estratégias e modelos chegam na Fase 4).
- **Detalhe do teste** (`/avaliacao/teste?id=...`): pré-registro (data, hash), veredito item a item, métricas, CLV por
  referência, banca ao longo do tempo (ECharts), recortes por temporada, liga, mercado, faixa de odds e reta final
  contra o resto, qualidade das probabilidades com curva de calibração, histórico de execuções (inclusive as
  invalidadas e o motivo). Todo gráfico com "Como ler este gráfico".
- Onboarding: o **passo 7 (primeiro backtest guiado)** ficou disponível, com leitura de um controle e quiz.

## 5. Testes

Testes novos: remoção da margem (as propriedades de cada método), plausibilidade, liquidação (32 casos, inclusive
meio ganho e meia perda conferidos à mão), momento da decisão, **ausência de vazamento** (modelo espião), aquecimento
sem métricas, regras de aposta e tetos, quebra da banca, dinheiro preso em apostas abertas, CLV por referência e linha
que mudou, estatística (DSR cai com o N, teste t, bootstrap), pré-registro (hash, critérios só apertam), N, execução de
ponta a ponta num banco de teste e a API.

## 6. Pendências e próximos passos

- Fase 4: Elo e Poisson/Dixon-Coles registrados como modelos (contam no N), medidos contra o mercado por esta régua.
- Odd de pré-fechamento do Brasileirão 2026 a partir da série da OddsPapi (permite o backtest de apostas no Brasil).
- Pausas por perda diária e por queda: Fase 5, com o Agente de Risco.
