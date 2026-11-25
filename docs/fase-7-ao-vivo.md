# Fase 7: ao vivo, modelo ao vivo, gráfico de pressão e alertas

Concluída em 24/11/2026, **no plano grátis da API-Football**, por decisão do usuário. Custo mensal: R$ 0.

## 1. Fonte: API-Football no plano grátis (testada em 23 e 24/11/2026)

- **Temporada atual:** consultas por liga e temporada são recusadas ("try from 2022 to 2024"). A lista ao vivo
  (`/fixtures?live=all`) e um jogo pelo id (`/fixtures?id=`) funcionam.
- **Uma requisição por foto:** um jogo pelo id traz tudo junto: minuto, placar, eventos (com jogador e assistência),
  16 tipos de estatística e as escalações. Entre as estatísticas estão finalizações (total, no gol, dentro e fora da
  área), escanteios, posse, cartões, defesas e xG.
- **Atraso de 3 a 7 minutos**, com o minuto andando mais devagar que o relógio.
- **Cota de 100 requisições por dia**, zerada às 00:00 UTC (21:00 em Brasília).
- **Cobertura declarada** (Brasileirão e Premier League, temporada 2024): eventos, escalações, estatísticas por jogo,
  jogadores, lesões e previsões. O Brasileirão passa a ter escanteios e cartões a partir dos jogos acompanhados.
- **Pro:** US$ 16/mês, 7.500 requisições/dia, sem renovação automática. Fica para quando forem necessários vários jogos
  ao mesmo tempo ou menos atraso. Falta confirmar se o Pro atualiza mais rápido.

## 2. Coletor (`workers/live.py`, serviço `worker-dev`)

- **Separado da API:** uma falha da fonte não trava o painel.
- **Frequência:** a cada 15 s verifica os jogos acompanhados e tira as fotos vencidas, uma a cada 2 minutos.
- **Limites:**
  - um jogo por vez (`MAX_ACTIVE_TRACKS = 1`);
  - acompanhar só a partir de 15 minutos antes do apito;
  - desiste se o jogo não aparecer na lista ao vivo em 3 horas.
- **Primeira coleta:** acha o jogo na lista ao vivo (pareamento por liga, horário e nomes) e grava o id e os apelidos
  dos times.
- **Cota:** o saldo de cada resposta fica em `source_quotas`. O coletor para numa reserva de 10 requisições. Um jogo
  inteiro gasta ~60.
- **Cada foto atualiza** o placar e o status do jogo no calendário e avalia as regras de alerta. No apito final, o
  acompanhamento termina sozinho.

## 3. Índice de pressão (`services/pressure.py`), uma hipótese

- **Pesos declarados antes de qualquer teste:**
  - finalização no gol: 1,0;
  - dentro da área: 0,6;
  - fora da área: 0,25;
  - escanteio: 0,35;
  - xG: 3,0.
- **Cálculo:** a diferença entre fotos é distribuída pelos minutos. Janela de 10 minutos, decaimento exponencial
  (meia-vida de 5 minutos) e escala de 0 a 100.
- **Ideias dos artigos do CornerPro, indicados pelo usuário** (sem fórmula publicada; nada copiado):
  - olhar os últimos 10 minutos, não o total;
  - exigir sinais juntos.
- **"Ataques perigosos" não entram:** a API-Football não os fornece.
- **Acompanhamento iniciado no meio do jogo:** a primeira foto vira a linha de base. Um defeito encontrado no teste
  real espalhava 55 minutos de estatísticas pelos minutos anteriores; foi corrigido.
- **Validação pendente:** "a pressão prevê o próximo gol?" depende de jogos acompanhados suficientes. Até lá, a
  pressão não entra no modelo nem em sinais.

## 4. Modelo ao vivo (`services/live_model.py`)

- **Antes do jogo:** as médias de gols λ vêm das odds pré-jogo sem margem (1X2 e, se houver, mais/menos 2,5), por
  mínimos quadrados num Poisson independente. Sem odds, usa a média padrão.
- **Durante o jogo:** os gols restantes seguem λ × (tempo restante / 94). Cada expulsão faz ×0,70 no time e ×1,20 no
  adversário (hipótese).
- **Saídas:** 1X2, mais de 2,5, próximo gol e nenhum gol, a cada foto.
- **Sem vazamento:** cada ponto só usa o placar, o minuto e os cartões até aquele minuto.
- **Sem apostas:** o modelo não gera apostas ao vivo nesta fase.
- **Teste real** (Santos × Grêmio, 24/11): λ 2,01 × 1,12 pelas odds. Aos 67', com 0 × 1, Grêmio 65%, empate 26% e
  Santos 9%.

## 5. Alertas (`services/alerts.py`)

- **Condições da regra:**
  - faixa de minutos;
  - placar (qualquer, empate, mandante ou visitante vencendo, alguém vencendo) e máximo de gols;
  - pressão de mandante, visitante, qualquer um ou de quem está perdendo, acima de X por Y minutos seguidos;
  - mínimo de finalizações no gol e de escanteios do time nos últimos 10 minutos;
  - silêncio entre avisos.
- **Pré-registro:** a regra tem nome e hipótese, não pode ser editada (só desligada) e **soma no N**. A função
  `trial_count` agora conta testes mais regras (regra 7).
- **Taxa de acerto:** gol nos 15 minutos seguintes ao alerta, só em jogos acompanhados e encerrados, sempre com o
  tamanho da amostra.

## 6. Tela Ao vivo (`/ao-vivo`)

- **Acompanhar:** lista de jogos em andamento ou começando, com o botão e o saldo da cota.
- **Placar e resumo:** placar, minuto, aviso de atraso, pressão agora, xG e xG dos últimos 10 minutos.
- **Gráficos** (cada um com "Como ler este gráfico"):
  - pressão em barras divergentes (mandante para cima, visitante para baixo), com gols e cartões e linha do intervalo;
  - probabilidades ao vivo.
- **Estatísticas:** barras comparativas com total e os últimos 10 minutos.
- **Eventos:** com filtros.
- **Regras de alerta:** cadastro e taxa de acerto.
- **Referência visual do usuário: CornerPro.** O que eles têm e nós não, por falta de dado: ataques perigosos, mapa de
  calor e rastreamento da bola.
- **Onboarding:** passo 9 (ler a pressão e criar a primeira regra), com quiz. Todos os 9 passos estão liberados.

## 7. Tabelas e testes

- **Migração 0009:**
  - `matches.api_football_id`;
  - `live_tracks`, `live_snapshots`, `live_events`;
  - `source_quotas`;
  - `alert_rules`, `alert_events`.
- **Testes (`test_live.py`):**
  - pressão com distribuição e decaimento;
  - nada de fotos futuras;
  - acompanhamento no meio do jogo;
  - λ que reproduzem o mercado;
  - placar, relógio e expulsões;
  - alertas combinados;
  - coletor com pareamento, coleta, fim e reserva de cota;
  - um jogo por vez;
  - N com regras;
  - rotas.
- **Total:** 395 testes no backend; build, lint e tipos do frontend passando.

## 8. Ideias anotadas para depois

- **Tabela "Jogos · Gols":** a porcentagem dos últimos 20 jogos de cada mercado, ao estilo das telas do CornerPro,
  **comparada com a odd do mercado sem margem**, mostrando o acerto necessário para empatar. "Acerto de 70%" a odd
  1,25 perde dinheiro.
- Classificação antes do jogo e ao vivo.
- Escalação desenhada no campo (a API manda as escalações).
- Página do jogador.
- Decidir o Pro, ou outra fonte melhor, depois de usar o grátis.

## 9. Depois da fase (24/11/2026)

### Tabela de frequências por mercado (`/frequencias`, `services/frequencies.py`)

- **Amostra:** para cada jogo do dia, os últimos 10 jogos em casa do mandante e os últimos 10 fora do visitante, só
  antes do apito. São 20 jogos, separados por mando.
- **Mercados:** mais de 0,5 no 1º tempo, mais de 1,5, mais de 2,5, ambos marcam, vitória do mandante, empate e
  vitória do visitante.
- **Em cada célula:**
  - a frequência;
  - a odd "justa" (1 ÷ frequência);
  - a margem de erro (~±20 pontos com 20 jogos);
  - quando há foto de odds, o mercado sem margem e a diferença.

  A diferença só ganha cor quando passa da margem de erro. Com menos de 8 jogos com o dado, a célula mostra "–" (caso
  do placar do 1º tempo no Brasileirão).
- **Média da liga** na temporada.
- **"Como ler":** frequência não é probabilidade, e "acertar muito" não é lucro (75% a odd 1,25 perde dinheiro).
  Apostar onde a frequência fica acima do mercado é uma estratégia nova, que precisa de pré-registro e do Avaliador.
- **Exemplo real:** Botafogo × São Paulo (23/11) teve frequência de vitória do mandante de 60% contra 41% do mercado,
  dentro da margem de ±21 pontos. O jogo terminou 0 × 1.

### Lição de Santos × Grêmio (24/11) para validar a pressão

O coletor gravou o jogo do 55' ao fim.
- **55'–75':** o Santos pressionou (finalizações de 11 para 16, escanteios de 6 para 8).
- **75' a 77':** pênalti confirmado pelo VAR aos 75' e gol do Grêmio aos 77'.
- **Depois do gol:** a pressão do Grêmio subiu de 20 para 100, entre 78' e 87'. O próprio lance do gol (a
  finalização e ~0,8 de xG) entra no índice, e a fonte só atualizou esse xG seis minutos depois.

**Regra para o teste de validação** (pré-registro quando houver jogos suficientes):
- a pressão usada para "prever" um gol é a de **antes** do lance;
- excluir a foto que já contém a finalização do gol;
- avaliar em muitos jogos, contra a taxa-base de gols por minuto.

Sem isso, o teste acerta por construção.
