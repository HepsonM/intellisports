# Fase 5: Agente de Risco da banca, apostas no papel e Modo Aprovação

Concluída em 23/11/2026. Custo mensal: **R$ 0** (The Odds API no plano grátis).

## 1. O que foi construído

| Peça | Onde | Para quê |
|---|---|---|
| Agente de Risco | `backend/intellisports/services/risk.py` | Função pura: recebe a proposta e o estado da banca, devolve o veredito com cada verificação explicada em português |
| Tetos novos | `backend/intellisports/risk_limits.py` | Idade máxima da odd (30 min), cabeça fria da queda (7 dias), aposta mínima (R$ 1), faixa da banca inicial |
| Fotos de odds | `services/the_odds_api.py` | Coleta por liga (3 créditos), resumo em Pinnacle, Betfair Exchange e média das casas, pareamento com o calendário |
| Banca e apostas no papel | `services/paper_betting.py` | Estado da banca, registro, liquidação pelo placar, pausa por queda, revisão, limites e CLV |
| Sinais (Modo Aprovação) | `services/signals.py` | Só componentes aprovados no Avaliador geram sinais; aprovar re-precifica e passa pelo Agente de Risco |
| Rotas | `api/betting.py`, `api/odds.py` | Banca, limites, kill switch, revisão, apostas, prévia, sinais, odds |
| Tabelas | migração `0006` | `bankrolls`, `paper_bets`, `signals`, `odds_snapshots`, `odds_snapshot_runs`, `risk_events` |
| Telas | `/banca`, `/apostas`, "Parar tudo" no topo, cartão no Painel, passo 8 do onboarding | |

## 2. O Agente de Risco

A ordem das verificações é fixa. A primeira que falha veta a aposta e encerra a avaliação.

1. **"Parar tudo" (kill switch).** Parar é um clique, sempre visível no topo de todas as telas. Retomar pede
   confirmação, porque parar deve ser fácil e voltar deve ser deliberado.
2. **Pausa voluntária** (Fase 1). Também trava as apostas no papel.
3. **Pausa por queda (drawdown).** Quando a queda desde o pico atinge o limite (15% no máximo), a pausa fica gravada.
   - Ela não sai sozinha, nem se o saldo se recuperar com apostas que já estavam abertas.
   - A revisão só fica disponível 7 dias depois. Ao revisar, a medição da queda recomeça a partir do saldo atual.
   - Os 7 dias seguem o princípio da pausa voluntária: proteger a decisão tomada com a cabeça fria.
4. **Stop diário.** Quando a perda do dia (horário de Brasília) chega ao limite (3% no máximo), as apostas novas param
   até a meia-noite. O limite é calculado na hora, sobre as apostas liquidadas no dia, então não há estado para
   "esquecer".
5. **Jogo ainda não começou.** Nesta fase, só apostas pré-jogo.
6. **Odd do momento.** A foto de odds precisa ter no máximo 30 minutos. A odd vem sempre da foto e nunca é digitada.
7. **Faixa de odds:** de 1,40 a 5,00.
8. **Uma aposta por mercado por jogo.** A regra também é garantida por uma restrição única no banco.
9. **Tamanho da aposta:**
   - com probabilidade de modelo: 1/4 de Kelly, com teto de 1% da banca;
   - palpite manual: aposta fixa de 1%;
   - nos dois casos, a aposta é reduzida para caber na exposição total (5%) e vetada se ficar abaixo de R$ 1.

**Exposição.** A regra do CLAUDE.md fala em "exposição por rodada". A implementação limita a soma de **todas** as
apostas abertas a 5% da banca. É mais restritiva, porque as apostas abertas de uma semana já cobrem a rodada, e é mais
simples de auditar.

**Jogo responsável no código:**
- **O usuário nunca escolhe o valor.** O tamanho é calculado sobre o saldo atual. Depois de perder, 1% de uma banca
  menor é uma aposta menor: não existe caminho para "recuperar perdas".
- **Limites só apertam.** O usuário pode apertar os próprios limites, nunca passar dos tetos do código.
- **Afrouxar é bloqueado durante qualquer pausa** ou limite atingido, porque seria contornar a pausa.
- **A banca inicial só muda antes da primeira aposta.** Depois disso, mudá-la reescreveria o histórico.

**Modo papel.** `paper_betting.place` chama `assert_paper_mode` de novo antes de gravar, como defesa em profundidade.
A configuração já recusa qualquer outro modo ao subir.

Todo veto, pausa, revisão, mudança de limite e acionamento do kill switch vai para `risk_events`. A tela Banca mostra
esse histórico.

## 3. Odds do momento: The Odds API

- **Custo da coleta:** uma liga na região `eu`, com os mercados 1X2, mais/menos e handicap, custa **3 créditos**.
  Uma liga sem jogos abertos não custa nada.
- **Reserva de 50 créditos**, que o sistema nunca gasta. O saldo é lido do cabeçalho de cada resposta.
- **Intervalo mínimo de 10 minutos** por liga entre coletas.
- **Casas resumidas:**
  - `pinnacle`;
  - `betfair_exchange` (só 1X2);
  - `market_avg`: média das casas comuns, sem as bolsas, com pelo menos 3 casas **na mesma linha**. Mercado com soma
    impossível fica de fora (`plausible_market`).
- **Preço de registro:** a média das casas, o mesmo preço do Avaliador. É um preço que qualquer apostador
  conseguiria.
- **Pareamento com o calendário:** feito por horário (±3 h) e semelhança de nomes, comparando o nome canônico com os
  apelidos das outras fontes, com folga mínima sobre o segundo candidato. Os pares aceitos viram apelidos.

**Teste real (23/11/2026):** 20 de 20 jogos da Premier League pareados certos, inclusive os promovidos Coventry, Hull
e Ipswich. Gasto: 3 créditos (restam 494). Cobertura da foto:

| Mercado | Média das casas | Pinnacle |
|---|---|---|
| 1X2 | 20 de 20 jogos (~20 casas) | 20 de 20 |
| Mais/menos 2,5 | 20 de 20 (~10 casas) | 2 de 20 (a linha principal dela costuma ser 2,75) |
| Handicap asiático | poucos jogos (3 a 5 casas por linha) | só a linha principal |

**Consequência:** o handicap asiático pela média das casas é raro no plano grátis. Na prática, as apostas no papel
ficam em 1X2 e mais/menos 2,5.

## 4. Liquidação e CLV

- **Liquidação:** pelo placar do calendário (football-data.org), com a mesma conta do Avaliador. Cobre linhas de
  quarto, devolução e "meio ganho". Jogo cancelado devolve a aposta; jogo adiado continua aberto.
- **CLV:** calculado na consulta, contra o fechamento sem margem de cada referência, sempre separadas. Fica vazio até o
  fechamento chegar ao histórico. Fontes do fechamento:
  - **Pinnacle:** OddsPapi, com `scripts/import_oddspapi_history.py` depois da rodada;
  - **Betfair e média das casas:** football-data.co.uk, na atualização semanal dos CSVs.
- **Fechamento gravado pelo próprio sistema:** fica para a Fase 7, quando houver plano pago e coleta automática. No
  plano grátis, coletar no apito de cada jogo gastaria a cota em poucos dias.

## 5. Modo Aprovação e sinais

- **Componente:** um teste pré-registrado (estratégia ou modelo) cujo **resultado oficial** foi "aprovado". Controles
  nunca são componentes.
- **Geração:**
  - o modelo aprende com todos os jogos já disputados das ligas dele, em ordem de horário (só `update`);
  - em seguida, prevê os jogos dos próximos 7 dias que têm foto recente, usando a mesma regra de apostas do
    pré-registro;
  - cada sinal traz "Por que este sinal chegou até você": a probabilidade do modelo, a do mercado sem margem e o lucro
    esperado.
- **Aprovação:**
  - re-precifica pela foto atual;
  - se a odd caiu, o sinal é vetado, porque o valor calculado não vale mais;
  - se a odd subiu ou ficou igual, a aposta passa pelo Agente de Risco com o lucro esperado do sinal (um piso
    conservador).
- **Expiração:** sinais pendentes expiram quando o jogo começa.

**Hoje não há sinais:** nenhum dos 5 testes registrados foi aprovado (Fase 4), e a tela explica isso. É a regra 6
funcionando.

**Palpite manual.** Decisão desta fase, para o sistema ser usável e o passo 8 do onboarding fazer sentido sem nenhum
componente aprovado.
- É uma aposta no papel escolhida pelo usuário, com as mesmas regras do Agente de Risco e aposta fixa de 1%.
- Fica marcada como "palpite manual", separada dos sinais.
- Serve para medir, com o mesmo rigor, se os palpites do usuário batem o fechamento.
- Não soma no N, porque não é estratégia pré-registrada.

## 6. Testes

| Arquivo | O que cobre |
|---|---|
| `test_risk.py` | Os vetos em ordem, o stop diário até a meia-noite de Brasília, a pausa por queda gravada, Kelly 1/4 com teto de 1%, valor ≤ 0 sem aposta, a aposta que encolhe depois de perder, os limites do usuário só mais apertados, a odd velha, a faixa de odds, uma aposta por mercado e a exposição que reduz e depois veta |
| `test_the_odds_api.py` | A conversão dos mercados (o handicap na linha do mandante), a média com 3+ casas sem bolsas nem erros, o pareamento com apelidos, a gravação da foto com créditos, a reserva, o intervalo e os erros da fonte |
| `test_paper_betting.py` | Odd da foto, modo real recusado, veto registrado sem gravar aposta, foto velha, liquidação (ganhou, perdeu, cancelado), stop diário, pausa por queda, revisão só depois de 7 dias, afrouxar bloqueado na pausa, banca inicial, kill switch, pausa voluntária e CLV por referência |
| `test_signals.py` | Sem componente aprovado não há sinal; com componente, sinal explicado sem dado futuro; aprovar com Kelly e teto; odd que caiu é vetada; veto do Agente de Risco; rejeitar; expirar; controles nunca geram sinal |
| `test_betting_api.py` | As rotas, os códigos de erro em português e o kill switch de ida e volta |

**Totais:** 356 testes no backend. Build, lint, tipos e Prettier do frontend passando.

Dois testes antigos foram ajustados:
- **2FA:** o teste ficava instável quando a janela de 30 s do TOTP virava no meio dele. Agora ele usa o contador
  gravado.
- **Onboarding:** o passo 8 ficou disponível nesta fase.

## 7. O que fica para depois

- **Fechamento gravado pelo próprio sistema** e **Modo Automático** (sempre no papel): Fases 7 e 8.
- **The Odds API 20K (~R$ 177/mês, a confirmar).** Previsto na Fase 0 para a Fase 5. **Não foi assinado:** sem
  componente aprovado, não há sinais a acompanhar, e o plano grátis basta para os palpites manuais. Volta à mesa
  quando algum componente for aprovado ou na Fase 7, sempre com aprovação do usuário.
