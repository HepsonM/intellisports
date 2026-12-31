# IntelliSports.AI — Laboratório de agentes de IA e modelos estatísticos para o mercado de futebol (DEMO)

## Visão geral

Sistema de **estudo** do mercado de apostas esportivas em futebol, com agentes especialistas, modelos estatísticos e
machine learning. Objetivo: aprender e testar, com rigor estatístico, se existe vantagem real (valor) em algum mercado,
usando **banca fictícia** (apostas no papel, registradas com a odd do momento). Nunca dinheiro real nesta fase.

Ligas iniciais: **Premier League (Inglaterra), Serie A (Itália), La Liga (Espanha), Bundesliga (Alemanha) e
Brasileirão Série A**. O Brasileirão entra como dado histórico e de teste; a temporada 2026 está nas 3 últimas rodadas
(novembro de 2026), então a observação ao vivo dele começa de verdade em 2027.

Como conduzir o trabalho aqui:

- Construir em fases, **uma de cada vez**, explicando o porquê de cada decisão, rodando e testando o que for construído.
- **Esperar o ok do usuário antes de iniciar a próxima fase.**
- O usuário é desenvolvedor, conhece modelagem de probabilidade e já construiu o IntelliQuant (cripto) com esta mesma
  filosofia: usar analogias com odds, calibração e modelos estatísticos.
- Idioma: conversa, documentação e textos do sistema em português; código (identificadores) em inglês.
- Atualizar a seção "Status" deste arquivo ao final de cada fase.

## Projeto irmão (referência de arquitetura)

O IntelliQuant (`C:\Agencia IntelliSocialMidia\IntelliQuant`) é um laboratório de trading de cripto com a mesma
filosofia. Use-o como **referência de padrões** (estrutura de pastas, autenticação com 2FA, cofre de credenciais,
Docker Compose, painel, glossário, Professor, notificações, Avaliador com walk-forward e contagem de tentativas).

- **Somente leitura.** Nunca alterar, importar, rodar migrações ou parar serviços do IntelliQuant: ele está em
  observação congelada até 11/02/2027. Copiar padrões para este repositório, adaptando.
- Portas diferentes para os dois rodarem juntos: o IntelliQuant usa API 18000, painel 3000, Postgres e Redis do Compose
  dele. Aqui: **API 18100, painel 3100**, Postgres e Redis com portas e nome de projeto Compose próprios
  (`name: intellisports`). As portas 8000 e 8010 estão ocupadas e a faixa 55355–55854 é reservada pelo Windows.

## Regras inegociáveis

1. **Somente banca fictícia, por enquanto.** Toda aposta é registrada no papel, com a odd disponível no momento do
   sinal. O modo real existe apenas como flag (`BETTING_MODE=paper`); qualquer outro valor falha com erro explícito.
   O objetivo de longo prazo do usuário é operar com dinheiro real **no mesmo esquema do IntelliQuant**: só depois da
   observação (Fase 9) mostrar valor consistente, com relatório honesto, decisão explícita do usuário, operador
   autorizado no Brasil e sob os mesmos limites de risco. Até lá, nenhuma integração de envio de apostas.
   **Atenção (21/11/2026):** a MP 1.394/2026 proibiu as apostas de quota fixa no Brasil e extinguiu as autorizações
   (ver `docs/fase-0-fundamentos.md`). Hoje não existe operador autorizado; o modo real fica sem caminho legal até a MP
   caducar, ser rejeitada ou alterada (prazo de vigência: 04/03/2027). Reverificar antes de qualquer conversa sobre isso.
2. **Chaves só no `.env` ou criptografadas no banco** (cadastro pela interface, chave mestra só no `.env`). Nunca no
   código, no Git, em logs ou em respostas da API (sempre mascaradas, ex.: `****a1b2`).
3. **O LLM não decide** probabilidade, valor da aposta, mercado ou momento. Probabilidades vêm de modelos
   quantitativos testáveis; o LLM lê notícias e escalações, contextualiza e explica.
4. **Toda aposta passa pelo Agente de Risco da banca**, com regras fixas no código e poder de veto:
   - máximo de **1% da banca por aposta** (Kelly fracionado, no máximo 1/4 de Kelly, e nunca acima do teto);
   - limite de **perda diária de 3%** e de **queda total (drawdown) de 15%**, que pausam o sistema;
   - no máximo 1 aposta por mercado por jogo e um limite de exposição por rodada;
   - faixa de odds permitida (ex.: 1,40 a 5,00), para evitar o viés das zebras e das odds baixas demais;
   - kill switch manual sempre visível.
   Os tetos são constantes no código (`risk_limits.py`); o usuário só pode **apertá-los**.
5. **Jogo responsável faz parte do produto.** Proibido martingale, "recuperar perdas", aumentar a aposta depois de
   perder ou qualquer recurso que incentive apostar mais. Pausa obrigatória depois de um stop diário. Exibir sempre
   que a maioria dos apostadores perde dinheiro por causa da margem das casas.
6. **Provar valor fora da amostra e depois da margem.** O baseline é o **próprio mercado**: a probabilidade implícita na
   odd de fechamento, sem a margem. Métricas obrigatórias: **CLV** (odd apostada contra a de fechamento), ROI,
   calibração (Brier, log loss, curva de calibração) e significância. Componente que não prova fica desligado.
7. **Pré-registro e contagem de tentativas.** Toda estratégia, regra de alerta ou modelo testado é registrado antes
   (hipótese, mercados, período, critério de aprovação) e soma no **N de tentativas**, que é descontado (Deflated
   Sharpe, teste de White ou equivalente). Regras de alerta inventadas olhando o histórico também contam.
8. **Honestidade:** se algo não tem expectativa positiva depois da margem, dizer isso claramente. "Acerta muito" não é
   "dá lucro".
9. **Testes automatizados nas partes críticas:** remoção da margem e probabilidade implícita, Kelly e regras de risco,
   bloqueio do modo real, ausência de vazamento (features pré-jogo só com dados anteriores ao apito; ao vivo, só até o
   minuto atual), cálculo de CLV.
10. **Lei e termos de uso.** Desde a MP 1.394, de 25/09/2026, a exploração, a oferta, a intermediação e a
    publicidade de apostas de quota fixa são **proibidas** no Brasil. A MP revogou a maior parte da Lei 14.790/2023 e
    está em vigor até 04/03/2027 se não for votada (verificado em 21/11/2026). Por isso o sistema é só uma ferramenta
    pessoal de estudo: nada de links, logos ou códigos de afiliado de casas de apostas, e nada de publicar sinais.
    **Confirmar em fonte oficial** ao escrever qualquer conteúdo legal ou tributário e exibir a data da verificação.
    Respeitar os termos de uso de cada fonte de dados (nada de raspagem proibida). Público: maiores de 18 anos.

## Arquitetura de agentes

| Agente | Responsabilidade |
|---|---|
| Dados | Calendário, resultados, tabelas, escalações, estatísticas por jogo (finalizações, xG, escanteios, cartões), eventos ao vivo e histórico de odds das 5 ligas |
| Odds e Mercado | Converte odds em probabilidade implícita, remove a margem (método proporcional, Shin ou power), acompanha o movimento das linhas e grava a odd de fechamento |
| Modelos pré-jogo | Elo/rating de força, Poisson e Dixon-Coles, modelos com xG; probabilidade de cada resultado (1X2, gols, ambos marcam, handicap asiático) com intervalo |
| Modelo ao vivo | Atualiza as probabilidades minuto a minuto com placar, tempo restante, expulsões e pressão (Poisson com intensidade variável no tempo) |
| Pressão | Índice de momento por time e por minuto (ataques perigosos, finalizações, escanteios, xG, toques na área, se disponíveis), com decaimento exponencial; os pesos começam como hipótese e só valem depois de testados (a pressão prevê o próximo gol?) |
| Valor | Compara a probabilidade do modelo com a do mercado sem margem; só gera sinal quando a vantagem supera a margem e uma folga mínima. Cada sinal tem força e justificativa em português |
| Notícias e Escalações (LLM) | Lesões, suspensões, rodízio, escalação confirmada, contexto (jogo decisivo, clássico, sequência de jogos, motivação no fim da temporada); gera contexto e features avaliáveis. Nunca decide. A situação na tabela (o que cada time ainda disputa) é calculada pelos dados, não pelo LLM; o LLM só cobre o que está em texto (desfalques, rodízio anunciado) |
| Risco da banca (regras fixas) | Tamanho da aposta, limites diários e de queda, exposição por rodada, faixa de odds, veto e kill switch |
| Alertas | Motor de regras definidas pelo usuário (ex.: "minuto 60–80, 0 a 0, pressão do mandante acima de X por 10 min → avisar"), com período de silêncio e, quando houver histórico, a taxa de acerto e o ROI que a regra teria tido |
| Avaliador | Backtest com odds históricas e margem real, walk-forward por temporada, CLV, calibração, consistência por liga e mercado (e reta final da temporada separada do resto), contagem de tentativas e alerta de overfitting e vazamento |
| Professor | Explicação didática em português de cada sinal, alerta e resultado; resumos por rodada e semanais |

Fluxo: `Dados → Modelos (pré-jogo / ao vivo) → Valor (contra o mercado sem margem) → Contexto (Notícias) → Risco (veto) →
Aprovação manual ou Automático (sempre no papel) → Registro → Avaliador/Professor`.

**Modos:** Aprovação (padrão: um clique no painel registra a aposta no papel) e Automático (no papel, sempre sob o
Agente de Risco, kill switch sempre visível).

**Mercados, em ordem:** 1X2, mais/menos 2,5 gols e handicap asiático (os mais líquidos, com odds de fechamento
confiáveis); depois ambos marcam; escanteios e cartões só no fim, se houver dados bons de odds.

## Dados (confirmar preço, cobertura e termos na Fase 0)

Orçamento inicial do usuário: **R$ 1.000** para começar (21/11/2026). Gastar o mínimo até o modelo provar valor;
**pedir aprovação antes de qualquer assinatura** e registrar o custo mensal no Status.

| Uso | Fonte | Custo (pesquisa de 21/11/2026, confirmar) | Quando |
|---|---|---|---|
| Histórico de resultados e odds, incluindo fechamento | football-data.co.uk | Grátis | Fase 2 |
| Calendário, resultados e tabela da temporada atual (API REST, token próprio) | football-data.org | Grátis: 12 competições (inclui as 5 ligas), 10 req/min, placar e calendário com atraso, **sem odds**; add-on de odds € 15/mês, ML Pack Light € 29 (10 temporadas) | Fase 1 (cofre) e Fase 2 |
| Calendário, escalações, estatísticas, eventos ao vivo e odds | API-Football (API-Sports) | Grátis 100 req/dia; Pro US$ 19/mês (7.500/dia); Ultra US$ 29/mês (75.000/dia); todos os planos com todas as ligas | Grátis na Fase 2; Pro/Ultra na Fase 7 |
| Odds de várias casas ao vivo e históricas | The Odds API | Grátis 500 créditos/mês; US$ 30/mês (20 mil); US$ 59/mês (100 mil). Histórico custa ~10× | Fase 4 (testar no grátis) e Fase 7 |
| Alternativa com dados mais ricos (xG etc.) | Sportmonks | Planos de ~€ 29 a € 129/mês, teste grátis de 14 dias | Só se a API-Football não bastar |
| xG histórico | Fontes públicas das grandes ligas europeias | Verificar termos | Fase 2 |

**Verificação da Fase 0 (21/11/2026; detalhes em `docs/fase-0-fundamentos.md`):**

- O football-data **perdeu a Pinnacle**. A coluna `PSCH` fica vazia na Premier League a partir de 17/01/2026, não
  existe em 2026/27 e está zerada no Brasil em 2026. No Brasil, o football-data só tem 1X2 de fechamento.
- **Fontes aprovadas pelo usuário em 21/11/2026, custo R$ 0:**
  - Histórico até 2025: football-data.co.uk, CSVs baixados por script lento.
  - Histórico de 2026 com Pinnacle e Betfair: OddsPapi grátis. O endpoint `/v4/historical-odds` não gasta cota, mas
    só atende jogos encerrados, aceita até 3 casas por chamada, exige 5 s entre chamadas e para de responder quando a
    cota mensal de 250 acaba. O código guarda uma reserva da cota.
  - Jogos do dia: football-data.org, com o token do usuário.
  - Odds atuais e fechamento daqui para frente: The Odds API grátis. O sistema grava cada foto no próprio banco.
  - **Descartadas:**
    - APIs de casas e exchanges (Betfair, Matchbook, Pinnacle), porque exigem conta numa casa de apostas, inviável
      com a MP 1.394. **Exceção decidida pelo usuário em 27/12/2026:** a API da Stake, com o token da conta dele,
      só para leitura (ver Status);
    - revendedores que raspam sites.
  - Itens a testar no início da Fase 2:
    - IDs das ligas na OddsPapi;
    - IDs dos mercados (mais/menos 2,5 e handicap asiático);
    - nome da Pinnacle na OddsPapi (`pinnacle` ou `pinnacle+30`);
    - se a OddsPapi tem histórico grátis anterior a 2026;
    - se o mercado de handicap da The Odds API traz o handicap asiático da Pinnacle;
    - comparação das odds da OddsPapi com o football-data.co.uk.
- **Decisões padrão aceitas para a Fase 1:**
  - verde-gramado como cor de destaque provisória;
  - `git init` sem commits, que só acontecem quando o usuário pedir;
  - Postgres na porta 15433 e Redis na 16380.
- **Referência de fechamento:** Pinnacle até ~jun/2025. Depois disso, Betfair Exchange (`BFEC*`) e média do mercado
  (`AvgC*`). O CLV é sempre reportado separado por referência.
- A API-Football guarda só 7 dias de odds, então o fechamento terá de ser gravado por nós.
- A The Odds API tem `pinnacle` e `betfair_ex_eu` (região `eu`), as 5 ligas, e histórico desde jun/2020.
- **xG histórico com licença limpa e grátis não existe:** o Understat só por raspagem e o FBref proíbe o uso em
  modelos. O football-data tem `HxG`/`AxG` da Premier League e da La Liga desde 2026/27.

**Sem raspagem de Sofascore, FotMob, Flashscore e afins:** não há API oficial, os dados são licenciados de terceiros,
os termos dessas fontes costumam proibir raspagem, e a raspagem quebra com bloqueios. Usar só fontes com licença ou
termos que permitam o uso.

## Stack

Igual ao IntelliQuant, para reaproveitar padrões:

- **Backend:** Python 3.12 com uv; FastAPI + Pydantic v2; SQLAlchemy 2 + Alembic; pandas/numpy, scipy, statsmodels;
  tarefas periódicas e ao vivo com Redis (fila, cache e pub/sub).
- **Autenticação:** Argon2, JWT de curta duração com refresh token em cookie httpOnly, 2FA opcional (TOTP), limite de
  tentativas.
- **Logs:** JSON estruturado, sem dados sensíveis.
- **ML:** scikit-learn, LightGBM, SHAP, MLflow; Optuna sempre dentro do walk-forward, com contagem de tentativas.
  Regressão logística e gradient boosting antes de redes neurais. Treino local.
- **Banco:** PostgreSQL + TimescaleDB (eventos ao vivo e histórico de odds); Redis.
- **Frontend:** Next.js (App Router) + TypeScript estrito; Tailwind CSS + shadcn/ui; Lucide; TanStack Query; Zustand se
  precisar; React Hook Form + Zod; WebSocket para placar, pressão, odds e alertas.
- **Gráficos:** Apache ECharts para o gráfico de pressão (linha por time ao longo dos 90 minutos, com marcadores de
  gol, cartão e substituição), probabilidades ao vivo, banca, drawdown e calibração.
- **LLM:** API do Claude (SDK oficial `anthropic`) para Notícias/Escalações e Professor, com orçamento mensal definido
  pelo usuário.
- **Infra:** Docker Compose com perfis `dev` e `prod`, limites de memória/CPU. 100% local (Windows + Docker
  Desktop/WSL2) até o usuário pedir a nuvem.
- **Qualidade:** Ruff, mypy nas partes críticas, pytest; pre-commit com verificação de segredos; GitHub Actions.

## Identidade visual

- Mesmo estilo "terminal" moderno do IntelliQuant, tema escuro padrão com opção clara; tokens de base iguais (fundo
  `#0E1220`, barra `#0A0D18`, painel `#181D2E`, texto `#ECEEF5`, secundário `#A0A7BA`). Cor de destaque própria do
  IntelliSports.AI a definir com o usuário (provisória: um verde de gramado). Inter e Space Grotesk.
- Tela principal: lista de jogos do dia por liga; cartão do jogo com probabilidades do modelo × mercado, valor, e "Por
  que este sinal chegou até você"; tela ao vivo com o gráfico de pressão, placar, probabilidades minuto a minuto e
  alertas; banca, histórico de apostas no papel, CLV e calibração.
- **Autoexplicativo para quem nunca apostou:** todo termo (odd decimal, probabilidade implícita, margem, valor, CLV,
  Kelly, handicap asiático, xG, variância) ligado ao glossário; todo gráfico com "Como ler este gráfico"; toda regra
  ajustável diz o que acontece se aumentar ou diminuir.
- Responsivo: no celular, jogos ao vivo, alertas, aprovar/rejeitar e kill switch.
- Estados de carregamento, vazio e erro em todas as telas.

## Fases

| # | Fase | Status |
|---|---|---|
| 0 | Fundamentos: verificação legal (fonte oficial e data), fontes de dados (custo, cobertura, termos), jogo responsável, conceitos (odds, margem, valor, CLV) | Concluída (21/11/2026) |
| 1 | Base: estrutura, Docker Compose, banco, autenticação, cofre de credenciais, painel vazio e estrutura do onboarding | Concluída (21/11/2026) |
| 2 | Dados históricos: resultados, estatísticas, xG e odds (com fechamento) das 5 ligas, ~10 temporadas quando houver | Concluída (22/11/2026) |
| 3 | Motor de avaliação: backtest de apostas com margem real, CLV, calibração, walk-forward, pré-registro e N | Concluída (23/11/2026) |
| 4 | Modelos pré-jogo (Elo, Poisson/Dixon-Coles, xG) contra o mercado → **veredito honesto sobre valor** | Concluída (23/11/2026) |
| 5 | Agente de Risco da banca, apostas no papel e Modo Aprovação | Concluída (23/11/2026) |
| 6 | Notícias/Escalações (LLM) e Professor | Concluída (23/11/2026) |
| 7 | Ao vivo: dados em tempo real, modelo ao vivo, gráfico de pressão e motor de alertas (com aprovação do custo dos dados) | Concluída no plano grátis (24/11/2026) |
| 8 | ML (meta-modelos, calibração, SHAP, drift), painel completo, notificações e Modo Automático (no papel) | Concluída (24/11/2026) |
| 9 | Observação no papel (pelo menos 3 meses ou meia temporada) e relatório honesto | Em andamento (iniciada em 24/11/2026; relatório a partir de 23/02/2027) |
| 10 | Nuvem e qualquer discussão sobre dinheiro real (somente quando o usuário pedir) | Pendente |

## Onboarding "Começando do Zero"

Wizard com barra de progresso, progresso salvo por usuário:

1. Conceitos mínimos: odd decimal, probabilidade implícita, margem da casa, valor, variância; mini-quiz.
2. Por que a maioria perde: margem, viés de confirmação, "recuperar perdas"; jogo responsável e onde pedir ajuda.
3. Lei no Brasil: a proibição da MP 1.394/2026, o que ela significa para o apostador, o regime anterior (Lei
   14.790/2023, `.bet.br`, imposto sobre prêmios) e idade mínima. Confirmar em fonte oficial e mostrar a data.
4. Banca: o que é, por que separar, Kelly fracionado com exemplo numérico.
5. Conectar fontes de dados (chaves pelo cofre, botão de teste).
6. Chave da API do Claude (limite de gastos, botão de teste).
7. Primeiro backtest guiado: rodar um modelo e interpretar ROI, CLV e calibração.
8. Primeira aposta no papel guiada: sinal, valor, tamanho e registro.
9. Ao vivo: ler o gráfico de pressão e criar a primeira regra de alerta.

## Convenções de código

- Python 3.12 com type hints; pacote em `backend/intellisports/` (`api/`, `services/`, `security/`, `models/`,
  `risk_limits.py`), testes em `backend/tests/`, scripts em `backend/scripts/`, migrações em `backend/alembic/`.
- Dependências com versões fixas (`uv.lock`, `package-lock.json`).
- Erros da API: `{"detail": {"code", "message"}}` com mensagem em português; nunca repassar texto de exceções externas.
- Configuração via `get_settings()`; segredos como `SecretStr`.
- Horários gravados em UTC; exibidos em Brasília.
- **Horário de Brasília (UTC−3) em tudo o que o usuário lê**: conversa, Status deste arquivo, `docs/`, WhatsApp e painel. Ao citar um horário, conferir a hora certa no banco (`select now() at time zone 'America/Sao_Paulo'`) ou com `date -u -d '-3 hours'`; no Git Bash, `TZ=America/Sao_Paulo date` devolve UTC sem avisar. Horários técnicos em UTC (tarefas, cortes de código) levam o sufixo "UTC" e, quando importarem ao usuário, o equivalente em Brasília.
- Features e rótulos nunca usam dados futuros; todo split é temporal (por data do jogo).
- Windows: o caminho do projeto tem espaços. Sempre usar aspas em scripts e volumes do Docker.

## Status e decisões

- **21/11/2026:** projeto definido a partir de uma conversa no IntelliQuant. Ligas escolhidas pelo usuário.
  Decisões: orçamento inicial de R$ 1.000 para dados e API; começar com dados históricos gratuitos; dados pagos só
  quando a fase precisar e com aprovação; pré-jogo antes do ao vivo; dinheiro real no futuro, no mesmo esquema do
  IntelliQuant (bloqueado por padrão, só depois da observação e com decisão do usuário).
- **21/11/2026, Fase 0 concluída** (`docs/fase-0-fundamentos.md`):
  - **Lei:** a MP 1.394/2026 proíbe as apostas de quota fixa no Brasil. O estudo no papel, de uso pessoal, continua
    compatível. Dinheiro real não tem caminho legal hoje; reverificar depois de 04/03/2027.
  - **Dados:** fases 0 a 4 a custo zero (football-data e The Odds API no plano grátis). The Odds API 20K
    (~R$ 177/mês) a partir da Fase 5. API-Football Pro (~R$ 112/mês, preço não confirmado) a partir da Fase 7.
    Custo mensal atual: **R$ 0**.
  - **Fechamento de referência:** Pinnacle até ~jun/2025. Depois, Betfair Exchange e média do mercado.
  - **Portas propostas:** Postgres 15433 e Redis 16380, ambos só em 127.0.0.1.
- **21/11/2026, Fase 1 concluída** (`docs/fase-1-base.md`):
  - Compose `intellisports` com painel 3100, API 18100, Postgres 15433 e Redis 16380. Volume do banco:
    `intellisports_sportsdb`.
  - Modo papel travado; tetos de risco em `risk_limits.py`.
  - Autenticação com 2FA e cofre (provedores: football-data.org, The Odds API, OddsPapi e Claude).
  - Jogo responsável: aviso fixo, 18+ e pausa voluntária que só estende.
  - Glossário e onboarding (passos 1–6).
  - 99 testes no backend; build, lint e tipos do frontend passando.
  - Projeto Compose anterior com o nome `intellisports` (set/2026): o usuário autorizou e o volume
    `intellisports_pgdata` (PostgreSQL 16, 2,3 GB) foi apagado em 21/11/2026. Ainda restam desse projeto os
    containers parados `api`, `collector` e `web` e as imagens deles.
  - Ainda sem commits; commits só quando o usuário pedir.
- **22/11/2026, Fase 2 concluída** (`docs/fase-2-dados.md`):
  - **Histórico (football-data.co.uk):** 20.539 jogos disputados e ~1,08 milhão de odds; Europa 2016/17 a 2026/27,
    Brasil 2012 a 2026. Odds de pré-fechamento (sexta ou terça à tarde) e de fechamento; um modelo pré-jogo nunca
    usa a de fechamento como entrada. (Os ~21.900 jogos e ~1,25 milhão de odds citados antes estavam errados.)
    Comando: `docker compose exec api-dev python scripts/import_football_data_co_uk.py` (cache em
    `backend/data/raw`, uma requisição a cada 4 s, pula arquivos idênticos ao último importado; `--force` regrava).
  - **Fuso:** Europe/London confirmado contra o UTC do football-data.org (410 de 410 jogos europeus, 347 de 350 do
    Brasileirão; os 3 restantes foram remarcados).
  - **Margem medida no fechamento (football-data.co.uk):** Pinnacle 1X2 2,6%, mais/menos 3,0%, handicap 2,1%,
    Brasileirão 3,1%; média do mercado 1X2 4,3–4,9%, Brasileirão 6,8%.
  - **Calendário (football-data.org):** temporada atual das 5 ligas no banco; "Jogos de hoje e dos próximos dias" no
    Painel, com botão de atualizar (status e placar com atraso no plano grátis).
  - **Pareamento de times** pelos jogos (horário e placar), com eliminação progressiva; apelidos em `team_aliases`.
    98 de 98 times do football-data.org e todos os da OddsPapi.
  - **OddsPapi:** cota grátis de 250/mês (gasta: 11); histórico grátis **só desde 13/01/2026**; `pinnacle`
    funciona; ligas 17/23/8/35/325; mercados 101 (1X2), 1010 (mais/menos 2,5), handicap um ID por linha.
    Fechamento = último preço antes do **horário marcado** (a Pinnacle abre o ao vivo nesse horário) e só se o preço
    mudou na última hora. 1.404 jogos com fechamento da Pinnacle (de 1.509). Conferência contra a Betfair: ~0,5 p.p.
    de diferença por resultado, sem viés relevante → dados confiáveis. Cobertura da Pinnacle em 2025/26 subiu de
    ~50–55% para 93–95%. Atualizar depois de cada rodada com `scripts/import_oddspapi_history.py` (só baixa jogos
    novos; 1 requisição por liga). Faltam as 3 rodadas finais do Brasileirão (até 02/12).
  - **The Odds API:** `spreads` traz o handicap asiático da Pinnacle (só a linha principal); `totals` só a linha
    principal (2,5 em 4 de 21 jogos), o que pesa na Fase 5; Betfair só 1X2. Créditos: 3 de 500.
  - **Compressão do TimescaleDB** (migração 0004, pedida pelo usuário): `odds_quotes` é hypertable pelo horário do
    jogo (partes de 90 dias), comprimida por casa e mercado; partes com jogos de mais de 120 dias são comprimidas
    automaticamente. Banco: 277 MB → 57 MB. Arquivos brutos: ~220 MB em `backend/data/raw`.
  - **Cliente HTTP** pede gzip (OddsPapi: ~10× menos dados).
  - **Tela Dados:** cobertura, margens e conferência das fontes, com atualização automática a cada minuto.
  - 175 testes no backend; lint, tipos e Prettier do frontend passando. Custo mensal: **R$ 0**.
  - Tokens cadastrados pelo usuário no cofre em 22/11/2026 (football-data.org, The Odds API, OddsPapi, Claude).
- **23/11/2026, Fase 3 concluída** (`docs/fase-3-avaliador.md`):
  - **Avaliador** em `backend/intellisports/evaluation/`: walk-forward por linha do tempo de eventos (decisão no momento
    da coleta da odd de pré-fechamento, sexta ou terça 12:00 UTC; resultado revelado 2h15 após o apito), liquidação
    de 1X2, mais/menos e handicap asiático (linhas de quarto e devolução), remoção da margem (proporcional, Shin,
    power), CLV contra Pinnacle, Betfair e média (separados), log loss/Brier/calibração contra o mercado, ROI com IC
    por bootstrap, PSR e Sharpe deflacionado pelo N.
  - **Pré-registro e N:** tabelas `trials` e `backtest_runs` (migração 0005). Configuração congelada por hash;
    critérios e risco só apertam; N conta todo teste que não é controle; resultado oficial = primeira execução
    concluída; execução com defeito fica como "invalidada" com o motivo. Nada é apagado.
  - **Critérios mínimos de aprovação:** 300+ apostas; CLV médio > 0 com p < 0,05 contra a referência; Sharpe
    deflacionado ≥ 0,95; ROI positivo em 60%+ das temporadas.
  - **Decisões:** preço da aposta = média do mercado no pré-fechamento (Pinnacle e Bet365 aceitas); **máxima do
    mercado descartada** (soma < 100% em 45% dos jogos); tetos por aposta de `risk_limits.py`; a banca quebra quando
    não cobre uma aposta mínima; pausas diária e por queda ficam para a Fase 5. Brasileirão sem backtest de apostas
    (sem pré-fechamento), só avaliação das probabilidades.
  - **Regra de plausibilidade** (`odds_math.plausible_market`): mercado com soma de probabilidades fora de 100–120%
    é erro de dado e fica de fora da importação, do Avaliador e da tabela de margens. Os 70 mercados (0,01%) que
    estavam no banco foram apagados em 23/11/2026 com autorização do usuário (`scripts/clean_implausible_odds.py`).
  - **Controles** (`backend/trials/*.json`, fora do N): mercado (0 apostas; sexta erra mais que o fechamento),
    favorito (ROI −2,2%, CLV −3,8%, quebrou em 2020), zebra (ROI −11,5%, CLV −6,1%, quebrou em 2017), ruído (ROI
    −2,9%, CLV −5,4%). O motor não inventa lucro.
  - **Tela Avaliação** (N, testes, registro de controles, detalhe com gráficos ECharts) e passo 7 do onboarding.
    ECharts 6.1.0; numpy 2.5.4 e scipy 1.18.1 no backend.
  - 272 testes no backend; build, lint e tipos do frontend passando. Custo mensal: **R$ 0**. N de tentativas: **0**.
- **23/11/2026, Fase 4 concluída** (`docs/fase-4-modelos.md`):
  - **Veredito: nenhum valor.** Elo (`forecasting/elo.py`) e Dixon-Coles (`forecasting/dixon_coles.py`), com
    hiperparâmetros da literatura fixados no pré-registro, erram mais que a média do mercado de sexta em 8 temporadas
    (log loss 1X2: Elo 0,987, Dixon-Coles 0,985, mercado 0,968, Pinnacle no fechamento 0,964). Apostando onde
    discordam do mercado: CLV −5,3% e −5,1% (pior que apostar sempre no favorito, −3,8%: seleção adversa), bancas
    quebradas em 2019. Os dois ficam **desligados** para apostas (regra 6).
  - **N de tentativas: 2.** Modelos de verdade não podem ser registrados como controle; parâmetros desconhecidos são
    recusados no registro.
  - xG não testável (sem histórico com licença limpa). O ROI de +0,3% do handicap no Dixon-Coles (uma temporada, sem
    CLV, escolhido depois) não é achado.
  - Próximos caminhos possíveis, cada um soma no N: contexto da tabela na reta final; modelo + mercado combinados;
    qualidade das probabilidades no Brasileirão; ou seguir para a Fase 5 com os sinais desligados.
  - 287 testes no backend. Custo mensal: **R$ 0**.
- **23/11/2026, estudo do Sofascore** (`docs/estudo-sofascore.md`, pedido do usuário): a `/api/v1` é interna, não
  pública; a central de ajuda diz que não há API por contrato com os fornecedores de dados; há bloqueio anti-robô
  ativo (403 "challenge"); os Termos (18/09/2024) proíbem raspagem, agregação e solicitações automatizadas (2.9) e a
  extração do banco de dados (2.8), e dizem que a plataforma não é para apostas (2.11). **A regra de não raspar o
  Sofascore fica mantida.** Para o ao vivo (Fase 7): índice de pressão próprio a partir dos eventos da API-Football,
  testado pelo Avaliador; o Pressure Index da Sportmonks (~€ 29 + € 24/mês, a confirmar) fica como alternativa paga.
- **23/11/2026, estratégia do contexto da tabela** (pedida pelo usuário; `docs/fase-4-modelos.md`, seção 7):
  `forecasting/table_context.py` decide "sem objetivo" de forma matemática (melhor e pior colocação possíveis do mesmo
  lado das fronteiras título/4º/6º/3 últimos). Regra pré-registrada: apostar no motivado contra o sem objetivo, odd de
  sexta. **Reprovada:** 446 apostas, ROI +1,2% (IC −9,6% a +12,4%), CLV −4,7%. O motivado venceu 47,8% contra 45,5%
  previstos pelo fechamento (p = 0,18). O recorte "motivado fora" (47,5% contra 42,1%) foi visto depois e não é
  achado; replicação possível no Brasileirão 2012–2026, com pré-registro novo. **N de tentativas: 3.**
- **23/11/2026, replicação no Brasileirão** (`docs/fase-4-modelos.md`, seção 7.1): mesma regra do contexto da tabela,
  2012–2026, com fronteiras do Brasil (título, G4, G6, 12º, Z4), aposta à odd de fechamento e critério pré-registrado
  "vence mais que o fechamento da Pinnacle previa" (o motor exige esse critério com preço de fechamento e o proíbe com
  preço de sexta). **Inconclusivo:** 107 apostas; motivado venceu 45,8% contra 45,4% previstos (p = 0,47); ROI −6,4%.
  Secundário "motivado fora": 45,5% contra 41,5% em 55 jogos (p = 0,27), mesma direção, sem evidência. Não juntar com
  a Europa (foi onde o padrão foi visto). **N de tentativas: 4.** O registro reconhece configurações antigas
  equivalentes (campos novos com valor padrão não inflam o N).
- **23/11/2026, motivado fora em 11 ligas novas** (`docs/fase-4-modelos.md`, seção 7.2): importadas 11 ligas só de
  pesquisa (`RESEARCH_LEAGUES` em `services/leagues.py`; fora do calendário, da OddsPapi e do painel; importação com
  `scripts/import_football_data_co_uk.py --research`): ~44.400 jogos de 2016/17 a 2026/27. Teste pré-registrado antes
  de importar: **reprovado**, 536 apostas, visitante motivado venceu 39,6% contra 41,6% previstos pelo fechamento
  (p = 0,84), ROI −10%. **Hipótese do contexto da tabela encerrada** (Europa +5,4 pontos visto depois → Brasil +4,0
  sem significância → 11 ligas novas −2,0). **N de tentativas: 5.** Importações grandes em períodos antigos incham
  os índices comprimidos: rodar `scripts/compact_odds.py` (896 MB → 135 MB). O importador só apaga odds de jogos que
  já existiam e filtra pelo período (sem isso, estourava o limite de descompressão do TimescaleDB).
- **23/11/2026, Fase 5 concluída** (`docs/fase-5-banca.md`):
  - **Agente de Risco** (`services/risk.py`): função pura com vetos em ordem fixa:
    - kill switch "Parar tudo", sempre no topo;
    - pausa voluntária;
    - pausa por queda gravada, com revisão só depois de 7 dias;
    - stop diário até a meia-noite de Brasília;
    - jogo não iniciado e odd de no máximo 30 minutos;
    - faixa de odds de 1,40 a 5,00 e uma aposta por mercado por jogo;
    - tamanho: 1/4 de Kelly com teto de 1% (palpite manual: 1% fixo), reduzido para caber na exposição de 5% de
      **todas** as apostas abertas (mais restritivo que "por rodada").

    O usuário nunca escolhe o valor. Os limites só apertam, e afrouxar fica bloqueado durante qualquer pausa. Tetos
    novos em `risk_limits.py`.
  - **Apostas no papel** (`services/paper_betting.py`, migração 0006):
    - a odd vem sempre da foto mais recente (média das casas, o mesmo preço do Avaliador), nunca digitada;
    - liquidação pelo placar do calendário;
    - CLV por referência contra o fechamento do histórico (OddsPapi e football-data.co.uk);
    - `assert_paper_mode` de novo antes de gravar;
    - histórico do Agente de Risco em `risk_events`;
    - banca inicial de R$ 1.000 fictícios, que só muda antes da primeira aposta.
  - **The Odds API** (`services/the_odds_api.py`):
    - fotos por liga (3 créditos), com reserva de 50 créditos e intervalo de 10 min;
    - resumo em Pinnacle, Betfair e média de 3+ casas;
    - pareamento por horário e nome.
    - **Teste real:** 20 de 20 jogos da Premier League pareados certos. Créditos: 6 de 500 usados no total.
    - **Limitação do plano grátis:** o handicap pela média das casas é raro (região `eu`).
  - **Modo Aprovação** (`services/signals.py`): só testes com resultado oficial "aprovado" geram sinais. Aprovar
    re-precifica (odd caiu = veto) e passa pelo Agente de Risco. Hoje **nenhum componente aprovado, então nenhum
    sinal**; a tela explica isso.
    - **Palpite manual** (decisão desta fase): mesmas regras e aposta fixa de 1%, separado dos sinais e fora do N.
      Serve para o usuário medir o próprio CLV.
  - **Telas:** Banca (`/banca`) e Sinais e apostas (`/apostas`), "Parar tudo" no cabeçalho, cartão da banca no Painel,
    passo 8 do onboarding e termos novos no glossário (stop diário, exposição, sinal).
  - **The Odds API 20K não assinada:** sem sinais, o plano grátis basta.
  - 356 testes no backend; build, lint, tipos e Prettier do frontend passando. Custo mensal: **R$ 0**.
    N de tentativas: **5**.
- **23/11/2026, Fase 6 concluída** (`docs/fase-6-claude.md`):
  - **Orçamento do Claude:** US$ 10/mês, escolhido pelo usuário. A chamada é recusada antes de ir à API se o pior
    caso não couber. Custo real gravado em `llm_usage`, com tokens, cache e buscas (US$ 0,01 cada). Modelo por uso,
    trocável na tela; os dois começam no Opus 5.5. Gasto nos testes: US$ 0,72.
  - **Feeds RSS descartados (regra 10):**
    - BBC, Sky, ge, Marca, Gazzetta e Football Italia proíbem leitura automatizada ou por IA;
    - AS e kicker ficam em zona cinzenta;
    - as 100 manchetes do ge lidas antes da verificação foram apagadas com autorização do usuário.

    Highlightly fica de fora por decisão do usuário (termos proíbem "support betting"). A API-Football grátis não cobre
    a temporada atual.
  - **Notícias:**
    - notas coladas pelo usuário e organizadas pelo Claude;
    - "Pesquisar com o Claude" em cada jogo: busca e leitura da Anthropic, como no chat, com até 4 buscas, 3 páginas e
      6 mil tokens por página, e fatos com a URL da fonte.

    Teste real: 13 fatos em Chapecoense × Palmeiras, por US$ 0,42 antes do limite de tokens por página (o Sonnet ou o
    Haiku custam menos). Os fatos são contexto e nunca entram em modelo ou risco.
  - **Estatísticas grátis** (`services/match_context.py`): confronto direto, forma, cartões e escanteios, só com jogos
    anteriores. O Brasileirão não tem cartões e escanteios no histórico.
  - **Professor:** explica cada aposta e escreve o resumo da semana a partir de números do código. Os textos ficam
    guardados; teste real a US$ 0,022 por texto.
  - **Ao vivo:** hoje só status e placar com atraso (football-data.org). O gráfico de pressão e as estatísticas do
    Brasileirão ficam para a Fase 7, com fonte paga. Referência de experiência de uso indicada pelo usuário: CornerPro.
  - Migrações 0007 e 0008. 381 testes no backend; frontend passando. Custo mensal de dados: **R$ 0**.
- **23/11/2026, API-Football verificada** (preços copiados pelo usuário do dashboard.api-football.com):
  - **Planos:** Pro US$ 16/mês (7.500 requisições/dia, 300/min), Ultra US$ 26 e Mega US$ 36, mais impostos; descontos
    de 10% a 30% para 3 a 12 meses.
  - **Sem renovação automática:** ao vencer, a conta volta ao plano grátis.
  - **Plano grátis:** 100 requisições/dia e só temporadas antigas.
  - **Termos (trechos indexados; o site bloqueia leitura automatizada):**
    - não proíbem estudo pessoal;
    - uso em plataformas de apostas pode exigir licenças dos detentores de direitos;
    - revenda proibida.
  - **Cadastro em Conexões:** `api_football`, com teste pelo `/status`, que não gasta cota.
  - **Pendente:** o usuário cadastrar a chave grátis para rodar `scripts/check_api_football_coverage.py` (cobertura
    oficial das 5 ligas) antes de decidir a assinatura.
- **24/11/2026, Fase 7 concluída no plano grátis da API-Football** (`docs/fase-7-ao-vivo.md`, decisão do usuário):
  - **Fonte:** o plano grátis entrega ao vivo (lista e jogo pelo id, com eventos, 16 estatísticas, xG e escalações
    numa requisição), com 3 a 7 minutos de atraso e 100 requisições por dia. Consultas por liga e temporada são
    recusadas.
  - **Coletor:** serviço `worker-dev`, um jogo por vez, foto a cada 2 minutos (~60 requisições por jogo), reserva de
    10.
  - **Pressão:** hipótese com pesos declarados, janela de 10 minutos e meia-vida de 5. Não entra em modelo nem em
    sinais até ser testada.
  - **Modelo ao vivo:** Poisson com tempo restante, força pelas odds pré-jogo sem margem, expulsões. Não gera
    apostas.
  - **Alertas:** regras com minuto, placar, pressão sustentada e sinais combinados (finalizações e escanteios em 10
    minutos). **Cada regra soma no N** (`trial_count` inclui as regras).
  - **Tela Ao vivo** e passo 9 do onboarding. Referência visual indicada pelo usuário: CornerPro, sem raspagem.
  - **Teste real:** Santos × Grêmio acompanhado de ponta a ponta.
  - Migração 0009; 395 testes no backend; frontend passando.
  - **Pendente:**
    - decidir o Pro ou outra fonte depois de usar o grátis;
    - validar a pressão com jogos acompanhados;
    - tabela de frequências por mercado comparada com o mercado.
- **24/11/2026, tabela de frequências** (`/frequencias`, `services/frequencies.py`; `docs/fase-7-ao-vivo.md`, seção 9):
  - **Amostra:** últimos 10 jogos em casa do mandante e 10 fora do visitante, antes do apito.
  - **Mercados:** gols (+0,5 no 1º tempo, +1,5, +2,5, ambos marcam) e resultado.
  - **Em cada célula:** odd justa por frequência e margem de erro. Com odds, o mercado sem margem e a diferença, que
    só ganha cor fora da margem.
  - É descrição, não sinal; virar estratégia exige pré-registro.
  - **Lição de Santos × Grêmio:** a pressão do Grêmio subiu depois do gol de pênalti, porque o próprio lance entra no
    índice. O teste da pressão deve usar só o que veio antes do lance.
  - 398 testes no backend; frontend passando.
- **24/11/2026, Fase 8 concluída** (`docs/fase-8-ml-automatico.md`):
  - **Meta-modelo (Modelo 3, `forecasting/meta.py`, scikit-learn 1.9.1):** regressão logística sobre o mercado sem
    margem mais as discordâncias do Elo e do Dixon-Coles.
    - **Reprovado:** log loss 1X2 de 0,9672, contra 0,9675 da sexta (empate técnico) e 0,9644 do fechamento da
      Pinnacle. Os pesos mostram que ele confia quase só no mercado.
    - **Apostas:** 1.891, CLV −3,9% (p = 1,0), ROI +0,7% (IC −6,1% a +7,3%), Sharpe deflacionado 0,02.
    - LightGBM e SHAP não foram tentados: com as mesmas entradas, mais flexibilidade só acha ruído. Uma tentativa
      nova precisa de informação nova (escalação confirmada, ao vivo validado).
    - **N de tentativas: 6.**
  - **Monitor de drift:** um componente aprovado é desligado com CLV médio negativo em 2 verificações diárias
    seguidas (30 ou mais apostas com fechamento) e só volta com ação do usuário.
  - **Modo Automático (papel):** aprova sinais pendentes pelo Agente de Risco, no coletor. Não coleta odds nem gera
    sinais sozinho.
  - **Notificações:** sininho, aviso do navegador e silenciamento por tipo; só do que já aconteceu (regra 5).
  - **Painel com faixa de status** e pesos do modelo na página do teste.
  - Migração 0010; 407 testes no backend; frontend passando. Custo mensal: **R$ 0**.
- **24/11/2026, Fase 9 em andamento** (`docs/fase-9-observacao.md`). **Observação iniciada pelo usuário em
  24/11/2026, às 15:41 de Brasília** (protocolo v1, código `11ca52dd`); relatório final a partir de 23/02/2027.
  **N de tentativas: 7.**
  - **Protocolo congelado com hash** (`services/observation.py`, migração 0011): 91 dias; relatório final só depois da
    data mínima, e congelado.
  - **Perguntas:**
    - apostas e palpites no papel: CLV, ROI e acertos (descritivo, fora do N);
    - **a pressão prevê o próximo gol?** (soma 1 no N): pressão só com fotos até 2 min antes do gol, comparada com o
      previsto pela força dos times (odds pré-jogo e expulsões); teste z; 60+ gols qualificados; resultado escondido
      até a regra de parada (data mínima com 60 gols, ou 31/05/2027);
    - regras de alerta: gol em 15 min contra o previsto.
  - **Acompanhamento automático:** um jogo por vez, com cota de 70+; o primeiro das 5 ligas com apito entre 2 e 20 min
    atrás (ordem fixa de ligas no empate). Na API-Football, a busca do jogo na lista ao vivo desiste em 30 min (antes,
    3 h).
  - **Coleta automática** (`services/collection.py`, `job_runs`): calendário e liquidação a cada hora, fechamento da
    Pinnacle 1×/dia depois das 06:00 UTC (só ligas com jogos novos) e CSVs do football-data.co.uk a cada 3,5 dias.
    A The Odds API continua no clique.
  - Tela `/observacao` e termos "Observação no papel" e "Regra de parada" no glossário.
  - **Coletor com 768 MB:** a lista de mercados da OddsPapi (22 MB) estourava os 256 MB e o coletor reiniciava em
    ciclo; agora só as linhas de handicap ficam num arquivo pequeno (`ah_lines.json`).
  - **CSVs incrementais:** a coleta automática só regrava odds de jogos novos ou dos últimos 14 dias (regravar a
    temporada toda estourava o limite de descompressão do TimescaleDB); regravação completa só com `--force`.
  - 422 testes no backend; frontend passando. Custo mensal: **R$ 0**.
  - **Em 2027:** atualizar `CURRENT_BRAZIL_SEASON` quando o Brasileirão começar.
- **24/11/2026, Sportmonks grátis integrada** (`docs/fase-9-observacao.md`, seção 7; migração 0012):
  - **Cobertura:** todos os jogos da Premier League e da Bundesliga ao vivo, uma foto por minuto, com eventos e ~50
    dados por jogador (chutes do time = soma dos jogadores).
  - **Fora do grátis:** xG, Pressure Index e trends (403); xG ao vivo custaria ~€ 159/mês.
  - **Ligas e limite:** Serie A, La Liga, Brasileirão e Champions não estão no grátis; ~180 requisições por hora.
  - **Fontes separadas por `source`:** o teste da pressão v1 continua só com a API-Football.
  - **Descartadas:** Betfair Developer (conta de apostas; proxy violaria termos), thebet365api.com (revenda não oficial
    de preços da bet365), GoalCodex (sem ao vivo) e sportsapi.com (diretório).
  - 429 testes no backend; frontend passando. Custo mensal: **R$ 0**.
- **24/11/2026, API-Football Pro assinada pelo usuário** (US$ 16/mês mais impostos, ~R$ 100; sem renovação
  automática). A mesma chave do cofre passou para o plano Pro (7.500 requisições/dia), válida até 25/12/2026,
  conferido pelo `/status`. **Custo mensal: ~R$ 100.** Cuidado com IP compartilhado (artigo da API-Football): chamadas
  espaçadas, sem rajadas, um único coletor, ler os cabeçalhos de limite e recuar no 429.
- **25/11/2026, coletor de vários jogos** (`services/live_feed.py`; `docs/fase-9-observacao.md`, seção 8; migração
  0013): todos os jogos de 11 competições (as 5 ligas, Champions, Liga Europa, Championship, Copa do Brasil,
  Libertadores e Série B), uma foto por minuto com xG, agenda a cada 6 h, odds pré-jogo da API-Football (Pinnacle e
  média) só para a força dos times. Recuo no 429 e reserva de 5% da cota. Com plano grátis, volta o modo de um jogo
  por vez. Protocolo v1 inalterado.
  - **Protocolo v2 da pressão aprovado pelo usuário e registrado em 25/11/2026** (código `747f552b`, tabela
    `protocol_registrations`, migração 0014): mesmo índice e medição do v1; todos os jogos encerrados das 11
    competições com apito depois do registro e com odds pré-jogo; tamanho fixo de 500 gols qualificados (resultado
    escondido até lá e congelado depois); prazo 31/05/2027. **N de tentativas: 8.**
  - Cinco times de copa duplicados na primeira agenda foram juntados aos times das ligas, com autorização do usuário.
  - 444 testes no backend. Custo mensal: **~R$ 100**.
- **25/11/2026, Git, backup, quadro ao vivo e odds ao vivo** (`docs/fase-9-observacao.md`, seções 9 e 10):
  - **Git:** primeiros commits, pedidos pelo usuário (sem repositório remoto ainda).
  - **Backup diário:** serviço `backup` do Compose, em `./backups`, com 7 cópias.
  - **Quadro de vários jogos** em Ao vivo. Atraso do Pro medido em ~1 minuto.
  - **Odds ao vivo da API-Football:** gravadas só para estudo, com decisão do usuário. A casa não é informada; é
    provável que seja a bet365. Migração 0015. Margem ao vivo medida: ~7% no resultado e ~12% no próximo gol.
  - **Disco C: lotado (250 MB livres):** limpos o cache de build do Docker e o projeto antigo de setembro, com
    autorização do usuário. O disco virtual do Docker só encolhe com o Docker parado, o que pararia o IntelliQuant.
  - 448 testes no backend.
- **25/11/2026, decisão do usuário: nenhuma fonte paga além da API-Football Pro.** TheSports, Sportmonks paga e
  Live-Score-API descartadas; sem ataques perigosos nem mapa de calor (dependem de rastreamento da bola). O índice
  de pressão é próprio e se prova pelos testes contra o mercado.
  - **Ao vivo:** quem chutou em cada minuto, escalação em campo com fotos, faltas e desarmes por jogador, resumo
    por período, posse recente e selos de Forte Pressão e Superioridade, só descritivos (`services/live_insights.py`).
  - **Alertas:** condições de xG, chutes, posse recente, vermelho e Forte Pressão. Mercado-alvo por regra: próximo
    gol do time em foco, ou mais gols na linha principal. Odd ao vivo gravada no disparo e ROI hipotético por regra.
    Migração 0016.
  - **Próximo:** famílias de regras (escanteios, cartões, jogador, pré-live), cada uma com o seu mercado.
  - 456 testes no backend.
- **25/11/2026, escanteios, regras-modelo, Diário e replay** (migrações 0016–0017):
  - **Escanteios ao vivo:** próximo escanteio de cada time e linha asiática de escanteios, gravados nas odds ao
    vivo. Viram mercados-alvo das regras.
  - **7 regras-modelo** (4 de gols, 3 de escanteios), pedidas pelo usuário a partir de leituras comuns de
    analistas. **Não testadas**; registradas e ativas. **N de tentativas: 15.**
  - **Diário de entradas** (`/diario`, `services/journal.py`): cada disparo é uma entrada simulada de 1 unidade à
    odd do minuto. Não é aposta no papel: não passa pelo Agente de Risco nem mexe na banca.
  - **Replay** (`services/replay.py`): reprocessa uma regra minuto a minuto nos jogos gravados, só com o que se
    sabia em cada minuto. **Cada variação nova soma 1 no N** (`rule_explorations`).
  - **Próximo, pedido pelo usuário ("dinâmico e adaptável"):** laboratório com treino, validação em jogos novos e
    promoção só do que se confirma.
  - 464 testes no backend.
- **25/11/2026, laboratório adaptativo** (`services/lab.py`, migração 0018; aba no Diário). Pedido pelo usuário;
  protocolo v1 congelado com hash em cada ciclo:
  - **Variações:** grade por regra ativa (pressão ±10 e sinal principal ±1, até 9). Cada variação nova soma 1 no
    N, e a promovida a regra não conta duas vezes.
  - **Treino:** nos jogos anteriores ao ciclo (150+ com odds ao vivo). Seleção: 30+ entradas, lucro médio > 0, as 3
    melhores pelo limite inferior.
  - **Validação:** só em jogos depois do início do ciclo (100 entradas ou 8 semanas).
  - **Aprovação:** teste t unilateral do lucro por entrada, p < 0,05/3.
  - **Promoção:** a aprovada vira a regra "Lab · …".
  - Roda 1×/dia entre 07 e 10 UTC. Replay otimizado: 4 ms por variação por jogo.
  - Em 25/11, 11 de 150 jogos prontos para o primeiro treino.
  - 468 testes no backend.
- **25/11/2026, regras de cartões:**
  - **Mercado:** "Total Cards" (mais/menos cartões) gravado nas odds ao vivo. Aparece em poucos jogos, então muitos
    alertas de cartão ficam sem odd.
  - **Condições:** faltas dos dois times em 10 min e cartões já mostrados (mínimo e máximo).
  - **Liquidação:** amarelos + vermelhos no fim. A casa pode contar o segundo amarelo de outro jeito.
  - **3 regras-modelo de cartões** registradas a pedido do usuário. **N de tentativas: 18.**
  - No laboratório, o sinal principal das regras de cartão é o número de faltas.
  - **25/11, 20:02:** primeiro jogo do protocolo v1 da pressão acompanhado (Atlético-MG × Corinthians).
  - 470 testes no backend.
- **26/11/2026, notebook reiniciado; regras pré-live** (`services/prelive.py`):
  - **Depois do reinício:**
    - o painel ganhou `restart: unless-stopped`;
    - o backup espera o banco subir (o primeiro falhou com "connection refused");
    - o Docker Desktop precisa abrir no login (configuração do usuário);
    - disco C: com 19 GB livres depois da limpeza feita pelo usuário.
  - **Regras pré-live:** avaliadas uma vez por jogo, quando as odds pré-jogo são gravadas (~1 h antes do apito).
    - **condições:** frequências da tabela (+2,5, +1,5, ambos marcam, vitórias em casa e fora), faixa de odd,
      jogos mínimos e vantagem da frequência sobre o mercado sem margem;
    - **mercados:** mais/menos 2,5, mandante, visitante;
    - **preço:** média das casas; chance de referência pela Pinnacle sem margem;
    - **registro:** mesma tabela das regras, com `kind: prelive`; o motor ao vivo, o replay e o laboratório
      ignoram essas regras.
  - **4 regras-modelo pré-live** registradas a pedido do usuário. **N de tentativas: 22.**
  - **Possível depois:** backtest das regras pré-live nos 10 anos de histórico com odds (o Avaliador já tem os
    dados), em vez de esperar jogos novos.
  - 474 testes no backend.
- **26/11/2026, backtest pré-live, Diário detalhado, redesenho e catálogo de regras:**
  - **Backtest pré-live oficial** (`services/prelive_backtest.py`, migração 0019; ~14.900 jogos europeus desde
    2016/17, odd de sexta, CLV contra o fechamento): as 4 regras pré-live foram reprovadas ou ficaram com amostra
    insuficiente, com CLV negativo em todas e acerto igual ao que o mercado já dava.
  - **Diário:** momento do alerta e da decisão ("escanteio aos 83'"), e valor por entrada em reais (só
    exibição).
  - **Redesenho, etapas 0 a 5** (plano de um agente de design):
    - "Parar tudo" sempre visível;
    - cores próprias de mandante e visitante;
    - componentes base, toasts (sonner 2.0.8) e gráficos incrementais;
    - navegação lateral e inferior;
    - Ao vivo em lista e detalhe, com abas e o jogo na URL.
    - **Etapas 6 a 10, concluídas em 26/11/2026:**
      - regras de alerta em tela própria (`/ao-vivo/regras`), com prévia em português;
      - Diário com abas na URL;
      - Painel com Ao vivo agora, entradas recentes e veredito honesto;
      - busca Ctrl+K (cmdk 1.1.1) e placar na aba do navegador;
      - cabeçalho padrão com "Sobre esta tela" em todas as telas;
      - carregamento em esqueleto;
      - abas na URL (`lib/use-url-tab.ts`) em Banca, Sinais, Observação, Avaliação e Dados;
      - apostas em cartões no celular;
      - coluna do jogo fixa nas Frequências;
      - passos do onboarding em faixa no celular;
      - busca no glossário.
- **26/11/2026, Ao vivo detalhado e histórico dos times de copa:**
  - **Ao vivo:** toque no jogador abre o cartão do momento (números, nota, lances com minuto); linha do tempo de
    eventos com ícones; campo em pé no celular.
  - **Histórico dos times de copa** (`services/team_history.py`, migração 0020, tarefa `team_history` a cada 6 h):
    a agenda grava o código de cada time na API-Football; times das próximas 48 h sem 10 jogos em casa ou fora no
    banco recebem os últimos 20 jogos de qualquer competição (`team_games`, gols dos 90 minutos), no máximo uma
    busca por dia, com 1,5 s entre chamadas. A tabela de frequências e o pré-live completam a amostra com eles,
    sem contar o mesmo jogo duas vezes.
  - **Primeira execução:** 17 times, 260 jogos. A amostra dos jogos da Liga Europa das 20:00 UTC passou de 0 para
    8–10 por lado; nenhuma regra pré-live disparou (condições não atingidas, ex.: odd abaixo do mínimo).
  - **Menus Competições, Clubes e Jogadores** (`services/explore.py`, `api/explore.py`, migração 0021), pedidos
    pelo usuário:
    - **Competições:** as 11, com classificação, próximos jogos, resultados e médias da temporada;
    - **Clubes:** forma, frequências em casa e fora, próximos jogos, últimos jogos de todas as competições e elenco
      com fotos;
    - **Jogadores:** busca pelo nome e perfil com os números da temporada por competição; o cartão do jogador no
      Ao vivo leva ao perfil, e a busca Ctrl+K acha clubes.
    - **Custo:** banco grátis; a API-Football só quando a tela abre, com cache em `api_cache` (classificação 3 h,
      elenco 7 dias, jogador 12 h, busca 7 dias). Sem cota, mostra o último cache.
    - **Pendente (decisão do usuário):** times das ligas só de pesquisa (ex.: "Besiktas" da Süper Lig) e os criados
      pelo ao vivo nas copas ("Beşiktaş") são registros separados; juntá-los mexe em dados.
  - **Correções da coleta ao vivo (26/11, noite):**
    - jogo interrompido (INT) ou suspenso (SUSP) continua acompanhado (o do Beşiktaş parou no minuto 39);
    - eventos seguem a lista da fonte: 23 jogos ressincronizados (125 eventos retirados, gols batem com o placar);
      gol que a fonte retira vira "gol anulado" (tipo VAR, não conta como gol) e aparece na linha do tempo;
    - gol contra: a fonte põe o lance do lado do time beneficiado;
    - 11 times de copa duplicados juntados (`scripts/merge_cup_teams.py`, autorizado pelo usuário); o par passa a
      ser procurado também nos países das ligas de pesquisa.
  - **Escanteio nos 10 primeiros minutos** (`services/early_corners.py`, cartão na tela Frequências): coleta da
    odd pré-jogo "Corners. total between 0 and 10m" (quase só Bet365, margem ~7%) e das linhas de escanteios da
    Pinnacle (jogo e 1º tempo); resultado pelas fotos (campo omitido pela fonte = 0; virada do minuto 10 =
    indefinido). Só descrição; nos 23 jogos já gravados, saiu escanteio até os 10' em 10 de 21. Regra de aposta
    precisa de pré-registro.
  - **Pré-registro do escanteio nos 10 minutos registrado pelo usuário em 26/11/2026, 17:55 de Brasília** (código
    `cabf7634`, `services/early_corners_protocol.py`, aba "Escanteio 10'" da Observação). **N de tentativas: 33.**
    - calibração em 100 jogos, sem apostas: fator de ritmo m que iguala a estimativa da Pinnacle à frequência real;
    - teste nos 300 jogos seguintes: 1 unidade no lado em que a estimativa difere da casa sem margem em 5+ pontos;
    - aprovação: lucro médio > 0, teste t unilateral p < 0,05, 100+ apostas; prazo 31/05/2027; sem CLV.
  - **Pré-registro da pressão contra a odd ao vivo registrado pelo usuário em 26/11/2026, 18:33 de Brasília** (código
    `e4d1483c`, `services/pressure_odds_protocol.py`, aba Pressão da Observação). **N de tentativas: 34.** regra congelada (pressão 50+ por 5 min, minutos
    15–85, uma entrada por jogo, próximo gol do time que pressiona à odd ao vivo do minuto) rodada pelo replay nos
    jogos depois do registro; 300 entradas com odd; lucro médio > 0 com p < 0,05; não é independente da pressão v2.
  - **Regras não disparam sem preço** (pedido do usuário): sem odd do mercado-alvo (casa travou, foto velha ou
    mercado inexistente no jogo), a regra espera o minuto seguinte, ao vivo e no replay. Antes, 11 de 61 entradas do
    Diário não tinham odd (quase todas das regras de escanteio limite). As antigas ficam no histórico.
  - **Diário em 26/11:** 39 entradas decididas em 16 regras, acerto 41% contra 56% do mercado sem margem, −13,6
    unidades. Amostra pequena demais; ajustes de valor (variações, +N) e desligamento por 100 entradas ficam para
    quando houver dados.
  - **Incidente às 18:39 de Brasília:** o campo do mercado no alerta tinha 16 caracteres e `corners_asian_next`
    não cabia; a regra tentava gravar a cada minuto e derrubava o resto do ciclo do coletor (alertas dos outros jogos
    e o registro da coleta; as fotos já estavam gravadas). Corrigido: campo com 32 (migração 0023), teste de que todo
    mercado cabe, e `alerts.evaluate_safely` isola a avaliação por jogo. Também a migração 0022 entrou depois do código
    e o quadro ao vivo deu erro por alguns minutos (aplicar migração antes de salvar o modelo!).
  - **Aviso de vencimento da API-Football** (tarefa `plan_status`, 1×/dia, `/status` sem cota; migração 0022): o
    Painel avisa a partir de 14 dias antes do fim da assinatura (25/12/2026) ou se o plano voltar ao grátis.
  - 505 testes no backend.
  - **Catálogo de regras** a partir de pesquisa pública sobre CornerPro, InPlayGuru, Bet Angel, FootyStats e a
    comunidade de traders. **Nenhum publica desempenho verificável.**
    - **Mercados limite:** total do momento + 0,5, pelas escadas de linhas (gols e escanteios, jogo e 1º tempo).
    - **Outros mercados:** cantos asiáticos (total + 1) e corrida aos N escanteios.
    - **10 regras do catálogo:** janela curta, 3+ condições e uma entrada por jogo.
    - **Modelos amplos de escanteio desligados.**
    - **N de tentativas: 32.**
    - **Escanteio pré-live nos 10 primeiros minutos:** precisa de odd pré-jogo desse mercado e do histórico de
      escanteios por período, que ainda não temos.
  - 480 testes no backend.
- **27/11/2026, regras desligadas, cartões como a casa conta, histórico da API-Football e duplicados:**
  - **Diário (72 entradas decididas, 20 jogos):** acerto 47% contra 53% do mercado, ROI −19%. Nenhuma regra mostra
    vantagem; o que se vê é a margem (~8% nas odds ao vivo).
  - **Cartões:** a casa conta amarelo 1 e vermelho 2 (segundo amarelo = 3). A liquidação agora segue essa conta,
    pelos eventos. Mesmo assim, as 23 entradas de cartão ficaram em 30% de acerto contra 49% previstos.
  - **Todas as 19 regras desativadas por decisão do usuário** ("gerar por gerar não vai ter consistência"): seguem
    registradas e no N. Os protocolos (pressão v2, pressão contra a odd, escanteio 10') continuam.
  - **Próximo, pedido do usuário:** regra só com critério, histórico, vários fatores e valor. Cartões primeiro
    (time, confronto, confronto direto, árbitro, faltas no jogo), depois escanteios e gols, ao vivo e pré-live:
    estimativa própria contra o mercado sem margem, com pré-registro por família.
  - **Histórico da API-Football** (`services/api_football_history.py`, `scripts/import_api_football_history.py`):
    árbitro de 12 ligas e estatísticas e cartões do Brasileirão 2012–2026 (estatísticas só desde 2015). 443
    requisições no total; cache em `data/raw/api_football` (gzip, 16 MB): rodar de novo não gasta nada. Para antes
    de deixar a cota abaixo de 2.500 (o ao vivo gasta ~650 num dia de Champions). Só preenche campos vazios.
  - **Duplicados:** nasciam porque o coletor reconhecia times só pelo nome. Agora usa primeiro o código da API
    (gravado pelo importador ao parear os jogos por data e placar) e grava o código nos times novos.
    `scripts/find_duplicate_teams.py` acha duplicados pela prova dos jogos; 3 juntados (Atletico Goianiense,
    Sheffield Utd, Stoke City).
  - 514 testes no backend.
- **27/11/2026, modelos de contagem e tela Linhas:**
  - **Molde de contagem** (`forecasting/counts.py`): média da liga, times a favor e contra, estilo feito e sofrido,
    árbitro (se o mercado usa) e confronto direto, só com jogos anteriores; regressão de Poisson e binomial negativa.
    Cada mercado é uma configuração em `services/lines.py` (`MARKETS`).
  - **Cartões** (conta da casa: amarelo 1, vermelho 2; sem cartão de técnico): ~3% melhor que a média da liga em
    48.657 jogos fora da amostra (2019–2026), bem calibrado; o árbitro é o fator mais forte. **Escanteios** (estilo =
    chutes): ~1,1% (Europa) e 1,5% (Brasileirão), bem calibrado. `scripts/evaluate_count_model.py --market ...`.
    Nenhum dos dois provou valor contra a odd (exige pré-registro, soma no N).
  - **Árbitros:** nomes unificados (sem acento; forma curta vale pelo nome completo da mesma liga). A agenda grava o
    árbitro quando a API-Football anuncia.
  - **Linhas da casa pré-jogo** (cartões e escanteios, por casa) gravadas na mesma requisição de odds, desde 27/11.
  - **Tela Linhas** (`/linhas?m=cards|corners&id=`): projeção, odd justa do modelo, linha de valor (folga de +5 pts
    e odd 1,40–5,00), escada modelo × casa, gráfico com L5/L10/L20/temporada/confronto direto, médias dos times,
    árbitro e explicação dos fatores; responsiva. Tarefa `line_projections` a cada 6 h (migrações 0024–0025).
  - **Pedido do usuário:** cada mercado vira um agente especialista com dados, modelo, odd justa e prova
    pré-registrada; regras dinâmicas só por re-treino e validação em jogos novos. Próximos candidatos: chutes no 1º
    tempo (verificar histórico por tempo) e uma tela "Odds de valor".
  - 523 testes no backend.
- **27/11/2026, Odds de valor e odds antecipadas:**
  - **Tela Odds de valor** (`/odds-de-valor`): cartões e escanteios de todos os jogos com preço, os dois lados de
    cada linha, odd justa do modelo contra a casa sem margem; "valor" só acima de +5 pts com odd 1,40–5,00.
  - **Odds antecipadas** (tarefa `early_odds`, a cada 3 h): jogos das próximas 48 h, fonte `api_football_early`
    (a foto de 1 h antes, usada pelos protocolos e pelo modelo ao vivo, fica intocada); agenda de 3 dias; para no
    piso de 2.500 da cota. Primeira rodada: 34 jogos, todos com odds.
  - **Primeira leitura (não é achado):** 32 entradas "com valor", todas em cartões, com diferenças de até 14 pts
    contra a Pinnacle, nos dois sentidos. Diferença grande contra a casa mais afiada sugere erro do modelo ou
    critério de contagem diferente, não presente; o teste de valor precisa de pré-registro e jogos novos.
  - 526 testes no backend.
- **27/11/2026, pré-registro do valor dos cartões e chutes no gol:**
  - **Registrado pelo usuário em 27/11/2026, 16:39 de Brasília** (código `712fe3fc`, `services/line_value_protocol.py`,
    aba "Valor dos cartões" da Observação). **N de tentativas: 35.** Só Pinnacle; uma entrada por jogo (maior
    diferença com +5 pts e odd 1,40–5,00), decisão congelada na foto antecipada até 70 min antes (tarefa
    `line_value`, a cada 15 min, sem requisição); liquidação pela conta da casa; CLV contra a foto de 1 h antes;
    300 entradas; aprovação: lucro médio > 0 (p < 0,05) e CLV médio > 0; prazo 31/05/2027. Escanteios só descritivos.
  - **Chutes no 1º tempo descartados por agora:** a API-Football só tem estatística por tempo desde 2024/25 e não
    tem mercado desse tipo nas odds. **Chutes no gol no jogo** entram como 3º mercado da tela Linhas (preço
    "Total ShotOnGoal", quase só Bet365): 2,9% melhor que a média da liga na Europa e 1,8% no Brasileirão, bem
    calibrado. Sem pré-registro ainda.
  - 531 testes no backend.
- **27/11/2026, pré-registro dos chutes no gol e copas nas Linhas:**
  - **Registrado pelo usuário em 27/11/2026** (`line_value_shots_on_v1`, aba "Valor das linhas" da Observação):
    mesma regra do valor dos cartões, contra a Bet365 (única casa com o mercado na fonte); resultado pelos chutes no
    gol da última foto da API-Football. **N de tentativas: 36.** Os dois protocolos usam o mesmo código
    (`line_value_protocol.Spec`); o dos cartões segue com o código `712fe3fc`.
  - **Ao vivo:** desde 25/11 só 31 jogos encerrados com odds ao vivo (25 de copa) e 20 com linha de cartões ao vivo
    (18 da Liga Europa): pouco para um modelo de cartões ao vivo. Revisitar depois de algumas rodadas.
  - **Copas nas Linhas:** jogo de competição sem histórico próprio usa como média a das ligas nacionais dos dois
    times (`counts.build_rows`, `Row.league_from`); time sem liga conhecida fica de fora. 82 de 82 jogos da semana
    projetados (antes 79).
- **27/11/2026, revisão do modelo de escanteios** (`scripts/explore_corners_model.py`, walk-forward 2019–2026,
  48.656 jogos fora da amostra; construção do modelo, sem teste de valor):
  - **Total de escanteios no teto:** médias por mando e mercado (força relativa e chance de mais de 2,5 gols, odd
    de pré-fechamento sem margem) levam o ganho sobre a média da liga de 1,1% para só 1,3%. O total fica como está.
  - **Escanteios de cada time são bem mais previsíveis:** mandante 5,8% (times e mando) e 8,4% com o mercado;
    visitante 5,5% e 7,9%. A força relativa pesa muito aqui. A API-Football tem os mercados (escanteios do
    mandante e do visitante, handicap asiático de escanteios, "quem tem mais escanteios"; 5–6 casas).
  - **Próximo, se o usuário aprovar:** modelo por time (λ do mandante e do visitante) nas Linhas, com os mercados
    por time e o handicap (diferença de duas Poisson). A força relativa vem do próprio mercado, então valor contra a
    casa continua improvável e exige pré-registro.
- **27/11/2026, escanteios por time nas Linhas** (`forecasting/team_counts.py`, `scripts/evaluate_team_corners.py`):
  um modelo por lado (média de mando da liga, time a favor, adversário contra, chutes, médias por mando, força
  relativa e jogo aberto pelo mercado sem margem: pré-fechamento da média das casas no histórico, odds antecipadas
  nos jogos futuros). Walk-forward 2019–2026: mandante 8,7% e visitante 8,0% melhor que a média de mando, bem
  calibrado. Mercados "Escanteios do mandante/visitante" nas Linhas e Odds de valor, com o preço "Home/Away
  Corners Over/Under" por casa. A força relativa vem do próprio mercado: valor contra a casa exige pré-registro.
  Projeção lê o histórico uma vez, como tuplas leves (pico de 554 → 427 MB; o coletor tem 768 MB).
  Handicap asiático e "quem tem mais escanteios" (diferença das duas contagens) ficam para depois. 537 testes.
- **27/11/2026, protocolos de valor das linhas registrados pelo usuário** (aba "Valor das linhas" da Observação,
  `services/line_value_protocol.py`, tarefa `line_value` a cada 15 min, sem requisição):
  - cartões contra a Pinnacle: 16:39 de Brasília, código `712fe3fc`;
  - chutes no gol contra a Bet365: 17:30, código `7a82b108`;
  - escanteios por time contra a Pinnacle (uma entrada por jogo somando os dois times): 20:14, código `570135ac`.
  - **N de tentativas: 37.** Primeiras entradas: Fluminense × Cruzeiro (cartões mais 4,5 a 2,05; chutes no gol
    mais 9,5 a 1,83) e Vila Nova × Atlético GO (chutes no gol menos 9,5 a 2,00).
  - **Lição:** depois de mudar o leitor de odds, reiniciar o coletor antes da coleta seguinte (a rodada das 18:25 de
    27/11 saiu sem os escanteios por time e foi refeita à mão, 50 requisições).
- **28/11/2026, todos os mercados e Diário pré-live** (`docs/fase-9-observacao.md`, seção 18; migração 0026):
  - **Mercados novos:** cartões e gols por time, e da matriz dos dois times (`services/grid_lines.py`) handicap
    asiático, 1x2, dupla chance, ambos marcam e mais/menos de gols, handicap e 1x2 de escanteios, handicap de cartões.
    Fator de dependência σ escolhido em 2019–2021 e avaliado em 2022–2026: escanteios bem calibrados (handicap 6,7%
    melhor que a média de mando), gols bons (10,4%), cartões por time fracos e descalibrados.
  - **Diário pré-live** (`/diario-pre`, tarefa a cada 15 min): o candidato de valor de cada mercado vira entrada
    simulada de 1 unidade, congelada até 70 min antes; descritiva, fora da banca e do N. Mercados em estudo e em
    calibração (gols mais/menos, cartões por time, handicap de cartões) ficam de fora.
  - **Liquidação dos estudos corrigida:** `settle` alterava o JSON no lugar e não gravava (teste em outra sessão).
  - Projeção com pico de 352 MB. 553 testes no backend. Permissões locais do Claude em `.claude/settings.local.json`.
  - **Correção na mesma manhã:** o σ negativo de gols e cartões estragava os totais; voltou a 0 (totais e cartões por
    time batem com a realidade). Gols mais/menos e cartões por time voltaram ao diário; só o handicap de cartões segue
    em calibração. **Calibração contínua** (`services/calibration.py`, migração 0027): registro de previsões em todas
    as linhas, liquidação e correção diária por mercado com 300+ previsões (só jogos passados). 555 testes.
  - **Resultado por entrada nos estudos** (decisão do usuário, 28/11/2026): cada entrada de estudo mostra o
    ganhou/perdeu ao liquidar; o total (lucro, acerto, p) segue guardado até a regra de parada. Desvio anotado no
    registro de cada estudo (`deviations`); o tamanho fixo de 300 não muda.
- **28/11/2026, pré-registro do CLV 24 a 48 h antes** (`services/clv_protocol.py`; `docs/fase-9-observacao.md`, seção
  19): registrado às 14:33 de Brasília (código `eeb7e19a`), com autorização do usuário. Só Pinnacle, todos os mercados
  menos os em calibração, decisão na foto antecipada entre 48 e 24 h antes; CLV contra a Pinnacle sem margem de 1 h
  antes; aprovação com CLV médio > 0 (p < 0,05) em 300 entradas com fechamento. **N de tentativas: 38.** Também:
  entradas do diário e dos estudos aparecem "decididas ao vivo" quando o resultado já está garantido (o apito final
  confere de novo), e a liquidação usa a foto final do ao vivo. 561 testes.
- **28/11/2026, modelo de gols por time testado no histórico** (`forecasting/team_goals.py`, `trials/modelo_4_gols_por_time.json`;
  `docs/fase-9-observacao.md`, seção 21): **reprovado** (1.491 apostas, CLV −5,2%, ROI −6,7%, banca quebrada; pior que o
  mercado em 1X2 e mais/menos). Candidatos de gols e resultado do diário e das múltiplas ficam "sem valor provado".
  **N de tentativas: 39.** Decisões do usuário no mesmo dia: bancas fictícias por estratégia com ranking (estudos com o
  saldo à mostra, anotado como desvio; tamanho fixo e critério inalterados) e redesenho da navegação pelos agentes de UX
  e arquitetura (`domain/markets.py` é a fonte única de famílias e tipos de entrada).
- **28/11/2026, especialistas de modelagem e casa lenta** (`docs/fase-9-observacao.md`, seção 23): ao vivo sem valor
  ainda (e o Poisson ao vivo tem viés: ritmo de gols uniforme); pré-live: forma, confronto, descanso e tabela não
  acrescentam ao fechamento. **Estratégia 4 (casa lenta contra a Pinnacle)**, nas temporadas reservadas: CLV +1,77%
  contra o fechamento da Pinnacle (p < 10⁻⁷), ROI +5,6% (IC −7% a +19%), reprovada só no Sharpe deflacionado. Estudo
  daqui para frente em todos os mercados registrado às 17:02 (`slow_book_pinnacle_v1`, código `37198ce4`).
  **N de tentativas: 41.** Bancas por estratégia e ranking em `/ranking` (temporadas; zerar não apaga nada).
- **28/11/2026, Máquina do tempo pré-jogo** (`/maquina-do-tempo`; `docs/fase-9-observacao.md`, seção 25; migração
  0032): estratégia por condições (preço, forma, gols, descanso, tabela, confronto) explorada em 2016/17–2022/23 (cada
  configuração nova soma 1 no N; exploração nunca é aprovada) e validada uma única vez em 2023/24–2025/26. Ranking das
  explorações pelo CLV e das validadas. Versão ao vivo depois de ~150 jogos novos. 586 testes no backend.
- **29/11/2026, eventos históricos e modelo ao vivo v2** (`docs/fase-9-observacao.md`, seção 26; migração 0033):
  gols, cartões, substituições e VAR de 66.266 jogos de 16 ligas (956 mil eventos, 3.130 requisições do Pro), em
  `match_events_history`, separado do ao vivo. Sem estatística minuto a minuto (só nas fotos desde 25/11). Modelo ao
  vivo v2 (`forecasting/live_goals.py`): ritmo por faixa de minuto, placar e expulsões, ajustado até 2022/23; em
  20.792 jogos de 2023/24 em diante erra ~1,1% menos que o v1 (resultado, mais de 2,5 e próximo gol; ~3% aos 85').
  Telas no v2; protocolos seguem no v1 congelado. É a base para testar pressão e chutes.
- **29/11/2026, Máquina do tempo ao vivo, "acima da folga" e Estratégia 5** (`docs/fase-9-observacao.md`, seções
  27–28; migração 0034): aba Ao vivo da Máquina do tempo (regra minuto a minuto explorada no replay dos 66 jogos
  gravados, +1 no N por configuração nova; validação congelada em jogos novos até 100 entradas). Rótulo "acima da
  folga" em cor neutra no lugar de "valor". **Estratégia 5 (escalação confirmada) reprovada:** o time com 2+
  desfalques a menos venceu 39,9% contra 40,6% previstos pelo fechamento da Pinnacle (907 entradas, CLV −6,6%); o
  fechamento já embute a escalação. **N de tentativas: 42.** 588 testes no backend.
- **29/11/2026, pré-registro "quando o gol tende a sair"** (`docs/fase-9-observacao.md`, seção 29; código `0b11eba3`,
  09:13 de Brasília): pressão, chutes no gol, chutes, xG e escanteios dos últimos 10 min contra a base do modelo ao
  vivo v2 (congelada), para o gol de cada time nos 10 min seguintes; logística ajustada uma vez em 150 jogos, teste em
  300 jogos novos (log loss pareado por jogo, p < 0,05). **N de tentativas: 43.** 591 testes no backend.
- **30/11/2026, análise das primeiras entradas e calibração v2** (`docs/fase-9-observacao.md`, seção 30; migração
  0035):
  - **Diário pré-live (127 entradas):** acerto 55% contra 51% da casa e 60% do modelo; ROI +7,8% ± 8,6%; CLV +0,2%.
    Diferenças de 12–20 pts acertaram 28% (65% previstos): o modelo exagera a vantagem.
  - **Viés do "menos gols":** acima da linha 2,25, o modelo de gols dá ao "mais" 1,3–3 pts menos que a casa (cauda
    fina: duas Poisson sem a incerteza da média), então os candidatos caem quase todos no "menos".
  - **Calibração v2:** chance = σ(logit(casa) + c + b · (logit(modelo) − logit(casa))); b por mercado (300+ previsões)
    ou por família. Primeira medição: gols 0,00, cartões 0,45, escanteios 0,91. A v1 segue no estudo de CLV 24–48 h.
  - **Diário:** sem mercados de gols (modelo reprovado), uma entrada por família por jogo, resumo por referência
    (Pinnacle × casa comum). **Múltiplas:** só escanteios.
  - Liquidação do handicap de escanteios conferida (46 jogos, sem divergência).
- **30/11/2026, Modelo 5 (gols por time com dispersão) reprovado** (`docs/fase-9-observacao.md`, seção 31): 1.237
  apostas, ROI −8,1%, CLV −4,9%, banca quebrada. A dispersão estimada foi α = 0 e o log loss do mais/menos ficou igual
  ao do Modelo 4: o viés do "menos" não vem da cauda, e sim de médias que variam menos que as do mercado. Gols
  continuam fora do diário e das múltiplas. **N de tentativas: 44.**
- **30/11/2026, repositório remoto:** GitHub privado `HepsonM/intellisports` (branch `main`), criado pelo usuário;
  backup do código. Banco e `backend/data/` ficam fora do Git (cópias diárias em `./backups`; nuvem pendente).
- **30/11/2026, saúde da coleta e prazos dos estudos** (`services/health.py`, migração 0036; `docs/fase-9-observacao.md`,
  seção 32): tarefa `health` a cada 10 min.
  - **Avisos no sininho:** tarefa com 2 falhas seguidas, tarefa atrasada, jogo ao vivo sem foto há 10+ min e cota
    abaixo de 10%. Faixa no Início, que também mostra o coletor parado.
  - **Prazos:** andamento diário de cada estudo (`study_progress`), ritmo recente e data prevista em Estudos.
    Primeira leitura: pressão v2 ~10/12; os estudos de 300 entradas entre 18/12 e 12/01; todos dentro do prazo.
  - 601 testes no backend.
- **30/11/2026, menu simplificado** (pedido do usuário; `docs/fase-9-observacao.md`, seção 33): 5 seções (Hoje, Ao
  vivo, Resultados, Estudos, Futebol) com abas no topo; Ajuda e Sistema em ícones no cabeçalho. Anotações de cada
  jogo agrupadas (Diário, Múltipla, Estudos recolhidos, com o nome do estudo), nome dos times no lugar de
  mandante e visitante, e aviso fixo de que nada é recomendação. Nenhum endereço de tela mudou.
- **30/11/2026, coletor travado em 29/11 e vigia** (`workers/live.py`; `docs/fase-9-observacao.md`, seção 34): sem
  fotos das 12:44 às 15:18 de Brasília de 29/11 (provável espera por bloqueio do banco durante a importação dos
  eventos). Sete jogos perderam o fim, e a tela Ao vivo abria um jogo de ontem. Agora há limite de 2 min para
  bloqueio, um vigia que reinicia o coletor quando uma volta passa de 20 min, aviso "Coleta parada desde …" ao
  reiniciar e encerramento automático de acompanhamentos esquecidos. 604 testes no backend.
- **30/11/2026, tela Hoje redesenhada** (`docs/fase-9-observacao.md`, seção 35; análise de UX e de produto, opção B
  do usuário): jogos por campeonato ou por horário, abas de situação, busca, encerrados visíveis. Leitura de cada jogo
  só com probabilidades (mercado sem margem antes, modelo v2 ao vivo, chance que o mercado dava ao resultado no fim) e
  frase de pressão no lugar dos números. Anotações recolhidas por jogo. Faixa única de honestidade e banca; veredito
  movido para Estudos. 606 testes no backend.
- **30/11/2026, tela Ao vivo redesenhada** (`docs/fase-9-observacao.md`, seção 36; opção A do usuário): largura toda,
  lista na língua da Hoje (chances e frase de pressão), painel com a chance agora no topo e 3 abas (Resumo,
  Estatísticas, Escalação). Saíram "Domínio", selos, alertas e "Mais pressão agora". As odds ao vivo da casa saíram do
  Ao vivo: só na página do jogo, depois do apito.
- **30/11/2026, Resultados redesenhado e estudos de volta à regra registrada** (`docs/fase-9-observacao.md`, seção
  37; opção A do usuário):
  - **Estudos:** o saldo deles saiu do ranking (o desvio de 28/11 à tarde revelava o total, que só abre na regra de
    parada). Ficam em Estudos só com o andamento.
  - **Resultados em 3 abas:**
    - Resumo: cartões do Diário e das Múltiplas por família, sem posição nem ordem por saldo, com veredito, acerto
      contra o esperado pela casa, unidades com faixa e amostra até 300, e detalhe por estratégia;
    - Anotações;
    - Banca e palpites.
  - `/ranking` redireciona para o Resumo; a calibração foi para Estudos.
- **30/11/2026, Estudos redesenhado e resultado por entrada lacrado** (`docs/fase-9-observacao.md`, seção 38; opção A
  do usuário):
  - **Lacre:** o ganhou/perdeu de cada entrada de estudo também fica lacrado até a regra de parada, porque a decisão
    de 28/11 deixava somar o total.
  - **Três abas:**
    - Em teste: pergunta em leigo, andamento, data da resposta, como será julgado e situação;
    - Já testados: veredito e lição de cada teste;
    - Explorar o passado.
  - **"Já testamos N ideias"**, com a explicação e de onde vem o número.
  - **Máquina do tempo:** sem ranking; custo visível; temporadas reservadas valem como prova só 3 vezes, contando a
    Estratégia 4.
- **01/12/2026, mercado de jogadores (props) e Futebol redesenhado** (`docs/fase-9-observacao.md`, seção 39; migração
  0037):
  - **Dados:** `player_match_stats` com 60.089 jogos e 1,78 milhão de linhas, do cache e sem cota; tarefa
    `player_stats` a cada 6 h (20 jogos por requisição).
  - **Modelo** (`forecasting/player_props.py`): minutos como mistura, ritmo por 90 encolhido para a posição,
    adversário e mando. Fora da amostra, desde jul/2024 e antes da escalação, erra 4–21% menos que a média da posição
    em chutes, chutes no gol, faltas, desarmes e defesas, e é bem calibrado; nos eventos raros (cartão, gol,
    assistência) exagera as chances altas.
  - **Telas:** perfil com forma e projeção, props do jogo, comparar.
  - **Odds de props existem na API-Football** (Bet365) e ainda não são gravadas. Valor contra a casa exige
    pré-registro.
  - **Futebol:** "Jogos da semana" no lugar de Mercados; saíram "Diferenças" e as prévias de múltiplas.
  - 611 testes no backend.
- **01/12/2026, pré-registro dos chutes do jogador contra a Bet365** (`docs/fase-9-observacao.md`, seção 40):
  - **Regras da casa:** jogador que não começa = devolvida; "Sub On Play On" soma os chutes de quem entra no lugar.
    Modelo pela vaga com titular confirmado (`project_slot`) calibrado no histórico; diferença contra a odd crua caiu
    de ~30 para ~15 pts (margem de um mercado só com o lado "sim").
  - **Coleta perto do apito** (`live_feed.poll_props`): escalação a partir de 50 min antes, foto de odds com a
    escalação (`api_football_lineup`) e de fechamento ~5 min antes (`api_football_close`); ~3 requisições por jogo.
  - **Registrado pelo usuário às 10:39 de Brasília** (`player_shots_value_v1`, código `d56fe664`): só titulares,
    valor esperado ≥ 10%, odd 1,40–5,00, uma entrada por jogo, liquidação pela vaga, CLV contra a foto de ~5 min;
    300 entradas; prazo 31/05/2027. **N de tentativas: 45.** 617 testes no backend.
  - **Primeiro jogo real (Coventry × Ipswich):** escalação, odds e fechamento gravados, sem entrada; pareamento de
    nomes com a Bet365 corrigido (nome de uma palavra, sobrenome composto, prenome diferente).
  - **Aba Jogadores do jogo:** escalação confirmada e quadro "Pela vaga × Bet365" só depois do apito.
- **01/12/2026, tela Jogadores redesenhada** (`docs/fase-9-observacao.md`, seção 41; opção B do usuário; migração
  0038): abas **Jogos** (um dia por vez, por campeonato e jogo, times lado a lado, ordem por escalação, forma dos
  últimos 10 e acerto da linha; projeções pré-calculadas pela tarefa `player_projections` a cada 3 h), **Explorar**
  (as 20 competições do banco, filtros e acerto da linha; substitui o Comparar) e **Buscar** (banco local, API só no
  botão). Saíram os destaques e líderes do ao vivo. Também: gzip na API e sublinhado da aba ativa em todas as telas.
  622 testes no backend.
  - **Ajustes pedidos pelo usuário:** uma tabela por jogo (times juntos, ordem pelo esperado, todas as linhas), a mesma
    na página do jogo; aba Jogos em passos (dia → competição → jogo → estatística) com o quadro "Quem o modelo mais
    espera" (maiores esperados do dia, titulares prováveis, sem odd, não é sugestão).
- **02/12/2026, escalação ✓/✗ em todos os jogos e Competições redesenhada** (`docs/fase-9-observacao.md`, seção 42):
  - Escalação de todos os jogos acompanhados (odds de props só no estudo), coluna Escalação ordenável e filtrável.
  - Competições em passos (opção B): comparador de ligas, Tabela (geral, casa, fora, "Ainda disputa"), Rodadas, Times em
    números e Árbitros, tudo do banco. 630 testes no backend.
- **02/12/2026, Clubes redesenhado** (`docs/fase-9-observacao.md`, seção 43; opção B; migração 0039): lista em passos
  (um clube uma vez só), Visão geral, Números contra a média da liga, Jogos, Padrões (por minuto, primeiro gol, viradas,
  tempos, terços da tabela) e Elenco pelo banco. "Ainda disputa" na página do jogo e no agente de notícias.
- **03/12/2026, Jogos da semana redesenhado** (`docs/fase-9-observacao.md`, seção 44; opção B): prévia em passos (dia,
  competição) com o esperado contra a liga, árbitro, descanso, disputa, escalação e "saiu em X de 10", sem odds. A lista
  e o Pré-jogo passaram a usar a calibração v2 (antes mostravam diferenças exageradas, ex.: +28 pts em cartões).
- **03/12/2026, Notícias redesenhada** (`docs/fase-9-observacao.md`, seção 45; opção B; migração 0040): desfalques pela
  API-Football (`/injuries`, 20 jogos por requisição, a cada 6 h), titular habitual fora, rodada em passos e painel por
  jogo (também na página do jogo), selo "fora/dúvida" nas tabelas de jogadores. Custo do Claude em Sistema; Notícias no
  Sonnet 5.5. CI verde de novo. 641 testes no backend.
- **03/12/2026, Hoje redesenhada** (`docs/fase-9-observacao.md`, seção 46; proposta conjunta dos analistas):
  "Decisões do sistema hoje" (próxima decisão com horário pelas regras fixas, registradas por origem, "atrasada" quando
  a escalação não sai), jogos em Agora / Mais tarde / Encerrados com chance, escalação ✓, fora/dúvida, disputa e
  registros, e "Ontem" só com Diário e Múltiplas. Jogos da semana começa em amanhã. 643 testes no backend.
- **03–04/12/2026, Ao vivo redesenhado e buracos na coleta** (`docs/fase-9-observacao.md`, seção 47; opção B): em 03/12
  a bateria do notebook acabou às 17:12 e Tottenham × Fulham ficou sem fotos de 14' a 88' (manter na tomada em dia de
  jogo). Buracos de 4+ min com a bola rolando são marcados na lista, no placar, nos gráficos (cinza "sem dados") e nos
  períodos, sem mexer no índice dos protocolos. Lista em Agora / Mais tarde / Encerrados hoje com chance, frase dos
  últimos 10 min e coleta; ficha com chance agora × mercado antes, últimos 10 min, momentos-chave e "Este jogo nos
  estudos" (só participação, resultados lacrados). 645 testes no backend.
- **04–05/12/2026, escanteio do 1º tempo** (`docs/fase-9-observacao.md`, seção 48): versão de 1º tempo da regra de
  escanteios recentes (20'–40', mais um escanteio até o intervalo) disparou 1 vez em 117 jogos e foi desligada; sem a
  condição de pressão, 11 disparos no replay (não é achado). Regra 26 ("2 escanteios em 10 min") ativa, com critério
  registrado: 100 entradas, lucro médio > 0 com p < 0,05, prazo 31/05/2027. **N de tentativas: 50.**
  **Correção em 05/12:** sem time em foco, as condições dos últimos 10 min eram ignoradas (a regra 26 disparava em
  qualquer jogo) e a escada de escanteios devolvia o "exatamente N" em vez de perder. Das 6 entradas de 05/12, só 3
  cumpriam a condição. 647 testes no backend.
- **05/12/2026, CLV 24 a 48 h antes reprovado** (`docs/fase-9-observacao.md`, seção 49): 300 entradas com fechamento;
  CLV médio −5,0% contra a Pinnacle sem margem de 1 h antes (p = 1,0), −0,5% contra a odd crua; ROI −20,7%. A linha não
  anda na direção que o modelo aponta.
- **06/12/2026, regras do "funil" do usuário** (`docs/fase-9-observacao.md`, seção 50): medições descritivas mostram
  que a odd de jogador não derrete perto do apito e que o preço antecipado quase não difere do de 1 h antes (menos que
  a margem). Motor de regras com asiático de escanteios do 1º tempo (`corners_asian_ht`), cenários de placar
  (`scenarios`) e acumulados do jogo (chutes no gol, posse). **5 regras do usuário registradas e ativas** (27 a 31:
  gol 1º tempo 25'–32', canto limite 32'–38', asiático 1º tempo 38'–42', asiático 2º tempo 80'–85', gol limite FT
  65'–70'), com funil de pressão 50+ (no lugar dos ataques perigosos), 60%+ de posse e 4+ chutes no gol; critério de
  100 entradas, prazo 31/05/2027. No mesmo dia, desligadas e trocadas pela versão solta (32 a 36: 55%+ de posse e 2+
  chutes no gol no jogo, sem a pressão), porque a estrita quase não disparava. **N de tentativas: 60.**
  **APPM próprio** (sem fonte grátis de ataques perigosos, conferido na API-Football Pro e na Sportmonks grátis):
  (chutes de dentro da área + chutes no gol + escanteios) ÷ minutos, no jogo e nos últimos 10 min; no Ao vivo e
  como condição das regras. 652 testes no backend. Reiniciar o coletor antes de registrar regras com campos
  novos.
  **Exploração do APPM próprio** (Máquina do tempo ao vivo, 155 jogos, cortes 0/0,4/0,6/0,8 nos últimos 10 min,
  próximo gol e próximo escanteio do time): APPM alto acerta mais o próximo gol (40% → 46%), mas a odd ao vivo já
  embute isso (mercado 42,5% → 46,3%); escanteio não melhora. ROI de −4% a −23% em todos. **N de tentativas: 68.**
- **07/12/2026, ciclo do laboratório:** às 04:00 de Brasília o laboratório gerou 23 variações das regras ativas (26 e
  32 a 36; pressão ±10 e sinal principal ±1), cada uma +1 no N, como previsto no desenho dele. **N de tentativas: 91**
  (testes 10, regras 36, estudos 11, variações 34; `trials.trial_breakdown`).
- **08/12/2026, Estratégia 6: casa lenta nos mercados de gols** (`docs/fase-9-observacao.md`, seção 51; parecer de um
  especialista: nenhum modelo novo de gols ou resultado agora). Regra da Estratégia 4 em mais/menos 2,5 e handicap
  asiático. Exploração 2016/17–2022/23: 163 apostas, CLV Pinnacle +5,0%. Reserva 2023/24–2025/26: 98 apostas, CLV
  Pinnacle +3,9%, mas −3,4% contra a Betfair e −2,5% contra a média; ROI +2,9% dentro do ruído. **Inconclusivo**
  (menos de 300 apostas). Temporadas reservadas usadas 2 de 3 vezes. **N de tentativas: 93.** Backtests de 15 ligas
  em mais/menos e handicap precisam de mais memória que os 768 MB do `api-dev` (subir com `docker update` só durante a
  execução).
- **08/12/2026, teto da calibração v2** (`docs/fase-9-observacao.md`, seção 52; decisão do usuário): o handicap de
  cartões saiu da calibração com b = 1,5 e o Diário pré-live ganhou 8 entradas com diferenças de até 24 pontos contra a
  Pinnacle. Agora b ≤ 1 (`calibration.SLOPE_RANGE`): a calibração só encolhe a diferença do modelo. 653 testes.
- **08/12/2026, odd mínima nas regras ao vivo** (seção 53; pedido do usuário): campo `min_odd` (abaixo dela a regra
  espera a odd subir dentro da janela, ao vivo e no replay). Regras 26 e 32–36 desligadas e registradas de novo com odd
  mínima 1,50 (37–42), mesmo critério. **N de tentativas: 100.** 654 testes.
- **09/12/2026, revisão das estratégias** (`docs/fase-9-observacao.md`, seção 54; migração 0041; pedido do usuário):
  corte automático do Diário, das Múltiplas e das regras ao vivo com 100+ entradas e acerto abaixo da casa (p < 0,05)
  no vermelho; revisão semanal dos "analistas" (margem × acerto, recortes, metades) com propostas por regras fixas e
  texto do Claude que só explica; aprovar vira regra nova (+1 no N) ou ajuste da família que só aperta. Tela
  Resultados → Revisão. Primeira revisão: o vermelho do Diário de escanteios é a margem. 663 testes no backend.
- **09/12/2026, cartões de nomes com ø, æ, ß, ł, ı:** o filtro de cartão de técnico comparava nomes pelo NFKD, que
  não decompõe essas letras, e descartava o cartão do jogador (Bjørtuft, Ødegaard, Højlund, Elmalı). 5 de 194 jogos
  afetados; corrigidos com autorização do usuário: Arsenal × Real Madrid no Diário (devolvida → ganhou +1,60), contagens
  do Diário, 9 linhas da calibração e o total de 3 entradas do estudo dos cartões (nenhum resultado do estudo mudou).
  Também: jogo encerrado sem nenhum cartão (sem eventos e sem CSV, como nas copas) ficava sem resultado; agora a foto
  final com 0 cartões conta 0 × 0 (Bayern × Slavia Praha, 08/12: Diário devolvido, calibração e estudo liquidados).
- **12/12/2026, múltipla "Time marca"** (`services/multiples.py`, família `team_scores`; pedido do usuário): pernas
  "mais de 0,5 gols do time" para quem marcou em 9 ou 10 dos últimos 10 jogos no mesmo mando, odd 1,20–2,30
  (Pinnacle, Bet365, Betano, 1xBet), 2 ou 3 jogos com apito dentro de 1 h (mesmo horário, uma múltipla por horário),
  odd total 2,00–8,00, 1 unidade fixa. **A progressão do lucro pedida pelo usuário (reaplicar o ganho no dia) não
  entrou: regra 5.** Exploração do analista antes (2019/20–2022/23, 45.576 casos): quem marcou 10 de 10 marcou 80,9%
  contra 80,3% previstos pelo mercado, sem vantagem crescente com a sequência. Registrados às 00:49 de Brasília
  (`multiple_team_scores_v1`, código `b4678281`; exploração `explore_team_scores_hist_v1`, `546649e9`, reprovada):
  critério de 100 múltiplas, lucro médio > 0 (p < 0,05) e acerto acima da casa sem margem, prazo 31/05/2027.
  **N de tentativas: 102.** 667 testes no backend.
- **12/12/2026, método do usuário no Diário** (`services/user_method.py`, migração 0042; coluna `method` no diário): antes, os analistas mediram a projeção pelos últimos 5 a 10 jogos (mando, confronto, tabela, árbitro;
  ~24 variações) contra a casa em gols (5.323 jogos, Pinnacle), chutes, escanteios e cartões (165 jogos desde 28/11):
  nenhuma bateu a casa (gols: diziam 66–71% nos desacordos e saíram 50%). A calibração de escanteios (c = +0,26,
  b = 0) e de cartões (c = −0,23, b = 0) empurrava tudo para um lado, compatível com ruído e fase; a correção proposta
  (sem modelo, sem empurrão; mínimo por jogos) ficou **sem decisão** do usuário, que preferiu testar o método dele daqui
  para frente. **Registrado às 11:53 de Brasília** (`user_method_l10_v1`, código `d027b9a1`; exploração
  `explore_user_l10_hist_v1`, `3ea3ca3c`, reprovada): total de gols, escanteios, cartões e chutes no gol pelos últimos 10
  jogos (mandante em casa, visitante fora, a favor e contra; 20% do confronto direto com 2+ jogos), sem calibração; lado
  com +5 pts sobre a casa sem margem e odd 1,40–5,00, um por mercado por jogo, 1 unidade, foto antecipada até 70 min
  antes; critério de 100 entradas, lucro médio > 0 (p < 0,05) e acerto acima da casa, prazo 31/05/2027. Resultado de
  cada entrada à mostra; card próprio em Resultados. **N de tentativas: 104.** 670 testes no backend.
- **12/12/2026, noite: primeiro dia do método, revisão dos analistas e liquidação corrigida** (pedido do usuário: "que
  todos os agentes se comuniquem e busquem melhorias"; relatórios de gols, mercado, múltiplas e o plano do revisor):
  - **Dia 1 do método do usuário:** 39 entradas, 18–21, −4,40 u (a casa previa 19,1 acertos). Diário do sistema −1,52 u,
    múltiplas −2,95 u, ao vivo +0,84 u.
  - **Gols:** o "menos" do método vem do atraso da média de 10 jogos nos jogos de muitos gols (inclinação 0,49 contra
    1,01 da Pinnacle) e da linha 3,5. Seis variações medidas em 2019/20–2022/23 (encolhida, binomial negativa, peso nos
    últimos 5, concordância L5/L10): todas perdem para a casa (ROI −8% a −10%). Nenhuma registrada; o v1 segue intacto.
  - **Mercado:** o CLV do diário contra a foto de 1 h mede quase nada (83% das odds paradas). Cartões com árbitro melhora
    o L10 no histórico, mas perde para a Pinnacle; não registrado.
  - **Múltiplas:** a múltipla só multiplica a margem (−10% na dupla); as pernas de escanteios acertaram como a casa e o
    lucro veio de uma noite (08/12).
  - **Liquidação corrigida (autorizada pelo usuário):** foto parada no meio do jogo (coletor travado em 29/11,
    acompanhamento encerrado antes do apito, "PST") liquidava apostas. Agora a contagem só sai da foto final (FT, AET,
    PEN) ou do CSV (`line_value_protocol.live_final`, `_total`; `grid_lines.actual_counts`; `alerts.settle`); sem elas,
    espera até 7 dias. Corrigidos com `scripts/resettle_stalled_snapshots.py`: múltiplas #1 e #2 (+1,76/+1,75 → −1),
    diário #85 (−1 → +0,83), 11 contagens e 63 previsões da calibração; nos estudos lacrados, entradas corrigidas sem
    ver resultado e desvio anotado. Aviso de saúde "jogo encerrado sem foto final".
  - **Calibração:** com b ≤ 0,05 não há empurrão (c = 0, b = 0): escanteios e cartões no total ficam com a chance da
    casa e saem do diário do sistema e das múltiplas até o modelo mostrar peso (`calibration.SLOPE_FLOOR`). A família
    de escanteios das múltiplas continua ligada e só gera se houver diferença real.
  - **Medições (sem N):** foto de odds ~5 min antes em todo jogo com entrada no diário (`api_football_close`, migração
    0043, `clv5`); na página de cada estratégia, acerto para empatar, fração de odds paradas e CLV só das que se
    mexeram, CLV a ~5 min e resultado sem o melhor dia. 674 testes no backend.
- **12/12/2026, Modelo 6: gols por time com o xG recente** (`docs/fase-9-observacao.md`, seção 55): o xG por jogo já estava
  no banco desde 29/11 (16 ligas, desde a metade de 2022/23). Teste oficial nas temporadas reservadas, autorizado pelo
  usuário: **reprovado** (725 apostas, CLV −5,85% contra a Pinnacle, ROI −13,7%, banca quebrada; log loss pior que o
  mercado de sexta). O mercado já embute o xG; gols por xG no pré-jogo encerrado. Temporadas reservadas usadas 3 de 3
  vezes: não valem mais como prova. **N de tentativas: 105.** 678 testes no backend.
- **13/12/2026, funil do Ruy Rizzo** (`docs/fase-9-observacao.md`, seção 56): o cálculo exato do "Hack Funil" fica no curso
  pago; pelas fontes públicas, **CG = chutes + escanteios não sequenciais** (condição `min_cg_total`, nova) e APPM 1+
  de ataques perigosos (aqui, APPM próprio 0,33+). **Regra 43** registrada como versão provisória (75–88', empate ou
  favorito perdendo por 1, CG 15+, escanteio limite com odd 1,70+, uma por jogo; 100 entradas, prazo 31/05/2027): 2
  disparos em 242 jogos gravados; só 41 tinham preço desse mercado na janela. Quatro variações rodadas para medir a
  frequência também contam. **N de tentativas: 110.** 681 testes no backend.
  **Regra 44** (versão de 1º tempo, pedida pelo usuário): 35–43', até 2 gols, CG 7+, APPM próprio 0,33+, mais um
  escanteio até o intervalo com odd 1,70+, mesmo critério; 2 disparos em 242 jogos (26 com preço). **N de
  tentativas: 111.**
- **14/12/2026, foto final recuperada ao religar** (`docs/fase-9-observacao.md`, seção 57; pedido do usuário):
  `live_feed.recover_finals` busca, ao ligar e a cada 15 min, a ficha final dos jogos dos últimos 7 dias sem foto final
  (1 requisição para até 20 jogos). Com a coleta parada, "não saiu mais nada" não liquida, e os estudos que processam o
  jogo uma vez só esperam a foto final. Regras dos estudos inalteradas. 683 testes no backend.
- **16/12/2026, de 11 para 45 competições** (`docs/fase-9-observacao.md`, seção 58; pedido do usuário): 26 ligas e 8 copas
  novas no ao vivo, no método do usuário, no diário, nas múltiplas e nas regras ao vivo. Os estudos registrados, o
  laboratório e o treino dos modelos seguem nas competições de origem (`leagues.STUDY_LEAGUES`, `lines.TRAIN_LEAGUES`).
  Histórico criado pela API-Football (`scripts/import_new_leagues.py`). Código diferente na fonte = outro clube. **N de
  tentativas: 111** (inalterado). 689 testes no backend.
- **16/12/2026, método do usuário avaliado com 100 entradas: não aprovado** (`docs/fase-9-observacao.md`, seção 59): 57
  acertos contra 49,8 previstos pela casa sem margem, +8,54 u, lucro médio +8,5% por entrada, p = 0,19 (exigido < 0,05).
  Positivo, mas compatível com sorte. Resultado congelado nas 100 primeiras liquidadas (98 das 11 competições de origem,
  2 da Grécia); o método segue no Diário só como descrição. **N de tentativas: 111** (inalterado).
- **16/12/2026, método do usuário v2 registrado pelo usuário às 18:00 de Brasília** (`user_method_l10_v2`, código
  `a74d4e3c`; `docs/fase-9-observacao.md`, seção 60): mesma regra do v1 em 400 entradas novas (decididas depois do
  registro, nas 45 competições), uma avaliação só; aprovação: lucro médio > 0 com p < 0,05 calculado por jogo e acerto
  acima da casa; prazo 31/05/2027. Andamento em Estudos; resultado de cada entrada à mostra no Diário. **N de
  tentativas: 112.** 691 testes no backend.
- **17/12/2026, funil combado (Hack)** (`docs/fase-9-observacao.md`, seção 61; pedido do usuário): 10 regras ao vivo
  (45 a 54) nos tempos do método: 1º tempo Over 22–35', Limite 36–39', Asiático e Zoião gol (escanteio e gol) 39–41';
  fim Over 60–65', Limite 85–87', Asiático 86–88', Zoião gol 87–89'. Gol entre 22–35' (ou 60–65') aborta as entradas
  daquele tempo (campos `no_goal_from`/`no_goal_to`). Empate ou favorito perdendo por 1, APPM próprio 0,33+, CG mínima
  pelo minuto (4, 7, 12, 18), odd 1,70+, 100 entradas cada, prazo 31/05/2027. Regras 43 e 44 desligadas. **N de
  tentativas: 122.** 694 testes no backend.
- **18/12/2026, APPM próprio contra o CornerPro** (`docs/fase-9-observacao.md`, seção 62): 3 jogos colados pelo
  usuário (`scripts/compare_cornerpro.py`). Quem domina, os dois apontam igual; o minuto não bate (correlação 0,18 a
  0,36) e não há fator fixo. O APPM próprio separou os times com APPM 1+ no CornerPro (corte ~0,37). Versão 2 do funil
  pronta e não registrada (`scripts/register_funnel_v2.py`), à espera de ~5 jogos a mais. 695 testes no backend.
- **18/12/2026, Hack + posse e apelidos** (`docs/fase-9-observacao.md`, seção 63): regras ativas com nomes curtos (Hack,
  Solto, Canto Relâmpago; só o nome muda). Regras 55 a 64 ("Hack+P"): as 45 a 54 com posse de 55%+ do time em foco,
  mesmo critério; as 45 a 54 seguem ativas. Regras 65 a 74 ("Hack+PC"): posse de 55%+ e 3+ chutes no gol no 1º tempo
  ou 5+ no fim. **N de tentativas: 142.**
- **19/12/2026, Hack v2** (pedido do usuário: menos alertas, mais filtro; `scripts/register_hack_v2.py`): as 36 regras
  ao vivo ativas (Hack, Hack+P, Hack+PC, Solto, Canto Relâmpago) foram desligadas e ficam no Arquivo do Diário; no lugar,
  4 regras (Over HT, Limite HT, Over FT, Limite FT) com time em foco empatando ou perdendo por 1 (`focus_score`), pressão
  50+ por 3 min, 1+ chute no gol OU APPM próprio 0,50+ nos últimos 10 min (`recent_shots_on_or`, `recent_appm_or`),
  posse 55%+ e sem um a menos (`red_card: focus_not_down`); mesmo critério de 100 entradas. **N de tentativas: 146.**
  Diário abre em "Regras ativas" (conta do zero); "Arquivo" mostra as desligadas. "Mais" do 1º tempo liquida pela
  foto mais recente do 1º tempo quando falta a do intervalo; gol anulado pelo VAR tira o resultado. Testes do backend
  com o painel ligado estouram a memória do `api-dev`: rodar com `docker compose run --rm --no-deps api-dev pytest`.
  No mesmo dia, a pedido do usuário ("sempre 1 gol de diferença, o time buscando a vitória ou o empate"), Over HT e
  Limite HT registrados de novo com até 3 gols no placar (0 × 0, 1 × 0, 1 × 1, 2 × 1), sem exigir favorito;
  as versões com até 2 gols (75 e 76) foram desligadas sem nenhum disparo. **N de tentativas: 148.**
  Ainda no mesmo dia ("o placar em si não importa, só a diferença de 1 gol"): as 4 Hack v2 registradas de novo com
  placar livre (sem limite de gols; diferença de no máximo 1, time em foco empatando ou perdendo); as anteriores
  (77 a 80) desligadas sem disparo. **N de tentativas: 152.**
  Regras de escanteio (Limite HT e Limite FT) registradas de novo com 1+ escanteio do time em foco nos últimos 5 min
  (`min_corners_5`, pedido do usuário); as versões sem essa condição foram desligadas. **N de tentativas: 154.**
  **Fotos a cada 30 s** (pedido do usuário; `live_feed.TICK_FAST`): com 2.500+ requisições de folga no dia, o coletor
  volta a cada 30 s; a foto do mesmo minuto (período, minuto e acréscimo) substitui a anterior
  (`live.store_state(one_per_minute=True)`), então o banco segue com uma foto por minuto e a pressão sustentada e os
  estudos não mudam. Odds ao vivo continuam 1 vez por minuto. **Quadro visual** de cada regra no "Ver detalhes"
  (`components/live/rule-visual.tsx`: linha do tempo, faixa de aborto e checklist com emojis).
- **Pressão v2 reprovada** (resultado congelado em 14/12/2026, anotado em 19/12): em 500 gols qualificados, quem
  marcou tinha mais pressão em 57,0% dos casos contra 54,8% previstos pela força dos times (z = 1,05, p = 0,15;
  exigido < 0,05). A pressão aponta na direção certa, mas não acrescenta o bastante ao mercado. Os cartões de
  Estudos agora mostram o veredito e o resumo quando o estudo chega à resposta (`observation.verdict_of`).
- **19/12/2026, analista das regras e Hack v3** (`scripts/analyze_hack_rules.py`, `scripts/analyze_hack_round2.py`,
  `scripts/register_hack_v3.py`): replay das Hack v2 em 427 jogos (25/11–19/12), descoberta até 11/12 e conferência
  depois, cada condição contra a odd do minuto. Nenhuma condição passou (p < 0,05 e sobra nas duas partes); a posse
  não acrescenta; o pico de pressão 70+ ficou ~10 pts acima da casa nas duas metades (p 0,09–0,13, entre 255
  variações). **Escanteio limite com defeito de medição:** a escada de 3 vias da casa começa no total dela + 1, e a
  linha "total do momento" só tem preço quando a contagem da casa está atrás da nossa (os acertos dessas regras no
  Diário não são confiáveis). Registradas, a pedido do usuário, Hack v3 Over HT (22'–35') e Over FT (78'–82'): pico
  70+, empate ou −1, sem um a menos, odd 1,70+, sem posse nem APPM; 100 entradas cada. Desligadas Over FT v2 e as
  duas de escanteio limite; Over HT v2 segue. **N de tentativas: 162** (6 explorações do analista e 2 regras).
- **19/12/2026, escanteios depois do Hack e corrida aos 7 e 9** (`scripts/analyze_corners_round3.py`,
  `scripts/analyze_corner_race_round4.py`, `scripts/register_hack_corners.py`, `scripts/register_corner_race.py`):
  - **3ª rodada:** o "mais um escanteio" (exatamente + mais na escada de 3 vias) a casa precifica certo; pacote gol +
    canto e "zoião" negativos. Mercado novo `corners_asian_main*` (linha principal do asiático de escanteios) e 3
    regras Hack Canto Asiático (HT com e sem pico, FT).
  - **4ª rodada (corrida aos N escanteios):** nenhuma das 30 variações passou (o que aparecia na descoberta sumiu na
    conferência). Leitura descritiva em 397 jogos: quem tem 4 escanteios no intervalo chega a 7 em 51% (perto dos
    75'), com 5 em 75%; favorito, posse alta, 2+ escanteios à frente e estar perdendo ajudam a chegar, mas a odd já
    embute; corrida aos 7 com odd ~4 é armadilha (13% contra 20%).
  - **2 regras registradas a pedido do usuário** (46'–52', empatando ou perdendo, uma por jogo, mesmo critério de 100
    entradas): Corrida 7 (favorito, pico 70+ no 1º tempo, odd 1,80–2,60) e Corrida 9 (2+ escanteios à frente no
    intervalo, odd 3,50–6,00). Campos novos: `pressure_side: favorite`, `focus_score: level_or_behind`, `max_odd`,
    `min_corner_lead_ht`, `min_peak_pressure_ht`. **N de tentativas: 171.**
- **19/12/2026, Ao vivo mais rápido, ordem por pressão e filtros (etapa 1 da proposta B; analista de design e pesquisa de
  mercado: CornerPro, Sofascore, Flashscore, FotMob, InPlayGuru):** lista ao vivo de ~2 s para ~0,02 s (lê o JSON só
  das 40 fotos mais recentes, guarda os jogos encerrados por 30 min, mini gráfico compacto); menu conta jogos por
  `/api/live/count`; "Alertas agora" só com o dia (`/api/live/journal?today=true`), chance da casa e "Decididas hoje";
  notificação abre o jogo; atualização a cada 20 s com jogo rolando e ao voltar ao app. Ordenar por Minuto, Pressão
  agora (quem perde pressão desce) ou Mais gol; mini gráfico de pressão de 15 min em cada linha; filtros guardados no
  aparelho (pressão, APPM 10', minutos, placar), que só mudam a tela e não somam no N. Ficha do jogo com "Entradas
  deste jogo". Etapa 2 (pendente): chance de gol em 10 min, checklist das regras, atualização empurrada (SSE), Hoje
  mais rápida.
- **19/12/2026, Ao vivo, etapa 2:** chance de cada time marcar nos próximos 10 min (`live_model.display_window_goals`,
  modelo v2 sem a pressão) na lista e como ordem "Gol em 10'"; "Condições das regras agora" na ficha do jogo
  (`alerts.progress`, só descreve; concordou com `check` em 905.842 casos de 89 configurações e 120 jogos); selo
  "✓ entrada registrada" na lista; pulso `/api/live/pulse` a cada 5 s (maior id de foto e de entrada) que recarrega
  lista, ficha e alertas só quando algo muda (no lugar de SSE, que o proxy do Next seguraria); Hoje sem remontar as
  anotações a cada chamada (cache de 60 s) e com os times numa consulta só.
- **20/12/2026, condições constantes no Hack** (`scripts/analyze_hack_sustained.py`, pedido do usuário): pressão 70+, APPM próprio 10' 0,50+ e xG 10' (0,20/0,30) mantidos em cada um dos últimos 3, 4 ou 5 minutos, nas regras 81 e 87–91, em 428 jogos. Nenhuma das 177 variações passou; a constância piora o acerto contra a casa e mata as regras de escanteio (1 a 6 disparos em 24 dias). "Sai gol ou escanteio até o fim do tempo" acontece em 79–93% dos minutos dessas janelas, com ou sem condição: a casa já embute. Linhas de escanteio ao vivo: só ,5 e inteiras (sem quarto); a regra 90 quase sempre entra em ,5 a +1,5 do total da casa (precisa de 2+ escanteios). Total da casa inferido pela escada de 3 vias (menor degrau − 1). **N de tentativas: 172.**
- **20/12/2026, cantos asiáticos na linha certa** (pedido do usuário depois de Heidenheim × Braunschweig: 7 escanteios e entrada em 8,5): campo `max_line_ahead` (a linha principal da casa no máximo N acima do total da casa, tirado da escada de 3 vias, `alerts.house_corner_total`; acima disso a regra espera dentro da janela). A fonte só manda a linha principal, sem alternativas. Registradas "Hack Canto Asiático HT · linha certa" e "· sem pico · linha certa" (máximo 1: limite ou asiático inteiro), mesmo critério; as 89 e 91 desligadas. A 90 (FT) segue como está: em 80'–84' a linha quase sempre fica a +1,5 (1 entrada em 24 dias no replay com a correção). **N de tentativas: 174.**
  No mesmo dia, a pedido do usuário ("prefiro perder a entrada, mas com pressão e ajustada, do que ser sorte"): desligada a "sem pico · linha certa" e registrada "Hack Canto Asiático HT · pressão 2 min + canto e chute" (pressão 70+ por 2 min, 1+ escanteio e 1+ chute do time em foco nos últimos 5 min, campo novo `min_shots_5`; linha certa), no lugar da "linha certa" com pico. Replay: 6 entradas em 24 dias. **N de tentativas: 175.**
- **20/12/2026, "mais" de alta chance e múltiplas** (`scripts/analyze_high_chance_overs.py`, pedido do usuário): pernas de "mais" com frequência L10/L20 de 80–90% e odd 1,15–1,40 acertam o que a casa prevê (77–82%; na odd 1,25 o empate exige 80%) e perdem pela margem; múltiplas de 2,00 a 3,00 (3 pernas, ~2,10) com ROI de −8% a −10% no histórico aproximado e −18% a −33% nas odds reais. Não registrado. **N de tentativas: 176.**
- **20/12/2026, método do usuário v2 interrompido pelo usuário** ("não registrar mais essas"): 223 de 400 entradas, 94 acertos contra 115,7 previstos pela casa, −52,3 u; parcial congelado como inconclusivo, com o desvio anotado (`user_method.stop_v2`). O método não gera mais entradas (`freeze` para quando o v2 está encerrado).
- **20/12/2026, múltipla no intervalo "mais um gol"** (`scripts/analyze_halftime_goal_multiples.py`, pedido do usuário): 437 jogos, perna "mais de gols atuais + 0,5" à odd do intervalo (ou do início do 2º tempo; a casa trava o mercado no intervalo), odd média 1,21. Nenhuma condição do 1º tempo (placar, pico 70+, chutes no gol, xG, APPM) acertou acima da casa nas duas partes; a conferência positiva acompanha a base (fase). Múltiplas: ROI −13%. **N de tentativas: 177.** Múltipla "Gols no jogo" (+0,5 ou +1,5 no jogo, média do histórico 80%+, odd 1,15–1,40, total 2,00–3,00; `multiples.over15`, registro `multiple_over15_v1`) registrada pelo usuário em 20/12/2026 (critério de 100 múltiplas, prazo 31/05/2027). **N de tentativas: 178.**
  No mesmo dia, a pedido do usuário, a múltipla "Mais de 2,5 gols" com a mesma régua (família própria `over25`, registro `multiple_over25_v1`, para não mudar a over15 já registrada). **N de tentativas: 179.**
  Em seguida, também a pedido do usuário ("odd baixa não é resultado garantido"): v2 da múltipla de 2,5 (`multiple_over25_v2`), sem limite de odd na perna nem na múltipla e média dos dois clubes de 65%+; o v1 foi encerrado sem nenhuma múltipla. **N de tentativas: 180.**
- **20/12/2026, Hack v2 Over HT (regra 81) desligado pelo usuário:** disparava junto com o Hack v3 Over HT na mesma situação (Alavés × Elche, as duas perderam). Fica registrado e no N; ativas: 87, 88, 90, 92, 93 e 96.
- **20/12/2026, selo "Chance clara" e análise** (`live_insights.big_chances`, `scripts/analyze_big_chances.py`, pedido do usuário a partir da "Chance de gol" do Flashscore): salto de xG de 0,30+ entre fotos seguidas sem gol vira selo descritivo no Ao vivo (5 min). Analista em 438 jogos (952 chances): depois da chance, gol do mesmo time em 10 min saiu 14,7% contra 14,8% do modelo v2; "mais um gol" 68,1% contra 68,8% da casa (ROI −7,6%); a casa nem mexe o preço. Ritmo (xG 10' ≥ 1,20; xG 5' ≥ 0,50) passou na descoberta e sumiu na conferência. Nenhuma das 22 variações passou; fica só como selo. **N de tentativas: 181.**
- **20/12/2026, chance clara com odd 2,00+** (`scripts/analyze_big_chances_odd2.py`, pedido do usuário): "mais um gol" com odd 2,00+ (minuto médio 81) e chance clara recente do time. Controle sem condição: 33,3% contra 34,1% da casa (ROI −7,7%). 1+ chance clara em 5': 45,6% contra 34,0% na descoberta e 23,4% contra 33,1% na conferência (ROI −37%). Nenhuma das 36 variações passou. **N de tentativas: 182.**
- **20/12/2026, odd na justa do modelo ao vivo v2** (`scripts/analyze_fair_odd_v2.py`, pedido do usuário: "entrar só com a odd pelo menos justa, no tempo da regra"): "mais um gol" (linha limite) em 22'–35' (até o intervalo) e 75'–85' (até o fim) e nos disparos das regras 87, 88 e 81, 457 jogos, filtro chance do v2 − 1/odd ≥ 0, +3 e +5 pts, entrada no primeiro minuto em que vale. O v2 fica abaixo da casa sem margem (HT 44,6% contra 47,4%, real 48,6%; FT 42,0% contra 45,4%, real 43,1%), então a odd só alcança a justa do v2 em 1,5% (HT) e 5% (FT) dos minutos, e aí o acerto ficou abaixo da casa (HT 23 entradas, 35% contra 46%; FT 59, 42% contra 43%; ROI −31% e −10%). Nas regras, 0 a 3 entradas. A casa calibra melhor que o v2 ao vivo. Nenhuma das 21 variações passou. **N de tentativas: 183.**
- **20/12/2026, levantamento pós-alerta** (`scripts/survey_post_alert.py`, saída em `data/analysis/post_alert.json`; pedido do usuário antes de um "aguardar a odd justa"). **Só descritivo: não soma no N (continua 183)**, nada registrado. Odds ao vivo gravadas (475 jogos): o preço de "mais um gol" muda em 50% dos minutos (26% no início do 1º tempo, 85% depois dos 75'), a linha principal de escanteios em 83%; trechos sem preço quase sempre de 1 minuto (casa tira o mercado; "travado" é raro); o `update` da fonte fica 0–60 s atrás da nossa foto (mediana 22 s), compatível com uma atualização por minuto. Amostra em tempo real não feita: nenhum jogo ao vivo na fonte (1 requisição). Depois do disparo (replay das Hack de gols): pressão do time em foco cai de 80 para 60 em 3 min e 48 em 5 min (70+: 96% → 42% → 32%; o índice decai por construção); a odd da mesma linha sobe em quase todos os minutos (+5% em 2 min, +19% em 5) e a chance da casa cai junto (−7 pts em 5 min); o gol sai em 16% até +5 e 35% até +10. Entrar com atraso não melhorou o acerto contra a casa (entradas reais de gols: ROI −15% em +0 a −30% em +5). Escolher um atraso daqui seria regra nova, com pré-registro e +1 no N.
- **21/12/2026, medidor de consistência em Resultados** (pedido do usuário: "não contar só com sorte"; `strategies._consistency`). Cada estratégia abre com duas réguas que oscilam menos que o lucro, cada uma com faixa de 95% e veredito próprio: **acerto contra a casa** (acertos a mais ou a menos que as chances da casa sem margem previam, só decididas; 50+) e **CLV** (pré-jogo; fechamento de ~5 min, ou 1 h sem ele; 30+). Mostra também quantas anotações faltam, no ritmo atual, para a faixa deixar de cruzar o zero. As **regras ao vivo** entraram no Resumo: cada ativa é um cartão, e as desligadas ficam juntas (tipo "Regra ao vivo"). Descritivo, fora do N (183). Primeira leitura (todo o histórico): Diário de cartões 56% contra 47% da casa (faixa +1 a +17 pts; CLV de ~5 min ~0, a odd quase não anda); seu método 45% contra 51% (−11 a −1 pts); Diário de escanteios e regras desligadas (261, 50% contra 52%) indefinidos. Com ~18 estratégias medidas, uma passar por acaso é esperado: confirmar exige pré-registro.
- **21/12/2026, pré-registro do Diário de cartões** (`services/cards_journal_protocol.py`,
  `scripts/register_cards_journal.py`): registrado pelo usuário às 06:12 de Brasília (`journal_cards_v1`, código
  `afc898b0`), depois de o medidor mostrar o Diário de cartões acima da casa (81 em 144 decididas, 56% contra 47%).
  Só entradas novas da família cartões do Diário do sistema (regra de hoje: foto antecipada até 70 min antes, +5 pts,
  odd 1,40–5,00, uma por jogo). Calibração dos cartões congelada no registro (handicap b = 1; mandante b = 0,43;
  visitante b = 0, sem entradas); a revisão semanal não corta nem ajusta os cartões enquanto o estudo corre.
  Aprovação em 300 decididas: acertos acima da casa sem margem com p < 0,05 (z) **e** lucro médio > 0; CLV só
  descritivo; prazo 31/05/2027. Não é independente da casa lenta (handicap de cartões contra a Pinnacle).
  **N de tentativas: 184.** 725 testes no backend.
- **21/12/2026, tela Casa lenta** (`/casa-lenta`, aba de Futebol; `services/slow_book_board.py`,
  `/api/odds/slow-book`; pedido do usuário): jogos das próximas 48 h em que Bet365, William Hill ou BetVictor pagam
  acima do preço justo da Pinnacle, pela foto antecipada mais recente (~3 h), em todas as competições. Mesma conta do
  estudo `slow_book_pinnacle_v1` (+2%, odd 1,40–5,00; "quase lá" de −1% a +2% opcional); mostra odd da Pinnacle, justa,
  casa comum e diferença, e marca o que o estudo já anotou. Só descreve preços: sem resultado do estudo (lacrado), fora
  do N e da banca. 726 testes no backend. Rota nova no painel de desenvolvimento só aparece depois de reiniciar o
  `web-dev`.
- **21/12/2026, Estratégia 7: contra os times populares** (`docs/fase-9-observacao.md`, seção 64; pedido do usuário):
  apostar no adversário dos clubes de maior torcida (27 clubes em 8 ligas, lista fixada antes; 2016/17–2025/26, odd de
  sexta). **Reprovada:** 881 apostas, ROI −11,3%, CLV −6,5% contra a Pinnacle, banca quebrada. No descritivo declarado
  antes, o popular venceu 66,6% contra 63,7% previstos pelo fechamento da Pinnacle (7.986 jogos, z = 5,65): o contrário
  da hipótese, compatível com o viés favorito–azarão; as casas põem mais margem no adversário. Visto depois, não é
  achado. **N de tentativas: 185.**
- **21/12/2026, a favor dos times populares** (`docs/fase-9-observacao.md`, seção 65; pedido do usuário): pré-registro
  às 14:47 de Brasília (`popular_favorites_v1`, código `828dfa18`) em jogos nunca olhados: 2012/13–2015/16 das 8 ligas
  (CSVs lidos do arquivo, fora do banco) e 2026/27 com fechamento da OddsPapi. **Aprovado no critério:** 3.589 jogos,
  65,3% contra 62,8% previstos pela Pinnacle (p = 0,0006), +1,9% na odd de fechamento da Pinnacle. Ressalvas: 2026/27
  sozinho sem sobra (212 jogos); na faixa 1,40–5,00, p = 0,085; o controle tem favoritos mais fracos; não passa numa
  correção pelas 186 tentativas; nas casas comuns a margem come a sobra. Não gera sinal. **N de tentativas: 186.**
- **21/12/2026, múltipla de valor** (`docs/fase-9-observacao.md`, seção 66; pedido do usuário): registrada às 15:00 de
  Brasília (`multiple_value_v1`, código `8b3d69ab`). Duplas de jogos diferentes com odd total até 3,00, pernas só do
  Diário do sistema (entradas já congeladas, de jogos que ainda não começaram), a de maior chance combinada;
  liquidação como a casa (meio handicap pelo fator). Critério de 100 múltiplas (lucro médio > 0 com p < 0,05 e acerto
  acima da casa), prazo 31/05/2027. Não é independente do Diário nem do estudo dos cartões. **N de tentativas: 187.**
  734 testes no backend.
- **22/12/2026, backup fora do notebook** (pedido do usuário): o serviço `backup` copia o dump do dia, 1x por semana, para `OFFSITE_BACKUP_DIR` (no `.env`; aqui, uma pasta do OneDrive, que sincroniza com a nuvem) e guarda 4 cópias (~470 MB). O dump leva senhas em hash e o cofre criptografado; a chave mestra fica só no `.env`. Primeira cópia conferida com `pg_restore --list` (192 tabelas). Sem a variável, não copia nada.
- **22/12/2026, pausa das ideias novas até 23/02/2027** (decisão do usuário; `docs/fase-9-observacao.md`, seção 67):
  nenhuma regra, estratégia ou modelo novo até o relatório, salvo decisão explícita do usuário; o laboratório não
  abre ciclo novo (`lab.NEW_CYCLES_PAUSED_UNTIL`). Árbitro não anunciado nas pernas de cartões: anotado para a versão
  2 do Diário de cartões. Régua do CLV: a Bet365 não mexeu a odd em nenhuma de 15 entradas (CLV sem sentido nela).
  **N de tentativas: 187.** 735 testes no backend.
- **25/12/2026, API-Football Pro renovada pelo usuário** (venceu e voltou ao grátis em 25/12; Pro até 25/01/2027, ~R$ 100/mês). O saldo de 79 do plano grátis travava todas as chamadas na reserva até a meia-noite UTC; agora a checagem do plano (`refresh_plan`, `/status` sem cota) grava também o saldo do dia. Agenda, odds antecipadas (75 de 75 jogos) e histórico dos times voltaram às 19:14 de Brasília. 736 testes no backend.
- **26/12/2026, aviso pessoal no WhatsApp pela Stevo** (pedido do usuário; `services/whatsapp.py`, migração 0044):
  cada entrada ao vivo, o Diário do sistema (um resumo por rodada de decisões), as múltiplas e os resultados chegam no
  WhatsApp do próprio usuário, enviados pelo coletor no momento do registro. **Só para ele** (número dele ou grupo só
  dele, confirmado pelo usuário; regra 10), com "estudo no papel, não é recomendação" em toda mensagem. Chave, ID da
  instância e destino no cofre (Conexões > WhatsApp (Stevo)); envio pela API geral da Stevo com `Idempotency-Key`,
  até 8 mensagens por volta com 3 s entre elas, só entradas dos últimos 30 min e resultado só do que foi avisado.
  A Stevo conecta pelo QR Code (não oficial): usar instância e chave próprias, nunca as de clientes. Também: as vigias
  de resultado rodavam dentro da API e não morriam ao expirar (5 cópias travaram o painel às 13:28); agora o aviso
  é do próprio sistema. 743 testes no backend.
- **27/12/2026, regra das APIs de casas alterada pelo usuário** ("podemos mudar a regra, pode registrar"): a API da
  Stake, com o token da conta do próprio usuário, passa a ser permitida **só para leitura** (ver o que a fonte
  mostra: odds, mercados, feed público). Continuam valendo:
  - regra 1: nenhuma aposta enviada pelo sistema (o cliente só faz consultas e recusa qualquer operação de escrita);
  - regra 2: token só no cofre, criptografado e mascarado;
  - regra 10: nada publicado, nenhum link ou logo.

  Riscos avisados antes da decisão: o token é a chave da conta (aposta e talvez saque); a liminar da Stake foi
  suspensa pelo TRF3 em out/2026 e nenhuma ação contra a MP tinha liminar em vigor no fim de outubro (verificado em
  27/12/2026). Conta como decisão explícita sobre a pausa de ideias novas, mas só para a fonte: estratégia que use a
  Stake continua precisando de pré-registro e soma no N.
- **27/12/2026, WhatsApp: resultado junto da entrada e "@all"** (pedidos do usuário; migração 0045): cada envio leva um
  id escolhido pelo sistema e guardado em `whatsapp_sent.message_id`. O resultado de uma entrada ao vivo **edita** a
  mensagem dela quando sai em até 14 min (o WhatsApp só edita até 15); depois disso, e no Diário e nas múltiplas, vai
  como **resposta citando** a entrada. Toda mensagem leva "@all" (marca todos). Edição, citação e marcação usam o
  servidor da instância (SM v2; endereço e token lidos da API geral a cada volta, nunca gravados); se falhar, sai a
  mensagem simples, como antes. **A marcação não notifica enquanto a instância for o número do próprio usuário** (o
  WhatsApp não notifica quem enviou): para notificar, instância num segundo número e o número principal no grupo. A
  instância da Stevo vence em 08/01/2027. 745 testes no backend.
- **27/12/2026, mensagens do WhatsApp redesenhadas** (pedido do usuário; `services/whatsapp_text.py`): Diário com uma
  mensagem por entrada (múltipla segue numa só). Cada entrada diz o mercado com emoji, a frase em português (handicap
  vira "tem 2 ou mais a mais", "fica no máximo 1 atrás"; devolução explicada) e o tipo embaixo; "Por quê" com a média
  dos últimos 10 jogos no mesmo mando, o árbitro (cartões), o esperado pelo modelo e "💡 Por que vale" (odd contra a
  justa estimada; fica porque, sem ela, a média podia parecer o contrário da entrada). Sem casa nem "modelo × casa".
  Ao vivo: condições da regra no minuto do disparo (`alerts.progress` com as fotos até ali) e os números desse minuto.
  Resultado de cada entrada responde em cima dela, com a contagem final. Só descreve: regras, critérios e N não mudam.
  753 testes no backend.
- **27/12/2026, Hack com chutes no gol e histórico do tempo** (`scripts/analyze_hack_round6.py`, pedido do usuário depois de Cesena × Pisa, em que o pico 92 veio de um pênalti perdido; exceção à pausa autorizada pelo usuário): nas entradas Hack reais desde 19/12, as com o pico de um lance só (pênalti ou salto de xG de 0,30+) acertaram 15% contra 44% da casa (visto depois, não é achado). Replay em 562 jogos das regras 87 (Over HT) e 88 (Over FT) com A = sem lance isolado + 2+ chutes no gol do time em 10 min; B = A + APPM 10' 0,50+; C = A + gol no tempo em 6+ dos últimos 10 jogos no mesmo mando; D = B + C. **Nenhuma passou** (descoberta até 11/12 sem sobra; a conferência do HT ficou +18 pts com p = 0,06 em 17–20 entradas, e o FT negativo). A, C e D dão as mesmas entradas no HT na conferência: o histórico quase não filtra. Regras inalteradas. **N de tentativas: 191.**
- **27/12/2026, Hack intensificado, validador de entradas e auditoria** (pedidos do usuário; `scripts/analyze_hack_round7.py`, `scripts/survey_entry_validator.py`): 6 versões das regras 87 e 88 com pressão 80+, chutes, xG e posse no 1º tempo e, no fim, chutes do jogo inteiro (2º tempo ≥ 1º), gols do time no 2º tempo e janela 83'–87' (acréscimo): **todas abaixo da casa** (ex.: 1º tempo intensificado 5 gols em 18 contra 8,9 previstos; 83'–87' 39% contra 40%, odd 2,43). Validador (ressalvas no minuto do disparo, regras fixas): entradas com pico de lance isolado (pênalti ou salto de xG de 0,30+) acertaram 2 de 22 nas reais contra ~9 previstos, mas no replay a ressalva não é estável (descoberta +9 pts, conferência −15). Auditoria: das 39 entradas reais encerradas das regras 87 e 88, o replay repete 38 no mesmo minuto e não acha nenhuma a mais; a diferença (Rio Ave × Benfica) é a odd ao vivo vista entre duas fotos. **N de tentativas: 198.**
- **27/12/2026, especialista das regras Hack, 8ª rodada** (pedido do usuário; `scripts/hack_round8/`): replay em 557 jogos das regras 87 e 88 com volume sustentado (chute em 3 a 5 minutos distintos dos últimos 10, nenhum lance com mais de 50% do xG), versões mais soltas (odd mínima 1,40–1,60, sem pressão, janela larga, placar livre) e análise de 33 índices em tercis. **Nada passou.** A versão sem pressão, com janela larga e odd 1,50 dá ~5× mais alertas e 62% de acerto na 87, mas a casa previa 59% (ROI −3,7%); na 88, todas as soltas ficam abaixo da casa. Nas entradas ganhas, o jogo estava mais aberto (adversário mais ativo, time em foco com menos posse e menos vezes favorito); "posse ≤ 55%" na 87 cumpriu o critério na descoberta (+19,6 pts, p 0,035), mas foi escolhida depois de ver as médias e ficou −11,3 pts de 20/12 em diante. Regras inalteradas. **N de tentativas: 240** (42 configurações).
- **27/12/2026, Hack "jogo aberto" registrado pelo usuário** (`scripts/register_hack_open_game.py`): regras 97 (Over HT 22'–35': a 87 + time em foco que não é o favorito pelas odds pré-jogo; sem favorito conhecido não entra) e 98 (Over FT 78'–82': a 88 + posse do time em foco no jogo de até 55%), ao lado das 87 e 88, que seguem ativas. Campos novos no motor: `focus_not_favorite` e `max_possession_total` (`alerts.needs_favorite` decide quando ler o favorito). Critério: 100 entradas, lucro médio > 0 com p < 0,05 e acerto acima da casa; prazo 31/05/2027. Hipóteses escolhidas depois de ver as médias, não achados. **N de tentativas: 242.** 754 testes no backend.
- **27/12/2026, auditoria geral e cartões do elenco incompleto** (pedido do usuário; `scripts/resettle_card_roster.py`, autorizado pelo usuário): regras ao vivo ativas, 69 de 73 entradas reais iguais ao replay (as 4 diferenças são a odd vista entre fotos), nenhuma perdida; Diário, 730 de 730 liquidações reproduzidas; escanteios iguais ao CSV em 171 de 177 jogos. **Defeito:** o filtro de técnico/banco tirava cartões de jogadores quando a fonte mandava o elenco incompleto (51 jogos desde 27/11, sempre 1 ou 2 a menos). Agora `alerts.restore_by_team_stats` devolve os cartões até completar a estatística do time na foto final (o técnico segue fora). Recontados: 12 entradas do Diário (2 mudaram: #386 +0,94 → devolvida; #578 do método do usuário −1 → +0,67), 34 previsões da calibração, 6 entradas do estudo dos cartões contra a Pinnacle (sem ver resultado) e desvio anotado nele e no Diário de cartões (3 entradas, nenhuma mudou de resultado). Resultados congelados intactos. **N de tentativas: 242** (inalterado). 755 testes no backend.
- **28/12/2026, qualidade da coleta e aviso do notebook** (pedido do usuário): em 568 jogos desde 25/11, foto final em 98%, xG/chutes/escanteios/posse em 99–100%, odds ao vivo de gols e escanteios em 96%, gols dos eventos = placar em 99%; cobertura média de 85% dos minutos (a fonte pula 1 minuto em 5–8% das fotos); odds de cartões ao vivo não existem em várias ligas (League One/Two, Bélgica, Portugal, Turquia, Holanda, Japão, Conferência). **Causa das perdas:** 8 desligamentos por bateria crítica em um mês (25/11 a 27/12; o "coletor travado" de 29/11 foi a bateria) e o Wi-Fi caído de 27/12 22:51 a 28/12 10:25 (perfil em conexão manual; Sydney × Macarthur sem fotos). Com o ok do usuário: perfil MARQUES_5G em conexão automática; monitor do Windows (`ops/windows/host_monitor.ps1`, tarefa no login instalada por `install_host_monitor.ps1`) grava tomada, bateria e internet em `backend/data/host_status.json`, e o coletor avisa no WhatsApp (`services/host_status.py`): fora da tomada, bateria abaixo de 30%, de volta à tomada e queda de internet de 3+ min (avisada quando volta). A economia de energia da placa de Wi-Fi precisa de administrador (Gerenciador de Dispositivos, a cargo do usuário). 756 testes no backend.
- **28/12/2026, cantos asiáticos com sequência de escanteios** (`scripts/analyze_corners_round9.py`, pedido do usuário, exceção à pausa): replay das regras 96 (HT) e 90 (FT) sem a pressão, com 3+ escanteios do jogo em 10 min, 4+ em 15 min, os dois times com escanteio em 15 min e o jogo aberto das 97/98. **Nenhuma versão passou.** Sem condição nenhuma, a casa acerta o preço (HT 53% contra 51%, FT 49% contra 49%, em 168 e 292 entradas). A melhor, FT com 3+ em 10 min, ficou 56% contra 49% (45 entradas; descoberta +1 pt, conferência +9 pts com p = 0,15); a de 4+ em 15 min, a mais próxima dela, ficou abaixo da casa, sinal de ruído. "Os dois atacando" e o jogo aberto pioram. Regras inalteradas. **N de tentativas: 250.**
- **28/12/2026, levantamento: onde saem os escanteios no fim de cada tempo** (`scripts/survey_corner_windows.py`, pedido do usuário; só descritivo, sem odd, **fora do N**): 536 jogos no 1º tempo (36' ao intervalo) e 543 no 2º (83' ao fim). Sai pelo menos 1 escanteio em 72% e 70% das janelas. No fim do jogo, 44% dos escanteios da janela saem no acréscimo, e o time que perde bate 47%. O índice mais forte e estável: favorito perdendo no 83', 82% (88% até 11/12 e 79% depois), contra 63% com o favorito ganhando; vantagem de 2+ gols, 65%. No 1º tempo, 3+ escanteios nos últimos 10', 82% (73% e 85%), e poucos escanteios até o 36', 60%. Pressão, chutes e xG quase não separam. Falta o preço: a casa provavelmente já embute o favorito perdendo; virar regra exige pré-registro.
- **28/12/2026, favorito perdendo no fim contra a odd** (`scripts/analyze_corners_round10.py`, pedido do usuário): linha principal do asiático de escanteios até o fim, entrada no 83'–87', odd 1,70+, sem pressão. Sem condição: 42% contra 45% da casa (501 entradas, −69,6 u). **Favorito perdendo (L):** 102 entradas, 56 acertos contra 46,9 previstos (55% contra 46%), +10,4 u; descoberta +12 pts (p = 0,057), conferência +7 pts (p = 0,15): mesma direção nas duas partes, mas não cumpriu o critério (p < 0,05 na descoberta). Perdendo ou empatando (LD): 46% contra 45%, −18,6 u. Visto depois do levantamento: não é achado. **N de tentativas: 252.**
- **28/12/2026, regra 99 "Canto Asiático FT · favorito perdendo" registrada pelo usuário** (`scripts/register_corner_favorite_behind.py`): a partir da 90, entrada no 83'–87', favorito pelas odds pré-jogo perdendo (qualquer diferença; condição nova `focus_score: behind`), sem pressão, sem os escanteios de 5 min e sem aborto por gol; linha principal do asiático de escanteios até o fim, odd 1,70+, sem um a menos, uma por jogo. O replay com a regra exata repete as 102 entradas da 10ª rodada. Critério: 100 entradas, lucro médio > 0 com p < 0,05 e acerto acima da casa; prazo 31/05/2027. A 90 segue ativa. Candidata escolhida depois do levantamento, não achado. **N de tentativas: 253.** 757 testes no backend.
- **28/12/2026, levantamento: quando saem os gols no fim de cada tempo** (`scripts/survey_goal_windows.py`, pedido do usuário; só descritivo, sem odd, **fora do N**): histórico de 66.216 jogos (gols por faixa de 15 min: 76'–90' 17,6%, acréscimo do fim 5,4%) e 534/539 jogos gravados (30' ao intervalo e 75' ao fim). Sai gol em 42% e 52% das janelas; no fim, 25% dos gols da janela saem no acréscimo. O favorito marca 61–64% desses gols, e quem tem mais pressão 56–58% (perto do que a força dos times já dá). No 1º tempo nenhum índice é estável nas duas metades. No 2º tempo, estáveis: time que pressiona (55+) já ganhando, 71% (70% até 11/12 e 71% depois, 69 jogos); um time 55+ e o outro abaixo de 40, 62%; 3+ escanteios nos últimos 10', 66%; 3+ chutes no gol em 10', 64%; empate, 47%. Falta o preço: a odd de "mais um gol" ao vivo já embute boa parte disso; virar regra exige teste contra a odd e pré-registro.
- **28/12/2026, quem pressiona já ganhando contra a odd** (`scripts/analyze_goals_round11.py`, pedido do usuário): "mais um gol" na linha limite até o fim (base da regra 88), entrada no 75'–85', odd 1,40+, sem um a menos, uma por jogo, 566 jogos. Sem condição: 49% contra 52% da casa (551 entradas, −46,2 u); só pressão 55+: 49% contra 48% (−19,5 u). **G (pressão 55+ e ganhando):** 176 entradas, 52% contra 48% (92 acertos contra 84,0 previstos), +3,4 u; descoberta +5 pts (p = 0,21), conferência +4 pts (p = 0,17). **G70 (pressão 70+):** 128 entradas, 53% contra 48%, +3,2 u; p 0,18 e 0,25. Mesma direção nas duas partes, mas longe do critério; os 71% do levantamento a casa já embute em boa parte (preço médio 2,16). Não registrado como regra. **N de tentativas: 255.**
- **28/12/2026, regra 100 "Hack Over FT · pressiona ganhando" registrada pelo usuário** (`scripts/register_goal_pressing_ahead.py`): a partir da 88, entrada no 75'–85', time com pressão 55+ no minuto e ganhando (qualquer diferença; condição nova `focus_score: ahead`), sem o aborto por gol, "mais um gol" na linha limite até o fim, odd 1,40+, sem um a menos, uma por jogo. Replay da regra exata: 182 entradas, 52% contra 48% da casa, +3,6 u (6 a mais que a 11ª rodada, de jogos com os dois times 55+, em que a regra testa o outro lado). Critério: 100 entradas, lucro médio > 0 com p < 0,05 e acerto acima da casa; prazo 31/05/2027. A 88 segue ativa. Candidata escolhida depois do levantamento, não achado. **N de tentativas: 256.** 758 testes no backend.
- **29/12/2026, primeiras entradas das regras 98 e 99 e adversário com um a menos** (pedido do usuário; `scripts/analyze_red_opponent_round12.py`): em Melbourne Victory × Wellington Phoenix (1 × 2), as regras 88, 98, 90 e 99 entraram entre 78' e 83' e perderam (o Wellington com um a menos desde os 18'; Melbourne com 31 chutes, 12 escanteios e xG 4,0; a 99 perdeu por um escanteio). A posse de 44% do Melbourne não é troca de lados da fonte: os outros números batem (defesas × chutes no gol, cartões) e, em 566 jogos, posse e fração de chutes andam juntas (correlação 0,59); 14 de 97 mandantes com 70%+ dos chutes tiveram menos de 50% de posse. Replay das regras ativas (87, 88, 90, 96–100) separando a expulsão do adversário no minuto da entrada: 40 entradas, 55% contra 47% da casa, +1,9 u, contra 52% e 47% no resto (491): o adversário com um a menos não piora as regras; o jogo foi variância. (O resto mostra p = 0,002 na descoberta porque as regras 97–100 foram escolhidas olhando esse período.) **N de tentativas: 257.**
- **30/12/2026, sinal de vida do favorito na regra 99** (`scripts/analyze_corners_round13.py`, pedido do usuário depois de Brisbane Roar × Perth Glory: a 99 entrou aos 83' com o jogo parado, nenhum chute nem escanteio de 71' a 86', e perdeu). Replay da 99 em ~570 jogos com uma condição a mais sobre o favorito perdendo (a regra espera dentro da janela): 1+ chute ou escanteio em 10 min (V10), 2+ em 10 min, 1+ em 5 min e pressão acima de 0. Regra atual: 111 entradas, 55% contra 46% da casa, +11,9 u. V10: 105, 56% contra 46%, +14,1 u (descoberta p = 0,07, conferência p = 0,06); pressão > 0: 107, +13,6 u. As exigências mais fortes pioram (2+ em 10 min: +4,9 u). O filtro mínimo só tira as poucas entradas de jogo morto; nenhuma versão cumpriu o critério. Regras inalteradas. Monitor do notebook parado desde 28/12 às 19:23 (o Windows fechou a tarefa, código 0xC000013A), religado em 30/12 às 09:30. **N de tentativas: 261.**
- **30/12/2026, regra 101 "Canto Asiático FT · favorito perdendo · com vida" registrada pelo usuário** (`scripts/register_corner_favorite_alive.py`): a 99 mais a condição nova `min_activity_10` (1+ chute ou escanteio do time em foco nos últimos 10 min; a regra espera dentro da janela 83'–87'). Replay da regra exata: 106 entradas, 56% contra 46% da casa, +13,1 u (a 99: 111, +11,9 u). Critério: 100 entradas, lucro médio > 0 com p < 0,05 e acerto acima da casa; prazo 31/05/2027. A 99 segue ativa. Candidata, não achado. **14ª rodada** (`scripts/analyze_corners_round14.py`, pedido do usuário: "sem pressão 0 ou chute fica difícil"): o mesmo filtro nas outras regras ativas sem condição no minuto, Corrida 7 (92) e Corrida 9 (93), em 46'–52'. Na 92, corta metade das entradas (38 → 18) e o lucro cai de +8,4 para +5,0 u; na 93, de 61 para 24 e de +10,3 para +7,5 u: logo depois do intervalo, ficar sem chute é normal e as entradas cortadas também ganhavam. 92 e 93 inalteradas. As demais ativas já exigem pressão 55–70+. **N de tentativas: 270.** 759 testes no backend.
- **30/12/2026, proposta externa de motor de alertas avaliada e duas melhorias de registro** (pedido do usuário): a
  proposta ("modelo próprio ao vivo contra a odd, vantagem de 5%, Lay the Draw, atraso de 5–30 s") veio de uma sessão
  sem contexto. Veredito: faz sentido em parte. O núcleo já foi testado e reprovado em 20/12 (odd na justa do v2,
  N 183), e comissão, liquidez, saída e Lay the Draw pedem uma exchange, que não temos. Adotadas só como registro, fora
  do N e sem mudar regra (migração 0046):
  - `alert_events.model_p`: a chance do modelo ao vivo v2 em cada disparo (`live_model.model_chance`; só "mais um gol"
    até o fim ou o intervalo e próximo gol do time; vazio em escanteios e cartões);
  - `alert_blocks`: regra que cumpriu as condições mas não disparou pelo preço (sem odd, foto travada ou velha, mercado
    ausente, odd fora da faixa), uma linha por regra, jogo e motivo, com contagem, primeiro e último minuto, a odd vista
    e a chance do v2 (`alerts.record_block`).

  **N de tentativas: 270** (inalterado). 761 testes no backend.
- **31/12/2026, avisos só de gols** (decisão do usuário): as regras ao vivo de escanteios (90, 92, 93, 96, 99, 101), o
  Diário (cartões e escanteios), as regras pré-live e as múltiplas que não são de gols (valor, escanteios) seguem
  registrando entradas e contando nos critérios, mas **sem aviso** no WhatsApp nem no sininho
  (`domain/markets.ANNOUNCED_FAMILIES`). Avisam só as Hack de gols (87, 88, 97, 98, 100) e as múltiplas de gols
  (Time marca, Gols no jogo, Mais de 2,5). Regras, critérios e N inalterados (**270**). 763 testes no backend.
