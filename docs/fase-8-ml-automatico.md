# Fase 8: ML, painel completo, notificações e Modo Automático (no papel)

Concluída em 24/11/2026. Custo mensal: R$ 0. **N de tentativas: 6.**

## 1. Meta-modelo "mercado + modelos" (`forecasting/meta.py`): reprovado

**Ideia.** Em vez de competir com o mercado, partir dele. A regressão logística (L2, C = 1,0) recebe:
- a probabilidade sem margem da média do mercado de sexta ou terça;
- as discordâncias do Elo e do Dixon-Coles em relação a ela.

Ela é multinomial no 1X2 e binária no mais/menos 2,5. O treino é walk-forward, só com jogos já revelados: começa com
1.500 jogos e é refeito a cada 200. Se as discordâncias não ajudam, os pesos delas vão a zero e o modelo vira o
mercado. Os testes sintéticos confirmam: sem vantagem nos dados, ele reproduz o mercado e não prevê nada antes de ter
treino suficiente.

**Pré-registro.** `backend/trials/modelo_3_meta_logit.json`, com as mesmas ligas, temporadas (aquecimento 2016/17 e
2017/18, avaliação 2018/19 a 2025/26) e régua dos Modelos 1 e 2, e folga de 3%. Palpite registrado antes: "muito
perto do mercado; CLV perto de zero ou negativo; reprovação".

**Resultado:**

| | Log loss 1X2 | Contra a sexta (0,9675) | Contra o fechamento da Pinnacle (0,9644) |
|---|---|---|---|
| Elo | 0,9873 | pior | pior |
| Dixon-Coles | 0,9846 | pior | pior |
| **Meta-modelo** | **0,9672** | empate técnico (0,0003 melhor) | pior |

No mais/menos, o meta-modelo teve 0,6708 contra 0,6707 do mercado de sexta e 0,6680 do fechamento.

- **Pesos aprendidos.** O modelo confia quase só no mercado: 0,76 no 1X2 e 1,10 no mais/menos. O Elo ficou com peso
  pequeno e o Dixon-Coles, com praticamente zero. Os pesos aparecem na página do teste ("O que o modelo aprendeu").
- **Apostas:** 1.891 (quase todas no 1X2).
  - **CLV de −3,9% contra a Pinnacle** (−3,2% Betfair, −3,8% média), p = 1,0;
  - ROI de +0,7%, com IC de −6,1% a +7,3%;
  - Sharpe deflacionado de 0,02;
  - lucro em 3 de 8 temporadas.
- **Veredito: reprovado.** Mesmo empatando com o mercado no log loss, onde ele viu mais de 3% de valor, o mercado
  estava certo (seleção adversa, como nos Modelos 1 e 2).

**Sobre o resto da lista de ML do plano:**
- **SHAP:** não foi necessário. Numa regressão logística, a explicação são os próprios pesos.
- **Gradient boosting (LightGBM):** não foi tentado. Cada modelo novo soma no N. Com as mesmas entradas, que nada
  acrescentam ao mercado, um modelo mais flexível só teria mais chance de achar ruído.
- **Para valer uma tentativa nova**, precisa de **informação nova** que o mercado de sexta ainda não tenha. Exemplos:
  escalação confirmada perto do apito, ou dados ao vivo com a pressão validada.

## 2. Monitor dos componentes em operação (drift, `services/automation.py`)

- **Um componente aprovado só continua ligado enquanto mantiver valor.** Uma vez por dia, o coletor olha o CLV
  (contra a Pinnacle; sem ela, contra a média) das últimas 100 apostas no papel do componente que já têm fechamento.
- **Desligamento:** com 30 ou mais, CLV médio negativo em duas verificações seguidas desliga o componente. Ele para de
  gerar sinais, uma notificação avisa e ele só volta com "Religar".
- **Hoje** não há componente aprovado, então o monitor não tem o que verificar.

## 3. Modo Automático (no papel)

- **Liga e desliga** em Sinais e apostas, com confirmação para ligar. A mudança fica no histórico do Agente de Risco e
  vira notificação.
- **O que faz:** o coletor aprova sozinho os sinais pendentes. Cada um passa pelo Agente de Risco (tamanho, vetos,
  "Parar tudo") e pelo `assert_paper_mode`.
- **O que não faz:** não coleta odds nem gera sinais (isso gasta créditos e continua no clique).
- **Hoje não tem efeito:** sem componente aprovado, não há sinais para aprovar.

## 4. Notificações

- **Onde aparecem:**
  - linhas em `notifications`;
  - o sininho no cabeçalho, com contador e "marcar como lidas";
  - aviso do navegador opcional, com a aba aberta.
- **Tipos:**
  - alertas ao vivo;
  - sinais;
  - apostas (registrada pelo automático e liquidada);
  - risco (vetos, pausas, "Parar tudo", Modo Automático);
  - modelos (componente desligado);
  - ao vivo (acompanhamento encerrado ou parado por cota ou erro).
- **Ajustes** em Configurações > Notificações: escolher o que avisar e o aviso do navegador.
- **Regra 5:** nenhuma notificação avisa de "oportunidade", só do que já aconteceu.
- **Falhas:** uma falha ao notificar nunca derruba a operação.

## 5. Painel completo

- **Faixa de status no Painel**, cada item com link para a sua tela:
  - Agente de Risco e Modo Automático;
  - sinais pendentes;
  - jogo ao vivo e cota;
  - N de tentativas;
  - custo do Claude no mês;
  - notificações novas.
- **Cartão "Modelo × mercado"** atualizado com o resultado do meta-modelo.

## 6. Técnico

- **Dependência nova:** scikit-learn 1.9.1, com versão fixa no `uv.lock`. Imagens `api-dev` e `worker-dev` refeitas.
- **Migração 0010:**
  - `bankrolls.auto_mode`;
  - `notifications`, `notification_settings`;
  - `component_status`.
- **Relatório do Avaliador:** guarda a explicação do modelo (`report.model`) quando ele a tem.
- **Testes:**
  - `test_meta.py`: o meta-modelo reproduz o mercado sem vantagem, não treina com jogos não revelados e está
    registrado no Avaliador;
  - `test_automation.py`: Modo Automático pelo Agente de Risco, "Parar tudo", notificações e silenciamento, drift que
    desliga e religa, rotas.
- **Total:** 407 testes no backend; build, lint e tipos do frontend passando.
