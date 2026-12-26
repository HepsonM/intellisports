# Fase 9: observação no papel

Montada em 24/11/2026. Custo mensal: R$ 0. **Observação iniciada pelo usuário em 24/11/2026, às 15:41 de Brasília**
(protocolo versão 1, código `11ca52dd`). Relatório final a partir de 23/02/2027. **N de tentativas: 7.**

## 1. O que a observação mede

Nenhum componente passou no Avaliador (Fases 4 e 8). Por isso a observação não mede sinais: mede o que existe de fato,
com jogos e odds que ninguém viu antes.

| Pergunta | No N? | Critério |
|---|---|---|
| **Palpites e apostas no papel**: CLV por referência, ROI com IC, acertos | Não (descritivo) | CLV médio > 0 com p < 0,05 contra a Pinnacle (ou a média), com 100+ apostas |
| **A pressão prevê o próximo gol?** | **Sim, soma 1** | 60+ gols qualificados e teste z unilateral com p < 0,05 |
| **Regras de alerta**: gol nos 15 min seguintes contra o previsto | Cada regra já soma 1 ao ser criada | Descritivo |

**Duração:** 91 dias (3 meses, como o plano pede). O relatório final só pode ser gerado depois da data mínima e, uma
vez gerado, fica congelado (`observations.final_report`).

## 2. O teste da pressão (pré-registrado)

- **Amostra:** gols de jogos acompanhados a partir do início da observação. Gols contra e pênaltis perdidos ficam de
  fora. Santos × Grêmio, onde a lição foi vista, não entra.
- **Sem o próprio lance** (a lição de Santos × Grêmio): a pressão de cada time é calculada só com as fotos de até
  2 minutos antes do gol. A última foto usada precisa estar a até 6 minutos do gol.
- **Qualificado:** um time com 10 pontos ou mais de pressão a mais que o outro.
- **Base de comparação:** não é "50%", e sim o que o modelo ao vivo já previa para o próximo gol. Esse modelo usa a
  força dos times pelas odds pré-jogo sem margem e as expulsões até aquele minuto. Se o favorito pressiona mais e marca
  mais, isso não é mérito da pressão.
- **Estatística:** z = (gols do time pressionando − Σp) / √Σp(1 − p), unilateral.
- **Sem espiar:** a tela mostra só o tamanho da amostra até a regra de parada. A regra é a data mínima com 60 gols
  qualificados; sem 60 gols, o teste segue até 31/05/2027; abaixo disso, é inconclusivo.
- **Aprovado não é lucro.** Significa só que a pressão traz informação além da força dos times. Usá-la em apostas ao
  vivo exigiria outro pré-registro, contra as odds ao vivo.

## 3. Acompanhamento automático (a amostra da pressão)

Para não depender de alguém lembrar de clicar, o coletor acompanha sozinho um jogo por vez, por uma regra fixa.

**A regra:**
- o jogo começa a ser acompanhado quando a cota do dia da API-Football tem 70 requisições ou mais;
- o escolhido é o primeiro jogo das 5 ligas com apito entre 2 e 20 minutos atrás;
- a ordem é pelo horário do apito e, no empate, Premier League, La Liga, Serie A, Bundesliga, Brasileirão.

A escolha não olha nada do jogo além do horário, então não há viés de "escolher o jogo mais interessante". Os jogos
acompanhados à mão também entram na amostra.

**Custo:** ~60 requisições por jogo, dentro das 100 grátis por dia, o que dá cerca de um jogo por dia. Em 3 meses, isso
são uns 90 jogos e ~240 gols, dos quais se espera algo como 100 a 150 qualificados.

**Correção no ao vivo:**
- **Antes:** um jogo que nunca aparecia na lista ao vivo era procurado de novo a cada 2 minutos por até 3 horas, o que
  podia queimar a cota do dia.
- **Agora:** a busca desiste depois de 30 minutos, com no máximo ~15 requisições.

## 4. Coleta automática (`services/collection.py`)

O que antes dependia de um clique ou de um script agora roda no coletor (`worker-dev`):

| Tarefa | Quando | Custo |
|---|---|---|
| Calendário e placares (football-data.org) e **liquidação das apostas** | a cada hora | 5 requisições (grátis) |
| **Fechamento da Pinnacle** (OddsPapi) | 1×/dia, depois das 06:00 UTC, só nas ligas com jogos novos | 1 requisição da cota mensal por liga; histórico grátis |
| CSVs da temporada atual (football-data.co.uk: Betfair, média) | a cada 3,5 dias | 5 downloads, um a cada 4 s |

- **Saúde da coleta:** cada execução fica em `job_runs`, com a hora, se deu certo e um resumo, e aparece na tela.
- **Falhas:** uma falha grava só o código do erro, nunca o texto da fonte.
- **Cota da OddsPapi:** por mês, ~4 rodadas × 5 ligas mais as rodadas do meio da semana dão ~40 requisições, dentro
  das 250 (reserva de 50).
- **The Odds API:** as odds atuais continuam no clique, porque gastam créditos e só servem para registrar palpites.
- **Script:** `scripts/import_oddspapi_history.py` passou a usar as mesmas funções da coleta automática.
- **CSVs incrementais (corrigido em 24/11/2026):**
  - **Problema:** a primeira execução falhou. O importador regravava as odds de todos os jogos da temporada, e o
    TimescaleDB recusou descomprimir 291 mil linhas (limite de 100 mil).
  - **Correção:** na coleta automática, só são regravadas as odds de jogos novos ou com apito nos últimos 14 dias; as
    de jogos mais antigos, já gravadas, ficam como estão. O `DELETE` agora usa só a janela de horário dos jogos
    regravados, porque o TimescaleDB separa as partes pelo horário, não pelo jogo.
  - **Regravação completa:** continua no script, com `--force`.
- **Memória do coletor (corrigido em 24/11/2026):**
  - **Problema:** a primeira execução do fechamento carregava a lista completa de mercados da OddsPapi
    (`markets.json`, 22 MB), que em Python passava dos 256 MB do coletor. O processo era morto e reiniciava a cada
    ~12 s, sem registrar erro.
  - **Correção:** agora só as 49 linhas de handicap ficam num arquivo pequeno (`ah_lines.json`, 1,6 KB), e o limite do
    `worker-dev` subiu para 768 MB, porque o histórico de um jogo pode ter dezenas de MB de JSON.

## 5. Tela Observação (`/observacao`)

- **Antes de começar:** mostra o protocolo, com as perguntas, os critérios, a regra de parada e a regra de escolha dos
  jogos. O botão "Começar a observação" pede confirmação.
- **Durante:**
  - dias passados;
  - apostas por origem (todas, palpites, sinais), com CLV por referência e p, ROI com IC e acertos;
  - teste da pressão: só a amostra, com uma barra até 60 gols;
  - regras de alerta: gol em 15 minutos contra o previsto;
  - liga e desliga do acompanhamento automático;
  - coleta automática.
- **Na data mínima:** o botão "Gerar e congelar o relatório final".
- **Glossário:** termos novos "Observação no papel" e "Regra de parada".

## 6. Técnico

- **Migração 0011:**
  - `observations`: protocolo com hash, data mínima, acompanhamento automático e relatório final;
  - `job_runs`.
- **N:** `trial_count` soma as perguntas do protocolo com `counts_in_n`.
- **Testes (`test_observation.py`, 14):**
  - pressão sem o próprio lance nem fotos posteriores;
  - gol contra, pênalti perdido e foto velha fora da amostra;
  - expulsão muda o previsto;
  - o teste z compara com o modelo, não com 50%;
  - protocolo congelado, N + 1, relatório só depois da data mínima e congelado;
  - resultado escondido até a regra de parada;
  - regra de escolha do acompanhamento automático (ordem, cota, desligar);
  - desistir de achar o jogo em 30 minutos;
  - fechamento só de madrugada e só com jogos novos;
  - CSV idêntico pulado;
  - falha gravada sem texto da fonte;
  - linhas de handicap guardadas no arquivo pequeno;
  - importação incremental sem regravar odds antigas (em `test_football_data_co_uk.py`);
  - rotas.
- **Total:** 422 testes no backend; tipos, lint e Prettier do frontend passando.
- **Pendente na virada da temporada:**
  - em 2027, atualizar `CURRENT_BRAZIL_SEASON` em `services/leagues.py` quando o Brasileirão 2027 começar, para os
    CSVs e as importações olharem a temporada nova;
  - o calendário do football-data.org já segue a temporada atual sozinho.

## 7. Sportmonks grátis: ao vivo de todos os jogos da Premier League e da Bundesliga (24/11/2026)

**Plano grátis, verificado na API em 24/11/2026:**
- **Ligas:** Premier League, Bundesliga, Escócia e Dinamarca. Serie A, La Liga, Brasileirão e Champions voltam
  vazias. A Premier League e a Bundesliga não aparecem na página de planos e podem ser temporárias.
- **Limite:** ~180 requisições por hora para cada tipo de dado.
- **O que vem:**
  - placar e minuto;
  - eventos: gols, pênaltis, gols contra, cartões, substituições e VAR;
  - por time: posse, escanteios e amarelos;
  - **por jogador, ao vivo, ~50 dados:** chutes, chutes no gol, passes para finalização, toques, duelos, faltas,
    defesas e nota.
- **O que não vem** (a fonte responde 403): xG (pago: ~€ 15 o básico, só depois do jogo; ~€ 159 o ao vivo), Pressure
  Index, trends, escalação provável e previsões.

**Integração (`services/sportmonks.py`, migração 0012):**
- **Consulta:** uma requisição `/livescores` com as duas ligas traz todos os jogos. Ela é feita uma vez por minuto e
  só quando o calendário tem jogo dessas ligas na janela, o que dá ~110 requisições por jogo, dentro do limite.
- **Estatísticas do time:** os chutes e os chutes no gol são a soma dos jogadores. O xG e os chutes de dentro da
  área ficam ausentes, nunca zerados.
- **Pareamento:** com o calendário por liga, horário e nome; os apelidos ficam em `team_aliases`.
- **Gravação:** fotos e eventos guardam a fonte (`source`), e os jogadores ficam em `live_players`. O
  acompanhamento da Sportmonks não ocupa a vaga da API-Football.
- **Separação das fontes:**
  - o teste da pressão **v1 lê só a API-Football**;
  - a tela e os alertas leem uma fonte por vez (misturar fontes inventaria saltos nas estatísticas acumuladas);
  - os alertas valem nos jogos da Sportmonks.
- **Tela Ao vivo:** "Ver (automático)" nos jogos das duas ligas, um seletor de fonte quando há as duas, e a tabela de
  jogadores.
- **Testes (`test_sportmonks.py`, 6):**
  - leitura e soma dos jogadores;
  - token no cabeçalho;
  - fim do jogo sem fotos nem avisos repetidos;
  - nenhuma consulta sem jogo na janela;
  - reserva do limite;
  - v1 sem dados da Sportmonks;
  - tela com uma fonte só.

**Fontes avaliadas e descartadas no mesmo dia:**
- **Betfair Developer:** exige conta de apostas. Usar proxy violaria os termos e as regras do projeto.
- **thebet365api.com:** não oficial; revende preços da bet365 lidos de agregadores, sem autorização da bet365. É
  "revendedor de dados de casas", e só traz odds.
- **GoalCodex:** base de gols atualizada uma vez por dia, sem ao vivo e sem API.
- **sportsapi.com:** um diretório de APIs, não um fornecedor; bloqueia leitura automatizada.


## 8. API-Football Pro: todos os jogos de 11 competições (24/11/2026)

Assinatura do usuário: Pro, US$ 16/mês mais impostos (~R$ 100), 7.500 requisições por dia, sem renovação automática
(válida até 25/12/2026). A mesma chave do cofre passou para o Pro; o IP das chamadas é o da casa do usuário, sem
nuvem, VPN ou proxy (conferido no painel da API-Football).

**Competições** (ids conferidos na fonte): Premier League 39, Serie A 135, La Liga 140, Bundesliga 78, Brasileirão 71,
Champions 2, Liga Europa 3, Championship 40, Copa do Brasil 73, Libertadores 13 e Série B 72. Todas com estatísticas
(xG incluído), eventos e escalações; a Copa do Brasil não tem odds na fonte.

**Coletor** (`services/live_feed.py`, só com plano pago; com o grátis volta o modo de um jogo por vez):

- agenda a cada 6 horas (2 requisições): jogos de hoje e de amanhã. Nas 5 ligas, pareia com o calendário; nas outras,
  cria o jogo, pareando os times pelos apelidos de todas as fontes (nome oficial do football-data.org incluído) ou
  criando um time novo quando não há par seguro;
- uma volta por minuto com jogo na janela: uma requisição `ids=` para até 20 jogos (placar, eventos, estatísticas com
  xG), 1 segundo entre requisições, regras de alerta em cada foto;
- odds pré-jogo (Pinnacle e média das casas) até 1 hora antes do apito, 1 requisição por jogo, guardadas em
  `prematch_odds` (migração 0013) **só para a força dos times no modelo ao vivo**; nunca viram preço de aposta;
- cuidados do artigo da API-Football sobre IPs compartilhados: ritmo fixo, recuo no 429 (2, 4, 8 e até 16 minutos,
  com aviso), reserva de 5% da cota do dia (375) e um coletor só;
- o plano é lido do limite diário que a fonte informa; informação com mais de 12 horas não vale (a assinatura pode ter
  vencido ou começado).

**Protocolo v1 inalterado:** a amostra continua sendo o jogo escolhido pela regra (um por vez). Mudou só a fonte das
fotos desse jogo (agora uma por minuto, do coletor) e a força dos times, que passa a usar as odds pré-jogo da
API-Football quando a The Odds API não tem foto. Nenhuma das mudanças olha resultado.

**Gasto esperado:** ~2 a 3 mil requisições num sábado cheio, bem abaixo das 7.500.

**Primeira agenda:** 33 jogos ligados (31 criados, 2 do Brasileirão pareados). Cinco times de copa ficaram duplicados
antes da melhora do pareamento (Manchester United, Bayer Leverkusen, Atletico Madrid, Real Sociedad e Celta Vigo,
criados como "World"); só afeta o nome e o histórico na tabela de frequências.

## 9. Backup e Git (25/11/2026)

- **Git:** primeiro commit em 25/11/2026, pedido pelo usuário, com o pre-commit passando (gitleaks sem achados;
  valores falsos de teste marcados com `gitleaks:allow`). Sem repositório remoto: o código ainda está em um disco só.
- **Backup diário** (serviço `backup` do Compose): `pg_dump -Fc` às mesmas horas do primeiro, em `./backups`
  (fora do Git), guardando os 7 mais recentes; o arquivo só ganha o nome final se o dump terminar sem erro (falha em
  `backups/ultimo-erro.txt`). O primeiro tinha 32 MB e 171 tabelas com dados.
- O backup contém o cofre de credenciais, **cifrado**: sem a chave mestra do `.env`, as chaves não são legíveis. Guardar
  a cópia do `.env` separada do backup.
- **Restaurar** (TimescaleDB exige o pré e o pós-restauro), num banco vazio:

  ```
  docker compose exec db psql -U $POSTGRES_USER -d postgres -c "CREATE DATABASE restaurado"
  docker compose exec db psql -U $POSTGRES_USER -d restaurado -c "CREATE EXTENSION timescaledb; SELECT timescaledb_pre_restore();"
  docker compose exec backup pg_restore -h db -U $POSTGRES_USER -d restaurado --no-owner /backups/<arquivo>.dump
  docker compose exec db psql -U $POSTGRES_USER -d restaurado -c "SELECT timescaledb_post_restore();"
  ```

## 10. Quadro ao vivo e odds ao vivo (25/11/2026)

- **Quadro de vários jogos** (`GET /api/live/board`, `components/live/live-board.tsx`): duas linhas por jogo (mandante
  e visitante), minuto, placar, xG, chutes, chutes no gol, escanteios, momento dos últimos 20 minutos (barras para cima
  e para baixo) e pressão agora; filtro por competição e ordem por pressão. A chama (pressão de 50+ por 5 minutos) é
  só descrição, não sinal nem alerta. Referência de qualidade indicada pelo usuário: CornerPro e Sofascore, sem copiar
  visual nem dados.
- **Atraso medido no Pro (Champions de 25/11):** minuto da fonte em sincronia com o relógio e gols aparecendo 0 a 1
  minuto depois do lance; ~100 fotos por jogo.
- **Odds ao vivo** (decisão do usuário, opção A): `/odds/live` (1 requisição por minuto com jogo nosso em andamento),
  gravadas em `live_odds` (migração 0015) só dos nossos jogos: resultado, próximo gol e linha principal de gols, sem
  mercados suspensos. **A fonte não diz a casa; pelo formato (odds fracionárias, nomes dos mercados) é provavelmente a
  bet365, sem confirmação.** Uso só para estudo: nunca viram preço de aposta no papel nem são publicadas.
- **Painel do jogo:** cartão "Mercado ao vivo × modelo" com a odd, a probabilidade do mercado sem margem e a do modelo
  ao vivo. Primeiras medidas: margem de ~7% no resultado e ~12% no próximo gol; o modelo ao vivo ficou a 1–3 pontos do
  mercado (Inter × Stuttgart, minuto 11).
- **Pergunta que essas odds permitem testar** (exige pré-registro novo, +1 no N): quando a pressão está alta, a odd do
  próximo gol ainda paga mais do que deveria, depois da margem?

## 11. Alertas com mercado, Diário, replay e laboratório adaptativo (25/11/2026)

Decisão do usuário: só a API-Football (nenhuma fonte paga nova); índice e alertas próprios, provados contra o mercado.

- **Alertas** (`services/alerts.py`):
  - **condições do time em foco:** pressão sustentada, chutes, chutes no gol, escanteios e xG (10 min), posse (5 min),
    vermelho e Forte Pressão;
  - **mercado-alvo:** próximo gol, mais gols na linha, próximo escanteio ou mais escanteios na linha asiática;
  - **no disparo,** a odd ao vivo do minuto (travada ou velha não vale) e a chance sem margem ficam gravadas;
  - **liquidação:** próximo gol pelos eventos; próximo escanteio pelas fotos (dois escanteios entre fotos contam como
    devolvida); linhas pela liquidação asiática do Avaliador.
- **Regras-modelo:** 7 leituras comuns de analistas (4 de gols e 3 de escanteios), registradas a pedido do usuário e
  marcadas como não testadas.
- **Diário** (`/diario`): cada disparo vira uma entrada simulada de 1 unidade; resultado por regra e lucro acumulado.
- **Replay** (`services/replay.py`): reprocessa regras minuto a minuto nos jogos gravados, só com o que se sabia em cada
  minuto; cada variação nova soma no N (`rule_explorations`).
- **Laboratório adaptativo** (`services/lab.py`): variações → treino no passado → 3 candidatas congeladas → validação
  só em jogos novos → aprovação com correção pelos candidatos → promoção. Protocolo congelado com hash por ciclo.

## 12. Pré-live, catálogo de regras, redesenho e menus de navegação (26/11/2026)

- **Regras pré-live** (`services/prelive.py`) e **backtest oficial** (`services/prelive_backtest.py`, ~14.900 jogos
  europeus desde 2016/17): as 4 regras-modelo foram reprovadas ou ficaram sem amostra; CLV negativo em todas.
- **Catálogo de regras** a partir de pesquisa pública (CornerPro, InPlayGuru, Bet Angel, FootyStats): mercados limite,
  cantos asiáticos e corrida aos N escanteios; janelas curtas (32'–intervalo, 81'–fim). Nenhuma fonte publica
  desempenho verificável. N = 32 depois do catálogo.
- **Redesenho em 11 etapas** (plano de um agente de design): navegação lateral e inferior, "Parar tudo" sempre visível,
  Ao vivo em lista e detalhe, regras em tela própria, Diário e demais telas em abas na URL, Painel, busca Ctrl+K,
  esqueletos de carregamento, cartões no celular.
- **Ao vivo detalhado:** toque no jogador abre o cartão do momento (números, nota, lances com minuto e link para o
  perfil); linha do tempo de eventos com ícones e intervalo; campo em pé no celular.
- **Menus Competições, Clubes e Jogadores** (`services/explore.py`, `api/explore.py`, migração 0021): classificação,
  jogos e médias por competição; forma, frequências, jogos e elenco por clube; busca e perfil de jogador. Banco grátis;
  API-Football só quando a tela abre, com cache (`api_cache`: classificação 3 h, elenco 7 dias, jogador 12 h, busca
  7 dias).

## 13. Qualidade da coleta ao vivo (26/11/2026)

- **Histórico dos times de copa** (`services/team_history.py`, migração 0020, tarefa `team_history` a cada 6 h): times
  das próximas 48 h sem 10 jogos em casa ou fora no banco recebem os últimos 20 jogos de qualquer competição (gols dos
  90 minutos). Frequências e pré-live completam a amostra sem contar o mesmo jogo duas vezes. Na Liga Europa de 26/11,
  a amostra passou de 0 para 8–10 jogos por time.
- **Times duplicados:** o coletor das copas só procurava par nas 5 ligas; 11 clubes viraram registro "World" duplicado
  (Beşiktaş, Benfica, PSG, Sporting...). Juntados com autorização do usuário (`scripts/merge_cup_teams.py`); a busca de
  par passou a incluir França, Holanda, Portugal e Turquia.
- **Jogo interrompido:** os estados INT e SUSP eram tratados como encerrados e o coletor desistia do jogo (Beşiktaş ×
  Hapoel parou no minuto 39; voltou no 85 depois da correção). Agora são pausa: o coletor continua perguntando, sem
  gravar a foto da pausa.
- **Eventos seguem a fonte:** o coletor só acrescentava eventos; gol anulado e substituição renumerada ficavam no banco
  (7 de 23 jogos com gols a mais que o placar, o que contaminaria o teste da pressão e a medição das regras de gol).
  Agora a lista da fonte manda; os 23 jogos foram ressincronizados (`scripts/resync_live_events.py`: 125 eventos
  retirados). Gol que a fonte retira sem pôr outro do mesmo time a até 3 minutos vira "gol anulado" (tipo VAR, não
  conta como gol) e aparece na linha do tempo.
- **Gol contra:** a API-Football põe o lance do lado do time beneficiado (o jogador é do outro time).
- **Escanteios omitidos:** a fonte tira o campo de escanteios das fotos enquanto está zerado; com as outras
  estatísticas presentes, a ausência vale 0 (os alertas já tratavam assim).

## 14. Escanteio nos 10 primeiros minutos (26/11/2026)

- **Coleta** (sem custo extra, na consulta de odds pré-jogo ~1 h antes do apito): mercado "Corners. total between 0
  and 10m" (mais/menos 0,5; quase só a Bet365 cota, margem ~7%) e as linhas de escanteios da Pinnacle no jogo e no 1º
  tempo.
- **Resultado** pelas fotos minuto a minuto (`services/early_corners.py`); escanteio na virada do minuto 10 ou fotos
  faltando no começo = indefinido, fora da conta. Nos 23 jogos já gravados antes da coleta da odd: saiu escanteio até
  os 10' em 10 de 21.
- **Estimativa independente:** λ (escanteios esperados no jogo) pela linha mais equilibrada da Pinnacle sem margem
  (Poisson); chance de pelo menos um até os 10' = 1 − e^(−m·λ·10/90).
- **Cartão descritivo** na tela Frequências.
- **Protocolo pré-registrado pelo usuário em 26/11/2026, 17:55 de Brasília** (código `cabf7634`,
  `services/early_corners_protocol.py`, aba "Escanteio 10'" da Observação). **N de tentativas: 33.**
  - calibração nos primeiros 100 jogos válidos, sem apostas: fator m que iguala a média das estimativas à frequência
    real (sem isso, o ritmo uniforme puxaria sempre para o "mais");
  - teste nos 300 jogos seguintes: 1 unidade no lado em que a estimativa difere da chance da casa sem margem em 5
    pontos ou mais, à odd média gravada;
  - aprovação: lucro médio por aposta > 0, teste t unilateral p < 0,05, com 100+ apostas; resultado escondido até
    fechar a amostra e congelado depois; prazo 31/05/2027 (senão, inconclusivo);
  - sem CLV: só uma odd por jogo nesse mercado.

## 15. Pressão contra a odd ao vivo do próximo gol (26/11/2026)

- **Protocolo pré-registrado pelo usuário em 26/11/2026, 18:33 de Brasília** (código `e4d1483c`,
  `services/pressure_odds_protocol.py`, aba Pressão da Observação). **N de tentativas: 34.**
- **Pergunta:** quando um time sustenta pressão de 50+ por 5 minutos, ele marca o próximo gol mais vezes do que a odd
  ao vivo paga? A pressão v2 compara com o nosso modelo; esta, com o preço do mercado.
- **Regra congelada,** rodada pelo replay em cada jogo encerrado depois do registro (cada jogo uma vez): minutos 15 a
  85, qualquer placar, uma entrada por jogo (o primeiro minuto em que a condição vale e há odd), próximo gol do time que
  pressiona à odd ao vivo do minuto.
- **Amostra e critério:** as primeiras 300 entradas com odd e resultado; lucro médio > 0, teste t unilateral p < 0,05;
  resultado escondido até lá e congelado depois; prazo 31/05/2027. Não é independente da pressão v2.
- **Regras não disparam sem preço** (mesmo dia, pedido do usuário): ao vivo e no replay, sem odd do mercado-alvo a
  regra espera o minuto seguinte.

## 16. Regras desligadas, modelos de contagem e tela Linhas (27/11/2026)

- **Diário (72 entradas decididas em 20 jogos):** acerto de 47% contra 53% que o mercado previa, ROI de −19%. Nenhuma
  regra mostrou vantagem; o que se via era a margem das odds ao vivo (~8%). Por decisão do usuário ("gerar por gerar não
  vai ter consistência"), **as 19 regras foram desativadas**: continuam registradas e no N; os protocolos seguem.
- **Cartões como a casa conta:** amarelo vale 1, vermelho vale 2 (o segundo amarelo aparece como amarelo + vermelho e
  soma 3). Cartão de técnico não conta: o evento traz o nome completo e o elenco da foto, o abreviado ("A. Galeano"),
  então o filtro compara as palavras do nome. Medido pela linha da casa minuto a minuto (ela pulava 2 a cada vermelho).
- **Histórico da API-Football numa tacada só** (`services/api_football_history.py`): árbitro de 12 ligas e
  estatísticas e cartões do Brasileirão 2012–2026 (estatísticas só desde 2015). Cache em gzip
  (`data/raw/api_football`, 16 MB): rodar de novo não gasta cota. Para no piso de 2.500 requisições do dia (o ao vivo
  gasta ~650 num dia de Champions). Só preenche campos vazios; estatística ausente nos dois times fica vazia, não zero.
- **Duplicados de times:** nasciam porque o coletor reconhecia times pelo nome. Agora usa primeiro o código da
  API-Football; `scripts/find_duplicate_teams.py` acha duplicados pela prova dos jogos (data e placar). Juntados:
  Atletico Goianiense, Sheffield Utd e Stoke City.
- **Molde de contagem** (`forecasting/counts.py`): média da liga, times a favor e contra, estilo feito e sofrido
  (faltas ou chutes), árbitro (nomes unificados) e confronto direto; regressão de Poisson e binomial negativa; só jogos
  de datas anteriores. Copa sem histórico próprio usa a média das ligas nacionais dos dois times.
- **Avaliação em walk-forward** (48.656 jogos fora da amostra, 2019–2026; `scripts/evaluate_count_model.py`), ganho
  sobre a média da liga: cartões ~3% (árbitro é o fator mais forte), chutes no gol 2,9% (Europa), escanteios no jogo
  1,1%. Todos bem calibrados. Revisão dos escanteios (`scripts/explore_corners_model.py`): o total fica no teto (1,3%
  com mando e mercado), mas **os escanteios de cada time** ganham 8,7% (mandante) e 8,0% (visitante) com a força
  relativa do mercado (`forecasting/team_counts.py`, `scripts/evaluate_team_corners.py`).
- **Chutes no 1º tempo descartados:** a API-Football só tem estatística por tempo desde 2024/25 e não tem esse mercado.
- **Odds antecipadas** (tarefa `early_odds`, a cada 3 h, fonte `api_football_early`): jogos das próximas 48 h, agenda de
  3 dias. A foto de 1 h antes (protocolos e modelo ao vivo) fica intocada. Linhas por casa gravadas: cartões, escanteios,
  chutes no gol e escanteios do mandante e do visitante.
- **Telas:** Linhas (`/linhas?m=…&id=…`; projeção, odd justa, linha de valor no mais ou no menos, escada modelo × casa,
  gráfico com L5/L10/L20/temporada/confronto direto, médias dos times, árbitro, explicação dos fatores) e Odds de valor
  (`/odds-de-valor`, todos os mercados e os dois lados). "Valor" só acima de +5 pontos com odd 1,40–5,00. Painel com o
  cartão "Protocolos em andamento" (só o andamento, nunca o resultado).

## 17. Protocolos de valor das linhas (27/11/2026)

Registrados pelo usuário (aba "Valor das linhas" da Observação; `services/line_value_protocol.py`; tarefa `line_value`
a cada 15 min, sem requisição):

| Protocolo | Casa | Registro (Brasília) | Código |
|---|---|---|---|
| Cartões no jogo | Pinnacle | 27/11 16:39 | `712fe3fc` |
| Chutes no gol no jogo | Bet365 (única com o mercado) | 27/11 17:30 | `7a82b108` |
| Escanteios do mandante ou do visitante | Pinnacle | 27/11 20:14 | `570135ac` |

- **Regra comum:** uma entrada por jogo (nos escanteios por time, somando os dois times), a linha e o lado de maior
  diferença entre o modelo e a casa sem margem, com +5 pontos e odd 1,40–5,00; decisão congelada até 70 minutos antes
  do apito com a última foto antecipada; liquidação 3 h depois do apito; CLV contra a foto de 1 h antes.
- **Amostra e critério:** 300 entradas; lucro médio > 0 (t unilateral, p < 0,05) **e** CLV médio > 0; resultado
  escondido até lá; prazo 31/05/2027. **N de tentativas: 37.**
- **Limitação vista nas primeiras entradas:** o CLV deu +0,0%. A foto de decisão fica de 1 a 4 h antes do apito e a de
  "fechamento" a 1 h; nesse intervalo as casas quase não mexem nesses mercados. O lucro é o critério que decide. Um CLV
  que meça de verdade exige outro protocolo (decidir com a odd de 24 a 48 h antes), que somaria no N.
- **Lição:** depois de mudar o leitor de odds, reiniciar o coletor antes da coleta seguinte (a rodada das 18:25 saiu
  sem os escanteios por time e foi refeita à mão, 50 requisições).

## 18. Todos os mercados e Diário pré-live (28/11/2026)

Pedido do usuário: "se vale para o ao vivo, vale para o pré-live", e todos os mercados possíveis.

- **Mercados por time** (`lines.TEAM_BASES`): escanteios, cartões e gols do mandante e do visitante, no mesmo molde
  (`forecasting/team_counts.py`: times, mando, estilo e força relativa do mercado). Projeção dos 7 dias com pico de
  352 MB (antes 427 MB com só os escanteios): o treino vai para arrays compactos (`team_counts.iter_rows`).
- **Mercados por placar** (`forecasting/grid_markets.py`, `services/grid_lines.py`): da matriz "mandante i ×
  visitante j" saem handicap asiático (com devolução e quarto de linha pela liquidação do Avaliador), 1x2, dupla
  chance, ambos marcam e mais/menos de gols. Chance efetiva com devolução = ganha / (ganha + perde).
- **Dependência entre os dois times** (fator de domínio σ, escolhido em 2019–2021 e avaliado em 2022–2026,
  `scripts/evaluate_corners_handicap.py`):

  | Base | Correlação dos resíduos | σ | Ganho sobre a média de mando (fora da escolha) | Calibração |
  |---|---|---|---|---|
  | Escanteios | −0,19 | +0,15 (opostos) | 1x2 5,2%, handicap 6,7% | boa (até 1,4 ponto) |
  | Gols | — | −0,40 (juntos) | 1x2 6,9%, handicap 10,4% | boa; o favorito forte é subestimado em 2–4 pontos |
  | Cartões | — | −0,60 (no limite da grade) | 1x2 1,5%, handicap 2,1% | mandante superestimado em 1–3 pontos |

- **Odds novas** (`live_feed.EXTRA_BETS`): cartões e gols por time, gols mais/menos (todas as linhas), handicap,
  resultado, dupla chance, ambos marcam, handicap e 1x2 de escanteios, handicap de cartões.
- **Diário pré-live** (`services/prelive_journal.py`, tabela `prelive_journal`, migração 0026, tarefa a cada 15 min,
  tela `/diario-pre`, origem "Diário pré-live" em Entradas): o candidato de valor de cada mercado vira entrada de 1
  unidade, congelada até 70 min antes do apito na foto antecipada, liquidada pela regra da casa (prorrogação =
  anulada), CLV contra a foto de 1 h antes. Descritivo: fora da banca, do Agente de Risco e do N.
- **Fora do diário:**
  - em estudo (cartões, escanteios, chutes no gol, escanteios por time): mostrar o resultado revelaria o placar
    guardado dos estudos;
  - em calibração: gols mais/menos (56 de 76 candidatos no "menos" das linhas altas), cartões por time (quase todos
    no "menos") e handicap de cartões (mandante superestimado). Candidatos num lado só são viés, não valor.
- **Primeira leitura (não é achado):** 591 lados "com valor" na semana. Valor demais contra a Pinnacle quer dizer,
  antes de tudo, que o modelo erra; o diário vai mostrar isso com números.

### 18.1 Correção do diagnóstico e calibração contínua (28/11/2026, manhã)

- **O σ negativo de gols e cartões estava errado para os totais** (`scripts/diagnose_totals.py`, 2022–2026): ele foi
  escolhido pelo 1x2 e pelo handicap e alargava demais o total (gols mais de 0,5: 88,9% previsto × 92,8% real com
  σ −0,4). Com σ = 0, o total bate com a realidade em todas as linhas (gols mais de 4,5: 13,6% × 13,6%; cartões mais
  de 4,5: 46,6% × 46,1%) e os cartões de cada time também (até 1 ponto). Gols e cartões voltaram a σ = 0.
- **"Candidatos num lado só" não prova viés do modelo:** o modelo pode bater com a realidade e a casa puxar um lado.
  O critério passou a ser o modelo contra o resultado real. Gols mais/menos e cartões por time voltaram ao diário;
  só o handicap de cartões segue em calibração (mandante superestimado em 1–3 pontos).
- **Calibração contínua** (`services/calibration.py`, migração 0027, tarefa diária `calibration`, seção na tela
  Diário pré-live): registro de previsões em todas as linhas com preço no momento da decisão, liquidação depois do
  jogo, correção no logit por mercado com 300+ previsões liquidadas (só jogos passados, janela de 2.000, limite de ±1),
  aplicada dali para frente no quadro de valor e no diário; cada ajuste fica gravado em `calibration_shifts`.

### 18.2 Resultado por entrada nos estudos (28/11/2026, 11:00 de Brasília)

Decisão do usuário: cada entrada de estudo mostra o ganhou/perdeu assim que liquida; o total do estudo (lucro, acerto,
p) segue guardado até a regra de parada. É um desvio do registro, anotado em `result.deviations` de cada estudo em
andamento (cartões, chutes no gol, escanteios por time, pressão contra a odd ao vivo). O tamanho fixo (300) não muda:
ver as entradas não muda quando o estudo termina.

### 18.3 Árbitro nos cartões por time e fator comum (28/11/2026, tarde)

- **Árbitro** no modelo de cartões por time (`team_counts.features(referee=True)`, mesma conta do total: média de
  cartões por jogo do árbitro, nome unificado, encolhida com 10 jogos de prior, ÷ média da liga, só jogos anteriores).
  Walk-forward 2019–2026 (`scripts/seed_cards_calibration.py`): desvio de Poisson do mandante 1,2088 → 1,2008 e do
  visitante 1,1900 → 1,1800 (~0,7%). No handicap quase nada muda: o árbitro sobe os dois lados juntos.
- **Handicap de cartões:** o erro não é deslocamento (a correção no logit ajustada em 2019–2021 quase não mexe), e sim
  inclinação: o modelo espalha demais a diferença (−1,5: 20,4% × 17,3% real; +1,5: 72,0% × 74,2%).
- **Fator comum que mantém a variância de cada lado** (`grid_markets.matrix` com σ < 0: a parte comum sai do α
  próprio). Cartões com σ −0,2 ≈ √ln(1 + α): totais melhores nas pontas (mais de 7,5: 11,9% × 12,3%), handicap um
  pouco melhor (linha 0: 43,8% × 42,2%). O handicap de cartões segue em calibração.

## 19. Pré-registro do CLV 24 a 48 h antes (28/11/2026)

Registrado em 28/11/2026, 14:33 de Brasília (código `eeb7e19a`, `services/clv_protocol.py`, chave
`clv_early_pinnacle_v1`), com autorização do usuário para registrar estudos. **N de tentativas: 38.**

- **Por quê:** nos estudos de valor das linhas, a decisão fica 1 a 4 h antes e o fechamento a 1 h; a casa quase não
  mexe nesse intervalo e o CLV fica em zero. Aqui a decisão é na primeira foto antecipada entre 48 e 24 h antes.
- **Regra:** só Pinnacle, todos os mercados que ela precifica (linhas e matriz dos dois times), menos os em
  calibração; chance do modelo com a correção de calibração em vigor; em cada mercado, o lado com +5 pts e odd
  1,40–5,00 de maior diferença; uma decisão por jogo.
- **CLV:** odd tomada × chance sem margem da Pinnacle na foto de 1 h antes, mesma linha e lado − 1 (o CLV bruto, odd
  tomada ÷ odd de 1 h antes − 1, fica junto).
- **Aprovação:** CLV médio > 0 com teste t unilateral p < 0,05 em 300 entradas com fechamento; lucro só descritivo;
  prazo 31/05/2027. Cada entrada mostra o resultado; o total fica guardado até a regra de parada.
- **Atenção:** as entradas se sobrepõem às dos estudos de valor das linhas e do diário (mesmos jogos e mercados); não
  são testes independentes.
- **Primeira rodada:** 9 jogos decididos, 19 entradas.

### 19.1 Campo neutro (28/11/2026)

Final de jogo único (Libertadores, Champions, Liga Europa; a fonte manda a fase "Final") fica marcada como neutra
(`matches.neutral`, migração 0029, `live_feed.is_neutral`). No modelo por time, os dois lados recebem a média entre
mando e visita da liga e os fatores "neste mando" ficam neutros; os mercados da matriz se ajustam sozinhos. Primeiro
caso: Palmeiras × Estudiantes, final da Libertadores em Montevidéu (escanteios do Palmeiras 5,97 → 5,42, do
Estudiantes 4,09 → 4,56; as escolhas de escanteios passaram do Palmeiras para o Estudiantes).

## 20. Múltiplas pré-live (28/11/2026)

Pedido do usuário: "até 3 jogos seguros, próximos dos horários", para validar múltiplas de gols, vitória e
escanteios. Tela `/multiplas` (menu Estudo), `services/multiples.py`, tabela `multiples` (migração 0030), tarefa junto
do diário (a cada 5 min). Estudo: fora da banca, do Agente de Risco e do N; sem notificação (regra 5).

- **Não existe múltipla segura:** a tela mostra a chance combinada do modelo e a da casa sem margem; a margem se
  multiplica (~5% por perna vira ~15% na múltipla).
- **Regra:** pernas de jogos diferentes, apito dentro de 3 h; gols = mais de 1,5 ou 2,5; vitória = mandante ou
  visitante; escanteios = mais de X; cada perna com 70%+ pelo modelo (com a correção de calibração), odd 1,15–1,70 e
  modelo não abaixo da casa; em cada família, 3 jogos (senão 2) com a maior chance combinada e odd total 1,40+;
  registrada 70 min antes do primeiro apito (foto antecipada); antes disso, prévia.
- **Liquidação:** perde quando uma perna perde; ganha com todas; "mais de" garantido ao vivo conta na hora; perna
  anulada sai da conta.
- **Primeira leitura (28/11, 15:44):** 21 jogos nas 24 h seguintes; só 2 pernas de gols, 2 de vitória e nenhuma de
  escanteios passaram (a maioria cai na odd fora de 1,15–1,70 ou no modelo abaixo de 70%). Prévia: vitória com
  La Coruña × Barcelona (Barcelona) e Roma × Monza (Roma), odd 1,44, modelo 65% × casa 62%.

### 20.1 Regra v1 das múltiplas: valor (28/11/2026, 15:57, antes da primeira registrada)

Pedido do usuário ("pode ser 2 ou 3 jogos, o que importa é ter odds justas de valor"). A primeira prévia (vitória:
Barcelona e Roma, odd 1,44) era provável mas mal paga: odd justa pelo modelo 1,54, valor −6,4%. Nenhuma múltipla tinha
sido registrada, então a regra foi trocada sem contaminar o registro:

- perna: chance do modelo 55%+, pelo menos 3 pontos acima da casa sem margem, odd 1,25–2,30; gols e escanteios nos dois
  lados (mais e menos, linhas X,5; gols 1,5–3,5), vitória mandante ou visitante; a perna de maior valor esperado;
- múltipla: 2 ou 3 jogos em 3 h, valor esperado pelo modelo de +10% ou mais, odd total 1,60–8,00; a de maior chance
  combinada; a tela mostra a odd justa (1 ÷ chance combinada) e o valor.
- Primeiras prévias: gols (Celta × Villarreal e Dortmund × Leverkusen, menos de 3,5; odd 2,46, justa 2,24, +10%) e
  escanteios (Freiburg × Leipzig e La Coruña × Barcelona, menos de 10,5; odd 2,64, justa 2,33, +13%).

## 21. Teste no histórico do modelo de gols por time (28/11/2026)

Pedido do usuário (resposta rápida em vez de meses). Modelo 4 (`forecasting/team_goals.py`: o molde da tela Linhas
em walk-forward jogo a jogo; teste de que calcula as mesmas variáveis do lote), pré-registrado em
`backend/trials/modelo_4_gols_por_time.json` antes de rodar, nas mesmas ligas, temporadas e regra dos modelos 1 a 3.

**Reprovado.** 1.491 apostas em 2018/19–2025/26; CLV contra a Pinnacle −5,2% (75% das apostas com CLV negativo,
p = 1,0); ROI −6,7% (IC −12,9% a −0,5%); banca quebrada (queda máxima 99,5%). Log loss pior que a média do mercado de
sexta e que a Pinnacle no fechamento, no 1X2 (0,9711 × 0,9675 × 0,9644) e no mais/menos 2,5 (0,6738 × 0,6707 ×
0,6680). Igual ao palpite registrado antes. **N de tentativas: 39.**

Consequência: os candidatos de gols e resultado do Diário pré-live e das Múltiplas ficam marcados como "sem valor
provado (reprovado no histórico)". Escanteios e cartões não têm odds históricas: só os estudos em andamento respondem.

## 22. Bancas por estratégia e ranking (28/11/2026)

Ideia do usuário ("uma banca para cada entrada, a disputa de qual regra é lucrativa"). Tela `/ranking` (menu Estudo),
`services/strategies.py`, tabela `strategy_seasons` (migração 0031), `GET /api/strategies` e
`POST /api/strategies/season` (zerar = temporada nova; a anterior fica). Cada estratégia (cada estudo, o Diário de cada
família, as Múltiplas de cada família) tem R$ 1.000 fictícios e aposta fixa de R$ 10 por entrada liquidada. Cada uma traz
retorno com margem de erro (95%), acerto contra a chance da casa, CLV, maior queda e rótulo de confiança ("amostra
pequena" abaixo de 50 entradas; "ainda pode ser sorte" quando a margem cruza o zero). Liderar não gera sinal. Os estudos
aparecem com o saldo à mostra por decisão do usuário: desvio anotado em cada estudo; tamanho fixo e critério inalterados.
As famílias de gols e resultado do Diário e das Múltiplas trazem a marca "reprovado no histórico" (modelo 4).

## 23. Especialistas de modelagem e a casa lenta contra a Pinnacle (28/11/2026)

Relatórios dos especialistas (pré-live e ao vivo) no scratchpad da sessão; resumo:
- **Ao vivo:** 61 jogos com fotos por minuto (58 com odds ao vivo). Margem ao vivo: próximo gol 10,9%, 1x2 6,7%,
  mais/menos na linha principal 4,1%, escanteios 7,6%, cartões 7,9%. A odd ao vivo explica 85–97% com força pré-jogo,
  placar e relógio; pressão, chutes e escanteios não mostraram valor; único sinal a pré-registrar: xG dos últimos 10 min
  no "mais". **O Poisson ao vivo atual tem viés** (ritmo de gols uniforme: "menos" com valor em 41 de 41 jogos).
- **Pré-live:** forma, confronto direto, descanso e tabela não acrescentam ao fechamento. O único efeito consistente
  da exploração (2016/17–2022/23) foi a casa lenta contra a Pinnacle.

**Estratégia 4 (casa lenta contra a Pinnacle)**, pré-registrada em `backend/trials/estrategia_4_casa_lenta_pinnacle.json`
e rodada só nas temporadas reservadas 2023/24–2025/26 (15 ligas): melhor odd entre Bet365, William Hill, BetVictor e
Bwin 2% acima da chance justa da Pinnacle de sexta. **Reprovada só no Sharpe deflacionado** (0,10 × 0,95, com N = 40):
603 apostas, **CLV +1,77% contra o fechamento da Pinnacle (p < 10⁻⁷, 65% das apostas com CLV positivo)**, ROI +5,6%
(IC −7,1% a +19,1%), 2 de 3 temporadas positivas, odd média 3,63. É o primeiro componente que vence o fechamento da
Pinnacle fora da amostra. Pela regra, não vira sinal; segue como estudo daqui para frente, em todos os mercados.
**N de tentativas: 40.**

### 23.1 Estudo da casa lenta daqui para frente (28/11/2026, 17:02 de Brasília)

Registrado com autorização do usuário (código `37198ce4`, `services/slow_book_protocol.py`, chave
`slow_book_pinnacle_v1`). **N de tentativas: 41.** Primeira foto antecipada (até 48 h antes, tirada depois do registro);
em cada mercado com preço completo da Pinnacle e de uma casa nomeada (Bet365, William Hill, BetVictor; a Bwin não vem
na API-Football), a melhor odd nomeada com valor de 2%+ contra a chance justa da Pinnacle (odd 1,40–5,00), uma por
mercado por jogo; mercados: resultado, gols (total e por time), handicap, escanteios (total, por time, handicap), cartões
(total e handicap). CLV contra a Pinnacle de 1 h antes; aprovação com CLV médio > 0 (p < 0,05) em 300 entradas com
fechamento; prazo 31/05/2027. Aparece em Estudos, Entradas e no ranking.

## 24. Redesenho da navegação (28/11/2026)

Proposta dos agentes de UX e de arquitetura (relatórios no scratchpad da sessão), executada em etapas:
- **Fundação:** `domain/markets.py` é a fonte única de famílias de mercado (Resultado, Gols, Escanteios, Cartões,
  Chutes) e tipos de entrada; cada entrada tem tipo, momento (antes do jogo ou ao vivo) e família; as múltiplas entram
  em Entradas; `GET /api/games/today` (dia de futebol, 06:00–05:59 de Brasília, todas as competições, ordem única: ao
  vivo pelo minuto, próximos pelo apito, encerrados por último), `GET /api/entries/now` e `GET /api/taxonomy`.
- **Início:** Jogos de hoje no centro (pressão com o nome dos times, entradas de cada jogo, filtros de família e "só
  com entradas"), Entradas de agora, Caminho até a banca, banca e veredito.
- **Entradas:** abas Agora, Antes do jogo, Ao vivo, Encerradas e Todas; filtros de família e tipo com contagem.
- **Menu por visões:** Hoje, Minhas entradas, Mercados, Provas, Futebol, Aprender, Sistema; títulos iguais ao menu.
- **Estudos:** Caminho até a banca completo (etapas, ritmo e data prevista de cada estudo).
- **Navegação:** Voltar do Jogo seguro; a ficha da entrada leva à casa de cada tipo; painel ao vivo com "Abrir o jogo
  completo"; regras de alerta (arquivo) fora do destaque.
- **Jogadores:** a tela abre com Em campo agora, Destaques de hoje e Líderes da amostra (do banco, sem requisição); a aba
  Jogadores do ao vivo tem "Quem está decidindo", times lado a lado por posição, ícones, participação e nota.
- **Lição:** o painel (`web-dev`) não percebe mudanças de arquivo no Windows: reiniciar depois de editar.

## 25. Máquina do tempo, versão pré-jogo (28/11/2026)

Tela `/maquina-do-tempo` (menu Provas), pedida pelo usuário a partir da ideia do "Time Machine" do CornerPro, sem
copiar nada dele: montar uma estratégia pré-jogo por condições e ver como ela teria ido no passado.

- **Condições** (`forecasting/conditions.py`, modelo `conditions` do Avaliador): mercado e seleção (1X2, mais/menos 2,5,
  handicap asiático), fonte do preço (média, Pinnacle, Bet365, melhor casa grande), faixa de odd dentro de 1,40–5,00,
  chance sem margem, valor contra a Pinnacle, forma (pontos nos últimos 5), gols feitos e sofridos (média dos últimos
  10), descanso, diferença de posição na tabela (só depois da 3ª rodada) e vitórias nos últimos 5 confrontos. Tudo
  calculado jogo a jogo pelo motor, só com jogos já terminados.
- **Explorar** (`services/time_machine.py`): temporadas 2016/17 a 2022/23 das ligas europeias com odd de sexta/terça,
  CLV contra o fechamento. Cada configuração nova é um teste registrado e **soma 1 no N**; a mesma configuração devolve
  a exploração que já existe. O veredito da exploração é sempre "exploração": nunca vira componente aprovado nem gera
  sinais.
- **Validar:** uma única vez por estratégia, nas temporadas reservadas 2023/24 a 2025/26 (aquecida em 2022/23, sem
  apostar), com o critério de sempre. Também soma 1 no N.
- **Ranking:** explorações com 100+ apostas, pelo CLV contra a Pinnacle, e validadas em lista própria.
- Uma execução por vez (~25 s e ~350 MB para ~41 mil jogos; duas juntas estourariam os 768 MB da API). Tabela
  `time_machine_runs` (migração 0032). Teste de fumaça sem registro: "mandante com 10+ pontos contra visitante com 5 ou
  menos" deu 2.142 apostas, CLV −4,9% e ROI −3,6%, como esperado.
- **Ao vivo:** fica para quando houver ~150 jogos gravados fora da amostra de exploração.

## 26. Eventos históricos e modelo ao vivo v2 (28–29/11/2026)

**Eventos históricos** (`api_football_history.import_events`, `scripts/import_api_football_history.py --events`,
migração 0033): gols, cartões, substituições e VAR de 66.266 jogos de 16 ligas (956.572 eventos), em 3.130
requisições da API-Football Pro, feitas antes do vencimento (25/12). Tabela própria (`match_events_history`),
separada de `live_events`: o ao vivo, o replay e os protocolos continuam só com o que foi gravado em tempo real. O
cache em disco foi reaproveitado (o Brasileirão não gastou nada) e as colunas vazias dos jogos foram preenchidas (ex.:
xG), sem sobrescrever nada. A Premier League, a League One e a League Two ganharam o código dos jogos na API. O
histórico **não tem estatística minuto a minuto** (chutes, posse, xG por minuto): essas só existem nas fotos do
coletor desde 25/11/2026.

**Modelo ao vivo v2** (`forecasting/live_goals.py`, `scripts/fit_live_goals.py`, parâmetros em
`forecasting/live_goals_params.json`): taxa de gols por faixa de minuto (com acréscimos), efeito do placar por período
e expulsões, ajustados por regressão de Poisson nos jogos até 2022/23 (Brasil até 2022); probabilidades por
programação dinâmica minuto a minuto. Avaliado contra o v1 nos jogos de 2023/24 em diante, nos minutos 15, 30,
intervalo, 60, 75 e 85. As telas usam o v2 (`live_model.display_probabilities`); **os protocolos registrados (pressão
v1 e v2) seguem no v1**, que faz parte do que foi congelado. O v2 é a base para testar a pressão e os chutes: eles só
valem se preverem gols acima do que o minuto, o placar, as expulsões e a força dos times já explicam. Não é teste de
estratégia nem gera apostas; não soma no N.

## 27. Máquina do tempo ao vivo e "acima da folga" (29/11/2026)

- **Aba Ao vivo da Máquina do tempo** (`services/time_machine_live.py`, migração 0034): a regra usa as mesmas condições
  das regras de alerta (minuto, placar, time em foco, pressão sustentada, chutes, chutes no gol, escanteios e xG em 10
  minutos, posse nos últimos 5, expulsão) e o mercado da entrada à odd ao vivo do minuto. **Explorar** roda o replay em
  todos os jogos gravados desde 25/11 (66 jogos em 29/11; ~3 s) e soma 1 no N por configuração nova (a mesma contagem
  do replay do Diário). **Validar** congela a regra e mede só os jogos com apito depois do congelamento, até 100
  entradas com odd; aprovação com lucro médio por entrada > 0 e p < 0,05 (teste t unilateral). Não soma de novo no N.
  O histórico de 66 mil jogos não entra: não tem estatísticas por minuto nem odds ao vivo.
- **"Acima da folga"** no lugar do "valor" em verde nas telas de Mercados, na Projeção e no Jogo: é opinião do modelo
  (passa da casa sem margem por 5+ pontos), não vantagem provada. Etiqueta em cor neutra.

## 28. Estratégia 5: escalação confirmada (29/11/2026)

**Pré-registro** (`trials/estrategia_5_escalacao_confirmada.json`, registrado antes de qualquer cruzamento entre
desfalques e resultados; N = 42): titular habitual = começou em 4 dos 5 últimos jogos do time; desfalques = titulares
habituais fora da escalação inicial (`scripts/build_lineup_features.py`, a partir das escalações que já estavam no
cache da API-Football: nenhuma requisição; 64.650 jogos com os dois lados). Quando um time tem 2+ desfalques a menos,
entrada nele no 1X2, na odd de fechamento (a escalação sai ~1 h antes), com o critério de vencer o fechamento da
Pinnacle sem margem. Modelo `lineup_absences` (`forecasting/lineups.py`).

**Resultado: reprovada.** 907 entradas (a banca fictícia quebrou aí): o time mais completo venceu 39,9% contra 40,6%
previstos pelo fechamento (p = 0,67); CLV −6,6%; ROI −10,9% (IC −18,5% a −3,0%); positivo em 2 de 9 temporadas. O
fechamento já embute a escalação, como o palpite registrado previa. Por isso não vale coletar escalações ao vivo para
um estudo daqui para frente com esta mesma regra; uma versão nova (ex.: peso de cada jogador, ou o preço de 1 h antes
nas casas lentas) seria outra tentativa e somaria no N.

## 29. Pré-registro "quando o gol tende a sair" (29/11/2026)

Registrado em 29/11/2026, às 09:13 de Brasília (código `0b11eba3`, `services/goal_signal_protocol.py`, cartão na aba
Pressão da Observação), com autorização do usuário para registrar estudos em segundo plano. **N de tentativas: 43.**

- **Pergunta:** pressão (do time e do adversário), chutes no gol, chutes, xG e escanteios dos últimos 10 minutos
  antecipam o gol de um time nos 10 minutos seguintes **além** do que o modelo ao vivo v2 já explica (minuto, placar,
  expulsões e força dos times pelas odds pré-jogo; parâmetros do v2 congelados no protocolo)?
- **Observações:** minutos 10, 15, 20, 25, 30, 50, 55, 60, 65, 70 e 75 (janelas fora dos acréscimos), cada time, com a
  foto mais recente de no máximo 2 minutos antes e só o que se sabia até ali.
- **Modelo congelado:** logit(chance) = logit(base) + a + Σ b × sinal (escalas fixas), logística com L2 = 1, ajustada
  uma vez nos primeiros 150 jogos (incluindo os 69 gravados antes do registro, que nunca entram no teste).
- **Teste:** os 300 jogos seguintes com apito depois do registro. Aprovação: log loss do modelo menor que o da base
  por jogo, teste t pareado unilateral, p < 0,05. Resultado escondido até lá; os pesos do ajuste ficam à mostra.
  Prazo 31/05/2027. Não é independente da pressão v2.
- Aprovado, os pesos dizem quais sinais antecipam o gol; uma regra contra a odd ao vivo seria outra tentativa.

## 30. Análise das primeiras entradas e calibração v2 (30/11/2026)

**Diário pré-live, 127 entradas liquidadas (28–29/11):** acerto de 55%, contra 51% da casa sem margem e 60%
previstos pelo modelo. ROI de +7,8% ± 8,6% (indistinguível de zero) e CLV médio de +0,2%. O modelo exagera a
própria vantagem:

| Diferença modelo × casa | Entradas | Modelo dizia | Acertou |
|---|---|---|---|
| 5–8 pts | 71 | 57% | 52% |
| 8–12 pts | 35 | 63% | 71% |
| 12–20 pts | 18 | 65% | 28% |

Outros pontos:

- Mais/menos de gols acertou 40% (61% previstos) e as 2 múltiplas de gols perderam.
- Contra a Pinnacle, as entradas deram −8,9%; contra a Bet365, +19%. Isso é coerente com a Pinnacle ser a referência
  afiada, mas a amostra é pequena.
- **Viés do "menos gols":** no registro de previsões, da linha 2,25 para cima, a chance de "mais" do modelo fica
  1,3 a 3 pontos abaixo da casa em todas as linhas (por exemplo, linha 3: modelo 44,7% contra casa 47,6%; real 58,1%).
  O modelo de gols tem a cauda direita mais fina que a do mercado: duas Poisson independentes, com a média estimada
  tomada como certa e sem a incerteza dela. Como o diário exige 5 pontos de diferença, o lado "menos" já sai com 2–3
  pontos de vantagem embutida, e quase todas as entradas de gols caem nele. É viés do modelo, não leitura do jogo.
- **Handicap de escanteios:** o lado do mandante ganhou 39% contra 50% previstos, em 46 jogos. A liquidação foi
  conferida jogo a jogo, sem nenhuma divergência, e a contagem de escanteios bate com a tabela dos jogos. É ruído
  (1,5 erro-padrão).

**Mudanças (diário, múltiplas e telas; descritivas, fora do N):**

1. **Calibração v2** (`services/calibration.py`, migração 0035, coluna `slope`): chance final =
   σ(logit(casa) + c + b · (logit(modelo) − logit(casa))), com c e b ajustados por máxima verossimilhança nas
   previsões já liquidadas. Mercado com 300+ previsões tem c e b próprios; os outros usam o b da família. Primeira
   medição, em 46 jogos: gols b = 0,00, cartões 0,45, escanteios 0,91. A soma de todas as famílias daria 0,05, com
   IC 90% de 0 a 0,70, e seria decidida pelos gols, por isso o peso é por família. A v1 (só deslocamento) continua
   gravada e é a do estudo de CLV 24–48 h, pré-registrado com ela.
2. **Mercados de gols fora do diário** (`prelive_journal.REJECTED`) e **múltiplas só de escanteios**
   (`multiples.ACTIVE`): o modelo de gols foi reprovado no histórico (Modelo 4). Continua nas telas e no registro de
   previsões.
3. **Resumo por referência** no diário: contra a Pinnacle × sem referência afiada.
4. **Uma entrada por família por jogo** (a de maior diferença): cartões do mandante, do visitante e handicap de
   cartões dependem do mesmo árbitro.

As entradas anteriores ficam como foram decididas. Os estudos pré-registrados não mudam.

## 31. Modelo 5: gols por time com dispersão (30/11/2026)

**Pré-registrado** (`trials/modelo_5_gols_com_dispersao.json`; N = 44). É o Modelo 4 mais a dispersão de cada lado
(método dos momentos nos resíduos de treino) e um fator comum dos dois times, para testar se a cauda fina explicava
o viés do "menos gols" (seção 30).

**Reprovado:**

- 1.237 apostas, ROI −8,1% (IC −14,8% a −1,3%);
- CLV −4,9% contra a Pinnacle (p = 1,0);
- banca quebrada (queda de 99,7%).

**A hipótese da cauda também caiu:**

- A dispersão estimada foi **α = 0 nos dois lados**: os gols de cada time, dadas as variáveis, não variam mais que uma
  Poisson.
- O fator comum é pequeno (σ = −0,11).
- O log loss do mais/menos 2,5 ficou igual ao do Modelo 4 (0,6739 contra 0,6738), e o mercado segue melhor (0,6707).

**Conclusão:** o viés do "menos" não vem da forma da distribuição. A explicação que sobra é a informação: as médias do
modelo variam menos de jogo para jogo que as do mercado. Nos jogos de muitos gols, ele fica abaixo da casa, e o corte
de 5 pontos pega quase só esses casos. Corrigir isso exige informação nova (escalações, ritmo), não outra
distribuição. Os mercados de gols continuam fora do diário e das múltiplas; a calibração v2 (b = 0 em gols) já faz as
telas seguirem a casa.

## 32. Saúde da coleta e prazos dos estudos (30/11/2026)

Um buraco na coleta estraga os estudos sem ninguém ver. `services/health.py` (migração 0036, tarefa `health` a cada
10 min, sem requisição) detecta:

- **coletor parado:** nenhuma tarefa rodou nos últimos 30 min. Aparece só na tela, porque quem avisaria é o próprio
  coletor;
- **tarefa com 2+ falhas seguidas:** contadas em `job_runs.failures`; o aviso sai na 2ª falha;
- **tarefa atrasada:** mais de 3× o intervalo dela, mais 1 h. O fechamento e o laboratório ficam de fora, porque
  têm janela de horário;
- **jogo ao vivo sem foto há 10+ min** com a bola rolando (no intervalo não conta);
- **cota da API-Football abaixo de 10%** do dia.

Os avisos vão para o sininho (tipo "Saúde da coleta"), no máximo uma vez a cada 6 h por problema. O Início mostra
uma faixa enquanto o problema durar (`GET /api/observation/health`).

**Prazos:** uma vez por dia, a mesma tarefa grava o andamento de cada estudo (`study_progress`, só números de
coleta). O ritmo usa os últimos até 14 dias, com 2+ dias de fotos; antes disso, conta desde o registro. A previsão é
a data em que o estudo chega ao tamanho registrado, com o aviso "passa do prazo" quando cai depois do prazo do
protocolo. Aparece em Estudos ("Caminho até a banca") e no cartão do Início.

**Primeira leitura (30/11):** pressão v2 por volta de 10/12, "quando o gol tende a sair" fecha o ajuste em 01/12,
escanteio 10' termina a calibração em 04/12, e os estudos de 300 entradas ficam entre 18/12 e 12/01. Todos dentro do
prazo. O ritmo "desde o registro" do ajuste do gol está inflado pelos 69 jogos anteriores ao registro; as fotos
diárias corrigem isso em poucos dias.

## 33. Menu simplificado (30/11/2026)

Pedido do usuário ("está muito confuso"). O menu passou de 22 telas em 7 grupos para **5 seções** (`lib/nav.ts`,
`SECTIONS`). Cada seção mostra as telas dela em abas no topo (`SectionTabs`). Nenhuma tela nem endereço mudou:

| Seção | Abas |
|---|---|
| Hoje | Jogos do dia, saúde da coleta e anotações por jogo |
| Ao vivo | Jogos ao vivo |
| Resultados | Entradas, Diário pré-live, Múltiplas, Ranking, Banca, Sinais e palpites |
| Estudos | Em andamento, Testes históricos, Máquina do tempo, Regras ao vivo (arquivo) |
| Futebol | Competições, Clubes, Jogadores, Mercados, Notícias |

**Ajuda** (como funciona, curso, glossário, jogo responsável) e **Sistema** (dados, conexões, notificações,
segurança) saíram do menu e viraram ícones no topo; no celular, ficam em "Mais".

**Anotações de cada jogo** (Hoje): agrupadas em Diário, Múltipla, Banca e palpites e Estudos, cada grupo com uma
frase explicando o que ele é. O grupo de estudos começa recolhido e mostra o nome do estudo em cada linha. Os
mercados de um time só trazem o nome do time ("Escanteios (Atalanta): Menos de 4,5"), e o handicap e o resultado
também (`entryText` em `lib/games.ts`, usado também em Resultados › Entradas e na página do jogo). No topo de Hoje,
fica fixo: "Nenhum modelo provou vantagem sobre a casa até agora. Nada aqui é recomendação."

## 34. Coletor travado em 29/11 e vigia (30/11/2026)

**O que aconteceu:** em 29/11, o coletor parou de registrar às 12:44 de Brasília e só voltou às 15:18, quando foi
reiniciado. Não houve erro nem queda: o processo ficou parado no meio de uma volta do laço. A explicação mais
provável é a espera por um bloqueio do banco durante a importação grande dos eventos históricos, que rodava na
mesma hora. Sete jogos perderam o fim (Serie A e Bundesliga das 11:00 e 11:30). Os acompanhamentos deles ficaram
"ativos", e a tela Ao vivo abria o Sassuolo × Napoli de ontem ao lado da lista de hoje (relatado pelo usuário em
30/11).

**Efeito nos estudos:** os gols e as fotos depois das 12:44 desses jogos não existem no banco. Os estudos usam só o
que foi gravado, então esses trechos simplesmente não entram. Não há viés de escolha, só amostra menor.

**Correções:**

- espera por bloqueio no banco limitada a 2 min no coletor (`lock_timeout`): a consulta falha e o laço segue;
- **vigia:** se uma volta do laço passar de 20 min, o processo se encerra e o Docker o reinicia;
- ao iniciar, se a última tarefa tem mais de 30 min, o coletor avisa no sininho: "Coleta parada desde …";
- a tarefa `health` encerra os acompanhamentos esquecidos (jogo encerrado, ou sem foto há 3 h);
- a tela Ao vivo só abre o jogo do acompanhamento antigo se ele estiver mesmo ao vivo no quadro.

**Lição:** importações grandes (eventos, histórico) devem rodar com o coletor protegido. O limite de bloqueio e o
vigia fazem isso agora.

## 35. Tela Hoje redesenhada (30/11/2026)

Feita a partir do retorno do usuário e da análise de dois especialistas (UX e produto), com a opção B escolhida por
ele: as anotações continuam na Hoje, recolhidas.

- **Lista:**
  - agrupada **por campeonato**, com país e ordem: as 5 ligas do estudo primeiro, e os grupos com jogo ao vivo no
    topo;
  - ou **por horário**, à escolha;
  - abas Todos / Ao vivo / Por vir / Encerrados, com os encerrados visíveis e esmaecidos;
  - busca por time ou campeonato e "Só com anotações";
  - os grupos com jogo ao vivo ou começando em até 2 h abrem sozinhos.
- **Leitura de cada jogo, só probabilidades, montada pelo código** (`services/games.py`, `_insight`):
  - antes do jogo, a chance de cada resultado pelo mercado sem margem (Pinnacle, na foto mais recente antes do
    apito);
  - ao vivo, a do modelo ao vivo v2, com uma frase de pressão ("X cria mais", "jogo equilibrado", "pouca coisa
    acontecendo"), no lugar dos números 0–100;
  - no fim, quanto o mercado dava para o resultado que saiu.

  Nada de odd de casa, "oportunidade" ou acertos do dia na Hoje.
- **Anotações:** a contagem ("3 anotações") abre os grupos Diário, Múltipla e Estudos (este recolhido).
- **Saíram da Hoje:**
  - os filtros de família;
  - os cartões "Entradas de agora", "Caminho até a banca" (já está em Estudos) e "Banca fictícia";
  - o "Veredito honesto", que foi para o topo de Estudos.

  No lugar, uma faixa de uma linha: nenhum modelo provou vantagem, a banca e por que está parada, e o próximo
  resultado previsto.

## 36. Tela Ao vivo redesenhada (30/11/2026)

Feita a partir da análise de UX e de produto, com a opção A do usuário: as odds ao vivo da casa saem da tela.

- **Largura:** o Ao vivo usa a tela toda. A lista ocupa ~1/3 e o jogo o resto.
- **Lista** (`components/live/live-board.tsx`):
  - na mesma língua da Hoje: chance de cada resultado agora (modelo ao vivo v2), "Mercado: …" antes do apito e "o
    mercado dava X%" no fim;
  - a frase de pressão, com o índice ao passar o mouse;
  - escudos e cartões vermelhos;
  - abas Todos / Ao vivo / Por vir / Encerrados, busca, e organização por campeonato ou por horário.
  - **Saíram:** xG, barras e quadradinhos de pressão, chama e coroa, sino, filtros por liga e "Mais pressão agora".
- **Painel do jogo** (`match-panel.tsx`):
  - no topo, o placar e a chance de cada resultado agora, com o próximo gol e a frase de pressão;
  - antes dos 8 minutos, aviso e a chance do mercado antes do jogo, no lugar de gráficos vazios;
  - abas, de 7 para 3:
    - Resumo: como a chance mudou, quem criou mais minuto a minuto e os lances;
    - Estatísticas: números, períodos e jogadores;
    - Escalação.
  - **Saíram:** "Domínio", os selos Forte pressão e Superioridade (limites nunca testados) e os alertas.
- **Odds ao vivo da casa:** fora da tela Ao vivo. Na página do jogo, a aba "Mercado (depois do jogo)" aparece só depois
  do apito final. Continuam gravadas para o estudo "pressão contra a odd".
- **API** (`/api/live/board`): `probs`, `reds`, `market`, `result_prob`, campeonato com país e ordem, escudos e
  `data_minutes`. Em `/api/live/matches/{id}`: `prematch`.
- Saíram do topo o link das regras de alerta (estão em Estudos) e o cartão do plano grátis. Este só volta se a coleta
  deixar de ser automática.

**Ajustes no mesmo dia, pedidos pelo usuário:**

- saiu o gráfico "Como a chance mudou" (pouco intuitivo); o de pressão passou a ser o principal do Resumo;
- os **escanteios** e os **chutes no gol** (com quem chutou) entraram nos Lances, tirados das fotos minuto a minuto,
  com filtros próprios;
- no placar, uma linha com escanteios, chutes no gol, chutes e cartões de cada time;
- a lista pode ser ordenada por **pressão agora, chutes, chutes no gol ou escanteios** (os jogos ao vivo primeiro,
  com o par de números na linha), além de campeonato e horário. Ordenar por números só organiza a lista, não indica
  onde apostar.

## 37. Resultados redesenhado e estudos de volta à regra registrada (30/11/2026)

Feito a partir da análise de UX e de produto e estatística, com a opção A do usuário.

**O conflito encontrado:** a regra das 11:00 de 28/11 era guardar o total dos estudos até a regra de parada. À tarde,
os estudos entraram no ranking com o saldo à mostra, e isso revelava o total. Ver o saldo parcial convida a parar
cedo ou a reinterpretar o estudo. **Decisão (30/11): voltar à regra registrada.** Os estudos saíram do ranking e
aparecem só em Estudos, com o andamento. O desvio de 28/11 (tarde) fica encerrado.

**Resultados, de 6 abas para 3:**

- **Resumo** (`/resultados`): um cartão por estratégia descritiva (Diário e Múltiplas por família), sem posição e
  sem ordem por saldo. A ordem é fixa por família, e as paradas (modelo de gols reprovado) ficam recolhidas no fim.
  Cada cartão traz:
  - o veredito ("Pouca amostra", "Ainda pode ser sorte", "Acima/Abaixo da casa, além da margem de erro"); só os dois
    últimos ganham cor;
  - "acertou X de N, a casa esperava Y";
  - o lucro em unidades com a faixa provável;
  - a barra da amostra até 300.
- **Detalhe da estratégia** (`/resultados/estrategia?k=`):
  - o gráfico de unidades acumuladas;
  - "o que deu certo e errado" por mercado, com o aviso de que escolher depois exige estudo novo;
  - em "Ver detalhes": CLV, retorno com faixa, odd média, maior queda e Pinnacle × outras casas.
- **Anotações** (`/entradas`): a lista de cada anotação. Os links das estratégias agora filtram a família.
- **Banca e palpites** (`/banca`), com link para registrar um palpite ou ver sinais (`/apostas`).
- **Destinos das telas antigas:** `/ranking` redireciona para o Resumo. A calibração do modelo (`/diario-pre`) foi
  para Estudos › Calibração do modelo.
- **API** (`services/strategies.py`): por estratégia, `expected_wins`, `profit_ci_units`, `target`, `by_market`,
  `by_reference`, `paused` e o texto do veredito. Os estudos ficam fora.

## 38. Estudos redesenhado e resultado por entrada lacrado (30/11/2026)

Feito a partir da análise de UX e de estatística, com a opção A do usuário.

**Resultado por entrada lacrado:** a decisão de 28/11 (cada entrada de estudo mostra o ganhou/perdeu) deixava somar o
total de cabeça. Agora o resultado de cada entrada de estudo também fica lacrado até a regra de parada
(`services/entries.py`). A entrada continua visível: jogo, mercado e odd.

**Estudos, de 5 abas para 3:**

- **Em teste** (`/estudos`):
  - faixa no topo: "nenhuma ideia venceu o mercado", quantos em teste, a próxima resposta e "já testamos N ideias"
    com a explicação da moeda e de onde vem o número (`trials.trial_breakdown`);
  - um cartão por estudo, ordenado pela data da resposta, com:
    - a pergunta em leigo e por que importa;
    - o andamento com o ritmo e a data prevista;
    - "será julgado por", em uma frase;
    - a situação (Ajustando o modelo, Calibrando, Coletando, Atrasado, Resposta pronta);
    - "resultado lacrado".
- **Detalhe de cada estudo** (`/estudos/estudo?k=`): o andamento com a coleta dia a dia, a regra lacrada em uma frase
  (com o texto original do registro e o lacre) e o que acontece se aprovar ou reprovar.
- **Já testados** (`/estudos/historico`): o veredito geral e cada teste com o selo e a lição em uma frase (Modelos 1–5,
  Estratégias 1–5, regras ao vivo arquivadas). Os controles ficam à parte ("o motor não inventa lucro"). Os números
  completos continuam em `/avaliacao`, e a calibração em `/diario-pre`, as duas abertas só por link.
- **Explorar o passado** (Máquina do tempo):
  - o ranking pelo CLV virou "Últimas explorações";
  - o custo aparece antes de rodar ("as ideias passam de N para N+1");
  - **limite de uso das temporadas reservadas:** depois de 3 usos como prova (a Estratégia 4 já conta 1), a validação
    vale só como exploração, e a prova passa a ser um estudo em jogos novos (`time_machine.HOLDOUT_LIMIT`).
- Os textos de leigo ficam em `services/study_catalog.py`, fora dos protocolos lacrados: mudá-los não mexe em registro
  nem em critério.

## 39. Mercado de jogadores (props) e Futebol redesenhado (30/11–01/12/2026)

Pedido do usuário ("principalmente mercado de jogadores"), com a análise de UX e de produto.

**Dados** (`player_match_stats`, migração 0037; `services/player_stats.py`):

- números por jogador em cada jogo: minutos, se começou, posição, chutes, chutes no gol, gols, assistências, faltas
  cometidas e sofridas, cartões, desarmes, interceptações, defesas, passes para chute e nota;
- **importados do cache** da API-Football sem gastar cota: **60.089 jogos e 1,78 milhão de linhas** (2015–2026);
- daqui para frente, a tarefa `player_stats` (a cada 6 h) busca os jogos encerrados sem números, 20 por requisição
  (os 28 jogos dos últimos 10 dias custaram 2 requisições);
- a fonte às vezes manda vazio onde seria 0: num jogo em que algum jogador tem a estatística, vazio vale 0; senão, a
  estatística não foi medida;
- **odds de props existem** na API-Football (Bet365): chutes 1+/2+/3+, faltas cometidas, defesas do goleiro, gol a
  qualquer momento e assistência. Ainda não são gravadas. Comparar a projeção com a casa exige pré-registro.

**Modelo** (`forecasting/player_props.py`):

- minutos esperados como mistura de cenários (titular, banco, fora), pelos últimos 8 jogos do time;
- ritmo por 90 minutos encolhido para a média da posição na liga (450 minutos de peso);
- ajuste pelo que o adversário cede e pelo mando;
- distribuição binomial negativa.

**Avaliação fora da amostra** (`scripts/evaluate_player_props.py`, jogos das 5 ligas desde jul/2024, ~216 mil
projeções por linha, **antes da escalação**, contra a base "média da posição × minutos"):

| Estatística | Melhora no log loss |
|---|---|
| Chutes (1+ a 4+) | 7,9% a 21,1% |
| Chutes no gol | 4,4% a 15,5% |
| Faltas cometidas / sofridas | 5,6–14,9% / 7,4–17,6% |
| Desarmes | 5,7% a 18,1% |
| Defesas do goleiro | 6,0% a 18,2% |
| Gol / assistência / cartão | 2,1% / 1,2% / 1,0% |

**Calibração:** boa em chutes e defesas (ex.: 0,35 → 0,35; 0,55 → 0,55). Leve exagero no topo em faltas e desarmes
(0,74 → 0,70). Nos eventos raros, as chances altas saem menores: cartão 0,32 → 0,21, gol 0,34 → 0,28, assistência
0,23 → 0,16. A tela avisa disso nessas três estatísticas. É construção de modelo, fora do N.

**Telas:**

- **Jogador:** números jogo a jogo (médias dos últimos 10, forma em barras por estatística, casa × fora, lista jogo a
  jogo) e a projeção do próximo jogo: esperado, faixa provável, chance de 1+/2+/3+, chance de ser titular e minutos;
- **página do jogo › Jogadores:** os props de todos os jogadores dos dois times, por estatística, ordenáveis;
- **Jogadores › Comparar:** liga e estatística por 90 minutos, com mínimo de minutos.

**Futebol:**

- "Mercados" virou **Jogos da semana**, com as abas "O que esperar" (projeções) e "Últimos jogos dos times"
  (frequências, com o aviso de amostra pequena);
- **saíram a lista "Diferenças"** (onde a casa paga mais) **e as prévias de múltiplas**, que induziam a apostar;
- `/odds-de-valor` e `/multiplas` redirecionam.

## 40. Pré-registro dos chutes do jogador contra a Bet365 (01/12/2026)

**Por que o primeiro ensaio dava 30 pontos de diferença contra a casa.** As regras da Bet365 (páginas de ajuda,
pesquisa de 01/12/2026; o site não foi aberto por causa da MP 1.394):

- aposta pré-jogo em jogador que não começa jogando é **devolvida**: a odd vale "dado que ele é titular";
- **"Sub On Play On"** (chutes, chutes no gol, faltas, desarmes, defesas): se o titular sai, os números de quem entra no
  lugar dele **se somam**. A aposta vale pela vaga nos 90 minutos.

O modelo antes da escalação subestima os titulares em ~8–10 pts e ignora o substituto. **Pela vaga, com o titular
confirmado** (`player_props.project_slot`: ritmo dele nos minutos típicos dele e média da posição no resto dos 93
minutos), o modelo fica calibrado no histórico de 2025/26: chutes 1+ 47,5% → 49,4%, 2+ 22,2% → 22,6%, faltas 1+
60,2% → 59,7%. Leve exagero só nas linhas altas (chutes no gol 2+, chutes 4+). Num jogo de ensaio, a diferença média
contra a odd crua da casa caiu para ~15 pts, que deve ser principalmente a margem desse mercado (só tem o lado "sim").

**Coleta perto do apito** (`live_feed.poll_props`, no coletor, só jogos com chutes de jogador na foto antecipada):

1. a partir de 50 min antes, `/fixtures?ids=` (até 6 jogos por requisição, nova tentativa a cada 5 min) até sair a
   escalação com os 11 de cada lado;
2. com a escalação, uma foto de odds (fonte `api_football_lineup`, escalação junto) e a decisão na hora;
3. ~5 min antes do apito, a foto de fechamento (fonte `api_football_close`) para o CLV.

~3 requisições por jogo. A foto de 1 hora antes (`api_football`) fica intocada.

**Protocolo registrado pelo usuário em 01/12/2026, 10:39 de Brasília** (`player_shots_value_v1`, código `d56fe664`,
`services/player_props_protocol.py`; aba Estudos):

- só titulares confirmados, chance pela vaga; chutes do jogador N ou mais (N de 1 a 4), Bet365;
- valor esperado (chance × odd − 1) de 10% ou mais, odd de 1,40 a 5,00, uma entrada por jogo, 1 unidade;
- liquidação pela vaga: chutes do titular + os do reserva que entrou no lugar dele (pareado pelos minutos; expulso não
  tem substituto); titular que acabou não começando: devolvida;
- CLV contra a foto de ~5 min antes;
- aprovação em 300 entradas: lucro médio > 0 (t unilateral, p < 0,05) e CLV médio > 0; lacrado até lá; prazo
  31/05/2027 (inconclusivo sem as 300).

**Aviso honesto:** com a folga de 10% sobre a odd crua, devem passar poucas entradas por rodada. O estudo pode chegar
ao prazo como inconclusivo. **N de tentativas: 45.** 617 testes no backend.

**Primeiro jogo real (Coventry × Ipswich, 01/12/2026, apito 17:00 de Brasília):** fotos gravadas na ordem certa
(antecipada 15:50, 1 h antes 16:00, escalação + odds 16:30, fechamento 16:54; 9 casas, 42 jogadores com chutes na
Bet365). Decisão: **sem entrada** (melhor caso: Matt Grimes 3+ a 11,00, valor esperado +4,6%, abaixo dos 10%). Na
média das linhas, a casa crua dava 39% e o modelo 25%. **Correção do pareamento de nomes** (antes de qualquer
entrada; não muda a regra registrada): 3 de 20 titulares de linha ficavam sem par ("Emersonn" × "Emersonn Silva",
"J. Philogene" × "Jaden Philogene-Bidace", "A. Fatawu" × "Issahaku Fatawu"). `find_in_book` aceita nome de uma
palavra, sobrenome composto e, se o sobrenome for único na casa e entre os titulares, prenome diferente. Com isso
20 de 20 parearam; nenhum dos três teria entrada.

**Aba Jogadores do jogo (01/12/2026, pedido do usuário):** com a escalação gravada, a coluna "Titular?" mostra
"confirmado" ou "banco ou fora". Em Chutes e Faltas cometidas, o quadro **Pela vaga × Bet365** aparece só depois do
apito (antes, seria sugestão de aposta): chance do modelo pela vaga, odd da Bet365 com a chance crua que ela embute
(foto de ~5 min antes, ou a da escalação, ou a de 1 h antes) e, com o jogo encerrado, quanto a vaga fez (jogador +
quem entrou no lugar; "devolvida" se não começou). Só consulta (`player_props.house_view`).

## 41. Tela Jogadores redesenhada (01/12/2026, opção B dos analistas)

Queixa do usuário: confusa, "pouca coleta", junta os times, sem filtro. Diagnóstico dos analistas de UX e de produto:
os "Líderes" usavam só as fotos do ao vivo desde 25/11, enquanto o banco tem 60 mil jogos por jogador; "Destaques
de hoje" era um ranking único de todos os jogos; não havia filtros; as projeções ficavam escondidas na página de cada
jogo. Opção B escolhida pelo usuário (abas; "Acompanhados" fica para depois, se fizer falta):

- **Jogos** (`player_board.games_view`, `/api/explore/props/board`): um dia por vez (hoje e os próximos 3; sem dia
  escolhido, o primeiro com jogos), por campeonato e por jogo, os dois times lado a lado. Cada jogador: chance de
  começar (ou "confirmado" / "banco ou fora" quando a escalação sai), esperado na estatística, chance da linha
  escolhida, últimos 10 jogos em mini barras com quantas vezes chegou à linha e, depois do jogo, o que fez. Filtros de
  estatística, linha, posição e competição. **Ordem por time e escalação, nunca pela chance**; nenhuma odd.
- **Projeções pré-calculadas:** tabela `player_projections` (migração 0038), tarefa `player_projections` a cada 3 h
  para os jogos das próximas 72 h (~3,4 s por jogo; 25 jogos em 105 s). A aba Jogadores da página do jogo também usa
  a projeção guardada.
- **Explorar** (`player_board.explore`): as 20 competições do banco, estatística, período (temporada, últimos 10 ou 5
  jogos; nos dois últimos, média de 30+ minutos por jogo), linha, posição, time e mínimo de minutos; por jogo, por 90,
  acerto da linha ("6 de 10") e forma. `/jogadores/comparar` redireciona para cá.
- **Buscar:** no nosso banco enquanto digita, sem requisição (quem tem uma palavra do nome começando pelo termo vem
  primeiro); a API-Football só no botão "Não achou?".
- **Perfil:** "Temporada atual (API-Football)" e "Nossos números jogo a jogo" com nomes claros.
- Saíram "Em campo agora", "Destaques de hoje" e "Líderes da amostra gravada".
- **Também:** compressão gzip nas respostas da API (a aba Jogos com 20 jogos: 587 KB → 61 KB) e a aba ativa voltou a
  ficar sublinhada em todas as telas (o Base UI marca `data-active`, e o estilo procurava `data-selected`).
- 622 testes no backend.

**Ajuste no mesmo dia (pedido do usuário: "muito poluído"; a ordem por titular não faz sentido ao escolher uma
estatística):** uma tabela só por jogo, igual à da página do jogo (`components/players/players-table.tsx`, usada nos
dois lugares): os dois times juntos com o nome na cor de cada lado, **ordenada pelo esperado** na estatística (toque no
cabeçalho para titular ou nome), todas as linhas como colunas (1+, 2+…), os 12 primeiros com "ver todos", últimos 10
em mini barras. Saíram a fileira de linhas e o acerto "x de 10" da aba Jogos; competição e posição viraram caixas de
seleção. A página do jogo ganhou os últimos 10. Nenhuma odd na tabela.

**Segundo ajuste (pedido do usuário: "fazer o drill"):** a aba Jogos virou um passo a passo obrigatório: **1. dia →
2. competição → 3. jogo → 4. estatística**, e só então a tabela daquele jogo. Entre a competição e o jogo, o quadro
**"Quem o modelo mais espera"**: os 3 maiores esperados de cada estatística (chutes, chutes no gol, faltas cometidas e
sofridas, desarmes, defesas) nos jogos por começar da competição, só titulares prováveis (60%+) ou confirmados, com a
chance da primeira linha; tocar abre o jogo naquela estatística. É descrição da projeção, sem odd e sem a palavra
"sugestão": o modelo de jogadores não provou valor contra a casa (`player_board._leaders`).

**Escalação ✓ / ✗ (02/12/2026, pedido do usuário):** coluna **Escalação** separada de **Titular provável**: ✓ verde
para titular confirmado, ✗ para quem ficou fora dos 11, "aguardando" até a escalação sair; ordenável pelo cabeçalho e
com o filtro "Só titulares confirmados". O coletor passou a buscar a escalação de **todos** os jogos acompanhados
(antes, só os com chutes de jogador na Bet365), a partir de 50 min antes, a cada 5 min, até 20 jogos por requisição;
escalação que só sai depois do apito é gravada pela foto do ao vivo, sem requisição a mais. As odds de props continuam
só nos jogos do estudo, e o protocolo só conta esses jogos. As telas se atualizam sozinhas a cada 2 minutos.
623 testes no backend.

## 42. Tela Competições redesenhada (02/12/2026, opção B dos analistas)

Diagnóstico (UX e produto): copas vazias com o mesmo peso das ligas, 4 cartões de números soltos e sem referência,
países em inglês, forma sem sentido de leitura, jogos sem link e quase nada dos 66 mil jogos do banco. Opção B
escolhida pelo usuário: **a liga inteira lado a lado**, em passos (`services/league_board.py`, sem requisição nova):

1. **Competição:** "Todas (comparar)" ou uma liga; copas sem jogos vão para "+ mais", com o motivo.
2. **O que ver:**
   - **Tabela** geral, só em casa ou só fora (casa e fora já vinham na resposta da API; `parse_standings`), com a
     coluna **Ainda disputa**: melhor e pior colocação ainda possíveis (`table_context.possible_positions`) contra as
     faixas da liga (título, vagas, rebaixamento); "garantido" só quando é certo. Pedido do usuário na última rodada do
     Brasileirão (times brigando por Libertadores e contra o rebaixamento).
   - **Rodadas:** resultados e próximos da mesma rodada, com link ao jogo e árbitro; sem rodada na fonte (copas,
     Championship), sexta a segunda é uma rodada e terça a quinta outra.
   - **Times em números:** a favor, contra e total por jogo (gols, xG, chutes, chutes no gol, escanteios, faltas,
     cartões), temporada ou últimos 10/5, casa e fora, ordenável.
   - **Árbitros:** cartões por jogo (amarelo 1, vermelho 2) no histórico de 3 temporadas e nesta, contra a média da
     liga, e os próximos jogos com árbitro anunciado (nome completo pareado com o abreviado do histórico).
3. **Comparador de ligas:** gols, +2,5, ambos marcam, mandante, empate, escanteios, cartões, chutes e xG da temporada,
   com a seta contra as 3 temporadas anteriores e a média das ligas.

Correção: a forma da API-Football vem com o jogo mais recente primeiro (conferido com o Flamengo); a tela agora mostra
do mais antigo ao mais recente. 630 testes no backend.

**"Ainda disputa" no jogo e no agente de notícias (02/12/2026, pedido do usuário):** a aba Notícias e contexto da página
do jogo abre com "O que cada time ainda disputa" (`league_board.match_stakes`): posição, pontos, jogos que faltam e a
faixa possível, da classificação em cache (sem requisição) ou, sem ela, da tabela montada pelo banco. A pesquisa do
agente de notícias recebe essa linha como contexto, calculada pelos dados, só para saber o que procurar (rodízio de quem
não disputa nada, poupança); o Claude não a registra como fato. Continua fora de modelo, sinal e regra: o contexto da
tabela foi reprovado 3 vezes (Europa, Brasileirão e 11 ligas). No começo de temporada, quem ainda alcança 3 faixas
aparece como "em aberto". 631 testes no backend.

## 43. Tela Clubes redesenhada, parte 1 (02/12/2026, opção B dos analistas)

Diagnóstico: mais de 200 cartões com o mesmo clube repetido em liga e copa, forma invertida e misturando competições,
frequências de mercado ("Mais de 2,5") repetidas de Jogos da semana, elenco sem números e jogos sem link.
Opção B escolhida pelo usuário (`services/club_board.py`, sem requisição nova; migração 0039: índice por time e data em
`player_match_stats`, o elenco caiu de 2,8 s para 0,06 s):

- **Lista em passos:** competição (ligas; copas em "+ copas", só com quem não tem liga acompanhada) → tabela-índice com
  posição, forma (do mais antigo ao mais recente) e próximo jogo; busca em todas as competições.
- **Clube:** cabeçalho com posição e "Ainda disputa"; abas **Visão geral** (forma de 10 jogos em todas as competições,
  próximos jogos com descanso e o que cada lado disputa, 4 números contra a média da liga), **Números** (7 estatísticas a
  favor e contra por jogo contra a média da liga; só a liga ou todas, casa/fora, temporada/últimos 10/5), **Jogos**
  (placar e intervalo, xG, chutes, escanteios e cartões a favor e contra, link ao jogo; times de copa só com o placar) e
  **Elenco** (jogos, titularidades, minutos, gols, assistências, chutes, cartões e nota do nosso banco; a lista da
  API-Football completa quem ainda não jogou).
- **Correção:** o `FormStrip` lê as letras da API (W/D/L); com as nossas em português, a derrota "D" aparecia como "E".
  `fromPortuguese` converte.
- **Parte 2 (a seguir):** Padrões (gols por faixa de minuto, primeiro gol, viradas, 1º × 2º tempo, contra fortes e
  fracos), com a amostra em cada quadro.

**Parte 2 (02/12/2026): aba Padrões** (`club_board.patterns`): gols feitos e sofridos por faixa de minuto, primeiro gol
e o resultado depois, viradas, vezes que esteve na frente e não venceu, 1º × 2º tempo e desempenho contra os terços da
tabela. Pelos eventos de cada jogo (`match_events_history`), só nos jogos em que os gols dos eventos batem com o placar
(gol anulado pelo VAR fica de fora); gol contra conta para quem se beneficiou; pênalti perdido não conta. Cada quadro
mostra a amostra; padrão em poucos jogos engana e virar regra exige pré-registro. 635 testes no backend.

## 44. Jogos da semana redesenhado (02–03/12/2026, opção B dos analistas)

**Correção de princípio (achado do analista de produto):** a lista mostrava o modelo de contagem **sem a calibração**
e selos "acima da folga" antes do apito (ex.: Palmeiras × Coritiba, cartões mais 3,5, +28,1 pts). Com a calibração v2
(b ≈ 0,45 nos cartões), a mesma diferença é +11,4 pts. `lines.calibrated_ladder` passou a valer na lista (`upcoming`)
e no Pré-jogo do jogo (`view`); antes só o `value_board` corrigia. As frequências também pintavam de verde e vermelho a
diferença contra o mercado.

**Tela nova** (`services/week_board.py`, `/api/explore/week`; sem requisição): passos dia → competição; quadro
"Onde o modelo espera mais" (3 jogos por cartões, escanteios e chutes no gol, sem odd); tabela de jogos ordenável com
gols (o mercado sem margem: o modelo de gols foi reprovado; aparecem ~48 h antes, com as odds), cartões, escanteios e
chutes no gol esperados contra a média da liga, árbitro com cartões por jogo contra a liga, descanso, "ainda disputa"
(escondido quando os dois estão "em aberto") e escalação; a seta de cada jogo abre "saiu em X de 10" (mandante em casa,
visitante fora; linha = média da liga arredondada para baixo + 0,5; abaixo de 6 jogos, apagado). Sem odds e sem "acima da
folga": o preço da casa fica no Pré-jogo do jogo, calibrado. `/linhas` leva ao Pré-jogo do jogo (ou a esta tela),
`/frequencias` e `/odds-de-valor` a esta tela; saíram os componentes antigos (`components/markets/*`) e o cartão do
escanteio dos 10 minutos (o estudo segue com o cartão próprio em Observação). 638 testes no backend.

## 45. Notícias redesenhada e desfalques pela API-Football (03/12/2026, opção B dos analistas)

- **Desfalques pelos dados** (`services/injuries.py`, migração 0040, tarefa `injuries` a cada 6 h): `/injuries?ids=`
  traz 20 jogos por requisição; a primeira coleta trouxe 301 desfalques em 35 jogos com 2 requisições. "Fora" ou
  "dúvida", motivo em português, lista trocada a cada coleta (quem volta some).
- **Titular habitual fora:** com a escalação oficial, quem começou 3+ dos últimos 5 jogos e não está entre os 11.
- **Tela Notícias em passos** (dia → competição → mostrar: todos, com desfalques, escalação saiu, com notas): uma linha
  por jogo; ao abrir, por time, "pelos dados", "titular habitual fora" e as notas (web e suas, com a idade); "+ nota"
  grátis ligada ao jogo e "Pesquisar com o Claude" discreto, com a faixa de custo. O mesmo painel está na aba Notícias e
  contexto da página do jogo; `/noticias?jogo=` abre o jogo.
- **Claude:** custo e modelos foram para Sistema › Claude; **Notícias no Sonnet 5.5** (decisão do usuário; o Professor
  segue no Opus). A pesquisa aceita todas as competições acompanhadas, recebe os desfalques já conhecidos (procura o que
  falta) e não duplica notas ao pesquisar de novo.
- **Jogadores:** selo "fora/dúvida" ao lado do nome nas tabelas (a projeção não muda) e quem está fora sai de "Quem o
  modelo mais espera".
- **Princípio:** tudo é contexto; a estratégia de desfalques foi reprovada (o fechamento já embute a escalação).
- **CI:** voltou a passar (mypy em `strategies.py`; páginas de redirecionamento sem ler `searchParams` no servidor).
  641 testes no backend.

## 46. Tela Hoje redesenhada (03/12/2026, proposta conjunta dos analistas aprovada pelo usuário)

- **Decisões do sistema hoje** (`services/today_board.py`, no mesmo `/api/games/today`, sem requisição nova): a próxima
  decisão com horário e "em X min", as seguintes (Diário pré-live e estudos de linhas 70 min antes; escalação ~40 min
  antes, buscada a partir de 50 min; estudo dos chutes do jogador com a escalação; apito), as registradas do dia por
  origem (Diário, Estudos lacradas, Múltiplas) e o que está sendo esperado. Escalação que não sai até 20 min antes
  aparece como "atrasada", em vez de sumir. Jogo sem odds antecipadas mostra que o Diário não decide.
- **Jogos em três blocos** (Agora, Mais tarde, Encerrados recolhido), com uma ficha de competição no lugar das 4 linhas
  de filtros: chance 1·X·2 pelo mercado sem margem (ao vivo, pelo modelo v2), escalação ✓, fora/dúvida por time,
  "ainda disputa" e registros (abre as anotações agrupadas). Nada de odd de casa antes do apito.
- **Ontem** recolhido: só Diário e Múltiplas (acerto contra o que a casa esperava, unidades); estudos só em contagem.
- **Faixa curta** (nenhum modelo provou vantagem, banca fictícia parada, Estudos) e linha discreta "Coleta ok" quando
  não há problema; "atualizado há X" no cabeçalho.
- **Jogos da semana** começa em amanhã, com atalho para Hoje. Saíram componentes sem uso (`side-cards`, `path-to-bank`).
- 643 testes no backend.

## 47. Ao vivo redesenhado e buracos na coleta (03–04/12/2026, opção B dos analistas)

- **Origem:** em 03/12, às 17:12 de Brasília, a bateria do notebook acabou e o Windows desligou; Docker e banco
  voltaram sozinhos às 18:44. Tottenham × Fulham ficou sem fotos de 14' a 88', e a tela não dizia isso: o gráfico ligava
  os pontos e os escanteios do trecho apareciam todos aos 88'. Recomendação: notebook na tomada em dia de jogo.
- **Buracos** (`live_insights.gaps`): 4+ minutos sem foto com a bola rolando (intervalo, pênaltis e jogo parado não
  contam). Só exibição: o índice de pressão dos protocolos não mudou (está congelado no hash) e os estudos ao vivo já
  exigiam uma foto recente antes de cada lance. A API marca os lances somados do trecho (`after_gap`), os períodos
  incompletos e a janela dos últimos 10 minutos sem dados.
- **Lista** (`/api/live/board`): blocos Agora, Mais tarde e Encerrados hoje (recolhido), com chance 1·X·2 (mercado sem
  margem antes; modelo ao vivo depois), frase dos últimos 10 minutos, coleta (ok, atrasada ou falha com minutos) e
  selo discreto de gol ou vermelho nos últimos 5 minutos (sem som nem cor de urgência). As colunas dependem da largura
  da lista (container queries). Saíram as abas de situação e a ordem por pressão ou chutes.
- **Ficha do jogo:** placar com o aviso "sem dados de X' a Y'"; chance agora ao lado do mercado antes do apito (gráfico
  da chance recolhido); Resumo com os últimos 10 minutos (frase, chutes, no gol, escanteios e xG do trecho, gráfico de
  pressão), momentos-chave (gols, vermelhos, VAR, pênalti perdido) com a linha do tempo completa ao abrir, e **"Este jogo
  nos estudos"** (`/api/live/matches/{id}/studies`): em quais estudos ao vivo o jogo entra e quanto rendeu de amostra
  (gols qualificados, checkpoints válidos), anotações por origem. Só participação: nada de resultado (estudos lacrados).
  Abas Estatísticas (períodos incompletos marcados), Jogadores, Escalação (com desfalques e "ainda disputa") e Mercado
  só na página do jogo, depois do apito.
- **Gráficos:** trecho sem fotos em cinza com "sem dados" (barras próprias no gráfico de pressão, porque a área marcada
  saía deslocada no eixo de minutos com barras empilhadas); a linha de posse para no buraco. O componente de área do
  ECharts não estava registrado (`MarkAreaComponent`).
- 645 testes no backend.

## 48. Regra de escanteio do 1º tempo (04–05/12/2026, pedido do usuário)

- **Regra 25** ("pressão com escanteios recentes" só no 1º tempo, 20'–40', pressão ≥ 40 por 5 min e 2+ escanteios em
  10 min, mercado "mais um escanteio até o intervalo", uma entrada por jogo): no replay de 117 jogos gravados desde 25/11
  disparou 1 vez (devolvida). **Desligada.**
- **Variações no replay** (+4 no N): 1 escanteio em 10 min, pressão por 3 min e as duas juntas deram o mesmo disparo
  único; antes do intervalo, a pressão sustentada é rara e é ela que segura a regra. Sem a pressão: 11 disparos, 8
  ganhas, 2 devolvidas, 1 perdida, casa ~40%, odd média 2,36. Amostra mínima e escolhida depois de ver: não é achado.
- **Regra 26** ("2 escanteios em 10 min, 20'–40'", sem pressão): ativa, com critério registrado na hipótese: só
  entradas depois do registro; 100 entradas decididas; lucro médio > 0 (t unilateral, p < 0,05); prazo 31/05/2027.
- **N de tentativas: 50** (a variação que virou regra não conta duas vezes).
- **Dois defeitos achados em 05/12/2026, no primeiro sábado da regra 26:**
  - **Condição ignorada:** com `pressure_side: "none"`, `alerts.check` voltava "ok" logo depois de minuto e placar, sem
    olhar escanteios, chutes, chutes no gol e xG dos últimos 10 min. A regra 26 disparava em qualquer jogo com preço
    entre 20' e 40'. Agora, sem time em foco, essas condições valem para os dois times somados. O replay de 25/11 a 04/12
    citado acima (11 disparos) também media a regra sem a condição; com ela: 8 disparos, 6 ganhas, 2 perdidas, +6,0
    unidades (mesma configuração, sem soma no N; continua não sendo achado).
  - **Liquidação da escada de escanteios:** "Over N" da escada de 3 vias com exatamente N escanteios era devolvida;
    na casa, "Exactly" é outro resultado, então perde. Afeta `corners_limit_ht` e `corners_limit_ft` (as entradas antigas
    de outras regras não tinham odd).
  - **Em 05/12:** a regra 26 registrou 6 entradas; só 3 cumpriam a condição (Bristol City × Swansea, Rayo Vallecano ×
    Levante, Frosinone × Inter). As outras 3 (Chelsea × Liverpool, Augsburg × Köln, Aston Villa × Crystal Palace) não.
  As 3 que não cumpriam foram apagadas em 05/12/2026 com autorização do usuário; a regra 26 fica com 3 entradas válidas.

## 49. Resultado do CLV 24 a 48 h antes (05/12/2026)

O estudo `clv_early_pinnacle_v1` (código `eeb7e19a`, seção 19) atingiu 300 entradas com fechamento e foi congelado às
19:13 de Brasília de 05/12/2026. **Reprovado:** CLV médio −5,0% contra a Pinnacle sem margem de 1 h antes (p = 1,0);
contra a odd crua de fechamento, −0,5%. Comprar a Pinnacle 1 a 2 dias antes, onde o modelo vê valor, não antecipa o
movimento da linha: o preço quase não anda na direção escolhida, e o que sobra é a margem. ROI das entradas −20,7%.

**Previsão dos estudos em duas fases (06/12/2026).** O escanteio 10' aparecia "atrasado", com 0,4 jogo por dia e fim em
2028. A coleta estava normal (101 de 115 jogos encerrados das 11 competições válidos; a calibração de 100 fechou em
05/12): a previsão dividia os jogos de teste pelos dias desde o registro, incluindo a calibração. Agora o ritmo da fase
de teste conta do início dela (`phase_started_at`). Ritmo real ~10 jogos por dia: os 300 de teste ficam para ~janeiro.

## 50. Medições do preço e regras do "funil" do usuário (06/12/2026)

**Medições descritivas (fora do N, nenhuma aposta):**

- **Odds de jogador (Bet365, via API-Football, 59 jogos):** da escalação (~50 min) ao fechamento (~5 min), 96–100% das
  odds de chutes e faltas ficaram iguais; de 24–48 h antes ao fechamento, nos chutes, 23% subiram e 15% caíram (odd
  média 2,67 → 2,73). A odd de jogador não "derrete" perto do apito; titulares e reservas andam igual (a casa devolve
  quem não começa). Parte do "igual" pode ser atraso da fonte.
- **Antecipada → 1 h antes (122 jogos, chance sem margem):** gols "mais" −0,34 pt (Pinnacle) e −0,23 (Bet365); zebra
  do 1x2 −0,16; escanteios −0,07; cartões −0,17, com 11% das linhas andando 3+ pts nos dois sentidos. Movimentos
  muito menores que a margem: buscar o preço cedo, sozinho, não acha odd desajustada.
- **Ritmo por minuto no 1º tempo:** gols (66.216 jogos) ~2,5 por 100 jogos por minuto dos 6' aos 40', 2,8 dos 41' aos
  45' e 5,7 no acréscimo; escanteios (148 jogos gravados) também sobem no fim do tempo. O modelo ao vivo v2 e as casas
  já usam o ritmo por faixa de minuto.
- **Gol depois dos 60':** 66% dos jogos (62% com 0 × 0 aos 60'). O "+1 gol limite FT" aos 60' acerta ~2 em 3 sem
  filtro nenhum; à odd ao vivo típica (~1,43), isso dá −5,6%.

**Motor de regras (pedido do usuário):** mercado `corners_asian_ht` (asiático de escanteios do 1º tempo, linha total
+ 1, gravado em `corners_ht`; exatamente a linha no intervalo devolve), cenários de placar (`scenarios`: empate;
favorito pelas odds pré-jogo perdendo por 1; diferença de 1 com expulsão no time que está ganhando; basta um) e
acumulados do jogo do time em foco (`min_shots_on_total`, `min_possession_total`). Campos novos no valor padrão não
mudam o hash das configurações antigas (o N não infla). O segundo amarelo passou a contar como expulsão nas condições.

**5 regras do usuário registradas e ativas em 06/12/2026, 15:50 de Brasília** (regras 27 a 31; **N de tentativas:
55**). Funil comum: pressão 50+ por 5 min (no lugar dos ataques perigosos, que a fonte não tem), 60%+ de posse no jogo
e 4+ chutes no gol no jogo, do mesmo time; uma entrada por jogo, à odd do minuto.

| # | Regra | Minuto | Condição extra | Mercado |
|---|---|---|---|---|
| 27 | Gol 1º tempo | 25'–32' | sem gol | mais um gol até o intervalo |
| 28 | Canto limite 1º tempo | 32'–38' | sem gol; 2+ escanteios dele em 10 min | escada do 1º tempo, total + 0,5 |
| 29 | Canto asiático 1º tempo | 38'–42' | sem gol; 2+ escanteios dele em 10 min | asiático do 1º tempo, total + 1 |
| 30 | Canto asiático 2º tempo | 80'–85' | 2+ escanteios dele em 10 min | asiático do jogo, total + 1 |
| 31 | Gol limite FT | 65'–70' | um dos 3 cenários de placar | mais um gol até o fim |

Critério de cada uma: só entradas depois do registro; 100 entradas decididas; lucro médio > 0 (teste t unilateral,
p < 0,05); prazo 31/05/2027; ajustes só pelo laboratório. **Replay nos 149 jogos gravados (só leitura):** o funil
quase não dispara (0, 0, 1, 2 e 1 disparos), porque exige os três filtros no mesmo time.

**Incidente:** as regras foram gravadas antes de reiniciar o coletor; um ciclo (18:51 UTC, um jogo) falhou na
validação e foi isolado por `evaluate_safely`. Lição: reiniciar o coletor **antes** de registrar regras com campos
novos.

**Versão solta, pedida pelo usuário no mesmo dia (regras 32 a 36; N de tentativas: 60).** As regras 27 a 31 foram
desligadas (continuam registradas e no N). Funil solto: 55%+ de posse no jogo e 2+ chutes no gol no jogo, do mesmo
time, sem a pressão; nas de escanteio, 1+ escanteio dele nos últimos 10 min. Cortes escolhidos **só pela frequência**
de disparos no replay de 150 jogos, sem olhar o lucro (estrita: 0–2 disparos por regra; solta: ~11, 1, 4, 9 e 27+).
Mesmo critério e prazo. O canto limite do 1º tempo continua raro (sem gol + linha do momento na escada).

**APPM próprio (06/12/2026, pedido do usuário).** Nenhuma fonte grátis entrega ataques perigosos: conferido com
requisições reais na API-Football Pro (17 estatísticas por time, sem ataques) e na Sportmonks com a chave do usuário
("Football Free Plan": escanteios, posse, gols, assistências, dribles e cartões; os tipos 43 e 44 não vêm). O ataque
perigoso é anotado por scouts e vendido em feeds pagos; as APIs baratas que o trazem revendem casas de apostas ou raspam
sites (proibido). O usuário recusou pagar agora. No lugar, o **APPM próprio** (`live_insights.danger`): lances de perigo
por minuto = (chutes de dentro da área + chutes no gol + escanteios) ÷ minutos, no jogo e nos últimos 10 min; só com a
API-Football (a Sportmonks grátis não tem chutes de dentro da área). Escala medida em 160 jogos, por time: mediana ~0,18
no jogo e 0,20 nos últimos 10; 10% mais fortes ≥ 0,33 e ≥ 0,40–0,50. No Ao vivo (Estatísticas e Últimos 10 minutos), no
glossário e nas regras (`min_appm_total`, `min_appm_10`, sem mudar o hash das configurações antigas). Regra nova com
APPM soma 1 no N.

**Exploração do APPM próprio na Máquina do tempo ao vivo (06/12/2026, pedido do usuário).** 8 configurações (+8 no N,
**N de tentativas: 68**): time em foco com APPM dos últimos 10 min ≥ 0 (controle), 0,4, 0,6 e 0,8, minutos 15–85,
pausa de 15 min, uma unidade à odd ao vivo do minuto; mercados "próximo gol do time" e "próximo escanteio do time";
155 jogos gravados. Exploração (mesmos jogos que sugeriram a ideia), não prova:

| Mercado | APPM 10 min | Entradas | Acerto | Mercado sem margem | ROI |
|---|---|---|---|---|---|
| Próximo gol | ≥ 0 | 719 | 40,1% | 42,5% | −16,3% |
| Próximo gol | ≥ 0,4 | 457 | 37,2% | 42,5% | −23,0% |
| Próximo gol | ≥ 0,6 | 228 | 44,7% | 44,1% | −11,4% |
| Próximo gol | ≥ 0,8 | 87 | 46,0% | 46,3% | −10,4% |
| Próximo escanteio | ≥ 0 | 658 | 52,9% | 55,7% | −4,9% |
| Próximo escanteio | ≥ 0,4 | 421 | 53,2% | 55,8% | −4,3% |
| Próximo escanteio | ≥ 0,6 | 210 | 53,8% | 56,5% | −6,8% |
| Próximo escanteio | ≥ 0,8 | 82 | 54,9% | 60,3% | −9,3% |

Leitura: com APPM alto o time em foco marca mais o próximo gol (40% → 46%), mas a odd ao vivo já cai junto (o mercado
dava 42,5% → 46,3%); no escanteio, o acerto quase não sobe e o mercado sobe mais. Nenhum corte acerta mais que o mercado
sem margem por mais que alguns décimos de ponto, e a margem ao vivo (~8%) leva todos ao prejuízo. As entradas de um jogo
não são independentes (pausa de 15 min), então os p já são otimistas. Nenhuma validação foi aberta.

## 51. Especialista em gols e resultado e Estratégia 6 (08/12/2026, aprovada pelo usuário)

**Parecer do especialista (só leitura):** não vale fazer agora um modelo novo de gols ou de resultado. Elo, Dixon-Coles e
os Modelos 4 e 5 ficaram no nível do controle de ruído (CLV −4,9% a −5,3% contra −5,4%); o meta-modelo escolheu ficar
quase só com o mercado; o Modelo 4 já usava a odd como entrada (força relativa e jogo aberto) e somava médias achatadas,
daí o viés do "menos". A falta de xG pesa pouco: o fechamento da Pinnacle já embute xG, escalação e notícias. A
literatura documenta lucro por preço (casas que demoram a copiar o consenso, Kaunitz e outros, 2017), não por previsão.
Gols e vitória continuam fora do Diário pré-live e das múltiplas.

**Estratégia 6 (N +2, N de tentativas: 93):** a regra da Estratégia 4 (melhor odd entre casas nomeadas pagando 2%+ acima
da chance justa da Pinnacle na foto de sexta/terça, odd 1,40–5,00) em mais/menos 2,5 e handicap asiático, 15 ligas. No
handicap, o CLV só conta com a mesma linha no fechamento. Condição fixada antes: a validação só roda se a exploração
tiver CLV contra a Pinnacle > 0 com p < 0,05. A exploração estourou a memória do container (768 MB) na primeira
execução, que ficou como "interrompida"; as duas rodaram com o limite do `api-dev` subido para 2,5 GB e devolvido a 768 MB
logo depois.

| Teste | Temporadas | Apostas | CLV Pinnacle | CLV Betfair | CLV média | ROI (IC 95%) | Veredito |
|---|---|---|---|---|---|---|---|
| 6a exploração | 2016/17–2022/23 (apostas só desde 2019/20) | 163 | +5,0% (p < 0,001) | – | −0,4% | +2,9% (−16% a +23%) | inconclusivo |
| 6b reserva | 2023/24–2025/26 | 98 | +3,9% (p < 0,001) | −3,4% | −2,5% | +2,9% (−20% a +27%) | inconclusivo |

Leitura: a Bet365 de sexta realmente fica do lado para onde a Pinnacle anda até o fechamento, mas contra a Betfair e a
média do mercado no fechamento o CLV é negativo. Nesses jogos a Pinnacle discorda do resto do mercado, e o resultado não
decide quem tem razão (ROI dentro do ruído). Poucas oportunidades: o football-data.co.uk só tem a Pinnacle nestes
mercados desde 2019/20 e a Bet365 copia a Pinnacle mais rápido aqui que no 1X2. Não é achado; o estudo ao vivo
`slow_book_pinnacle_v1` já mede esta ideia em todos os mercados daqui para frente. Segundo uso das temporadas reservadas
como prova (`time_machine.HOLDOUT_PRIOR_USES = 2`): resta um.

## 52. Teto do peso da calibração v2 (08/12/2026, decisão do usuário)

Às 08:13 de Brasília o handicap de cartões passou de 300 previsões e saiu da lista "em calibração". O ajuste da v2
deu b = 1,5 (o teto antigo): a correção ampliava a discordância do modelo com a Pinnacle, e as 8 entradas do Diário
pré-live do dia tinham diferenças de 6 a 24 pontos (Roma × Sporting 54% contra 34%). Com 300 previsões, um b no teto
é ruído provável, e em 30/11 as diferenças de 12–20 pontos acertaram 28% contra 65% previstos. Agora
`calibration.SLOPE_RANGE = (0, 1)`: a calibração só encolhe a diferença, nunca aumenta; ajustes gravados acima do
teto são limitados na leitura. Reajuste feito na hora: handicap de cartões com b = 1,0. As 8 entradas de 08/12
ficam como foram decididas. Estudos lacrados não usam a v2 (nenhum muda).

## 53. Odd mínima nas regras ao vivo (08/12/2026, pedido do usuário)

No dia 08/12 a regra 36 entrou a 1,20 a 1,44 (é preciso acertar 70–83% só para empatar). Pedido do usuário: entrar só
quando a odd paga 50% ou mais. Campo novo `min_odd` em `alerts.RuleConfig`: com a odd do mercado-alvo abaixo da
mínima, a regra não entra e espera, dentro da janela, o minuto em que a odd chega lá (ao vivo e no replay, pela mesma
`alerts.price_ok`). Odd mínima não é vantagem por si: 1,50 pede 67% de acerto; a regra só tem valor se acerta mais
do que a odd paga.

As regras ativas (26 e 32 a 36) foram desligadas e registradas de novo com odd mínima 1,50 (37 a 42), com o mesmo
critério (100 entradas decididas, lucro médio > 0 com p < 0,05, prazo 31/05/2027), contando só entradas depois do
registro. **N de tentativas: 100** (+6; o +1 anterior, de 93 para 94, é uma exploração registrada em 08/12).

## 54. Revisão das estratégias: corte automático e analistas (09/12/2026, pedido do usuário)

Pergunta do usuário: o sistema se reinventa e corrige as entradas sozinho? Resposta: em parte (calibração diária,
modelos refeitos a cada 6 h, laboratório, monitor de drift), mas o Diário e as Múltiplas não se desligavam quando iam
mal. Pedido: corte automático e, antes de mexer, "passar pelos analistas para investigar o motivo do red e sugerir
melhorias".

`services/strategy_review.py` (migração 0041, tarefa `strategy_review` a cada 20 h, tela Resultados → Revisão):

- **Alcance:** cada regra ao vivo, o Diário pré-live de cada família e as Múltiplas de cada família. Estudos
  pré-registrados ficam de fora (resultado lacrado até a regra de parada).
- **Corte automático:** 100+ entradas decididas, acerto abaixo do que a casa sem margem previa (teste z unilateral,
  p < 0,05) e lucro negativo. A regra ao vivo fica inativa; o Diário e as Múltiplas da família param de registrar.
  Volta só pelo usuário ("Reativar").
- **Analistas:** o código separa o resultado em margem (o que se perderia se a casa sem margem estivesse certa,
  soma de p·odd − 1) e acerto (o resto); olha recortes por faixa de odd, minuto, placar, mercado, lado, casa, liga,
  diferença do modelo e pernas, e a primeira metade contra a segunda. Recorte marcado só com 20+ entradas e
  z ≤ −1,96 (exigente porque são muitos recortes de uma vez).
- **Propostas por regras fixas** (o Claude não cria nem decide, regra 3): "o prejuízo é a margem" (acerto dentro do
  que a casa previa, 30+ entradas) e "testar sem o recorte" (com o ajuste concreto quando existe: odd mínima, janela de
  minutos, odd máxima, diferença máxima, mercado ou casa excluídos). O Claude (modelo do Professor) explica os números
  e as propostas; sem chave ou orçamento, ficam os números.
- **Aprovar:** numa regra ao vivo, vira regra nova "… · revisão N" com o mesmo critério (100 entradas, lucro médio > 0
  com p < 0,05, prazo 31/05/2027), soma 1 no N e a antiga é desligada; no Diário e nas Múltiplas, vira um ajuste da
  família, que só aperta. Tudo o que foi visto nos mesmos jogos só vale se confirmar nos jogos seguintes.
- **Quando:** corte todo dia; revisão uma vez por semana (semana ISO de Brasília) para as estratégias ativas no
  vermelho com 30+ entradas, no máximo 6 textos; também na hora de um corte e sob pedido na tela.

**Primeira revisão (09/12, 14:19 de Brasília, US$ 0,04):** Diário pré-live · Escanteios, 55 entradas, acerto 49%
contra 53% da casa (p = 0,26), −2,8 unidades, das quais −3,8 são a margem: o vermelho é a margem, não acerto ruim.
Nenhum dos 22 recortes ficou muito abaixo da casa; a segunda metade caiu (39% contra 53%, p = 0,07), para acompanhar.
Nenhuma estratégia perto do corte. 663 testes no backend.

## 55. Modelo 6: gols por time com o xG recente (12/12/2026, pedido do usuário)

O xG por jogo já estava no banco desde a importação do histórico da API-Football (29/11): 16 ligas, desde a metade
de 2022/23 (antes se dizia, por engano, que só haveria xG gravado a partir de março de 2027). O usuário autorizou o
teste oficial nas temporadas reservadas 2023/24–2025/26, terceiro e último uso delas como prova.

- **Modelo** (`forecasting/team_goals.py`, `aux="xg"`; `trials/modelo_6_gols_por_xg.json`): o molde do Modelo 4 com
  o xG feito pelo time e o sofrido pelo adversário no lugar dos chutes no gol. O xG de um jogo só entra depois do
  apito; só prevê e só treina quando os dois times têm 5+ jogos com xG e a liga 100+. 15 ligas europeias,
  aquecimento em 2022/23. Parâmetros do Modelo 4, sem nada escolhido olhando a reserva.
- **Resultado: reprovado.** 725 apostas, CLV −5,85% contra a Pinnacle (p = 1,0) e −5,3% contra a média, ROI −13,7%
  (IC −21,9% a −5,2%), banca quebrada na primeira temporada. Log loss pior que a média do mercado de sexta (1X2
  1,0007 contra 0,9977; mais/menos 0,6776 contra 0,6753) e que o fechamento da Pinnacle.
- **Conclusão:** o mercado já embute o xG recente. A pergunta dos gols por xG no pré-jogo fica encerrada; sem
  replicação em 2026/27 (só rodaria se aprovado). As temporadas reservadas foram usadas 3 de 3 vezes: não valem mais
  como prova. **N de tentativas: 105.**

## 56. Funil do Ruy Rizzo: equação de CG e regra 43 (13/12/2026, pedido do usuário)

O "Hack Funil 97%" do Ruy Rizzo é vendido na Hotmart; o cálculo exato fica no curso. Fontes públicas (blogs de 2021
que repetem o método): APPM = ataques perigosos ÷ minuto, 1+ do time que está melhor; **CG = chutes no gol + chutes
para fora + escanteios, 15+, sem os escanteios sequenciais** (até 1 min do anterior); placar 0 × 0, 1 × 1 ou o melhor
perdendo por 1; escanteio limite com odd 1,70. Nenhuma comprovação dos 93–97% de acerto.

- **CG no motor de regras** (`live_insights.chance_equation`, condição `min_cg_total`): chutes totais da fonte
  (incluem bloqueados) + escanteios não sequenciais, pelo minuto de cada foto. Campo novo sem mudar o hash das
  configurações antigas.
- **Calibragem sem resultado:** aos 75', em 242 jogos gravados, o time melhor tem CG 15+ em 72% (mediana 18) e APPM
  próprio mediano 0,25; 0,33 é o corte dos ~20% mais fortes, usado no lugar do APPM 1+ de ataques perigosos.
- **Regra 43 registrada** (versão provisória até o usuário achar o cálculo exato): 75–88', empate ou favorito perdendo
  por 1 (até 3 gols), CG 15+ e APPM próprio 0,33+ do time em foco, escanteio limite com odd 1,70+, uma entrada por
  jogo; critério de 100 entradas, lucro médio > 0 com p < 0,05, prazo 31/05/2027.
- **Frequência:** no replay dos 242 jogos, 2 disparos (descritivo). O gargalo é o preço: mesmo só com minuto e odd,
  33 jogos; só 41 tiveram preço de escanteio limite entre 75' e 88'. No ritmo atual, a regra não chega a 100 entradas
  no prazo.
- **Variações:** quatro versões mais soltas (sem odd mínima, sem APPM, sem placar, só minuto e odd) passaram pelo
  replay para contar disparos, sem olhar lucro. Pela regra 7, contam. **N de tentativas: 110.**
- **Regra 44, 1º tempo (13/12/2026, pedida pelo usuário):** 35–43', empate ou favorito perdendo por 1 (até 2 gols),
  CG 7+ e APPM próprio 0,33+ do mesmo time, escanteio limite até o intervalo com odd 1,70+, uma por jogo; mesmo
  critério e prazo. CG 7 escolhida sem olhar resultado: aos 35', 65% dos times melhores chegam a 7 (aos 75', 72%
  chegam a 15). Só 26 de 242 jogos tinham preço na janela; no replay, 2 disparos (descritivo). **N de tentativas: 111.**

## 57. Foto final recuperada ao religar (14/12/2026, pedido do usuário)

Em 13/12 o notebook desligou sem aviso às ~16:53 de Brasília (provável bateria) e só voltou em 14/12 às 10:18. Seis jogos
dos 7 dias anteriores estavam sem a foto final, e as entradas deles esperavam o CSV.

- **Recuperação** (`live_feed.recover_finals`): ao ligar e a cada 15 minutos, o coletor busca a ficha final dos jogos com
  apito entre 3 horas e 7 dias atrás sem foto final; uma requisição para até 20 jogos, só jogos encerrados. O buraco no
  meio do jogo continua marcado, e nenhuma regra de alerta é avaliada com essa foto.
- **Liquidação com coleta parada:** "não saiu mais gol/escanteio" só vale com a foto final. Nos mercados até o intervalo,
  a última foto do 1º tempo só serve se for do minuto 45; antes disso, os gols saem dos eventos e os escanteios ficam
  sem resultado. Um alerta antigo estava nessa situação (foto aos 39').
- **Estudos que processam cada jogo uma vez** (pressão contra a odd, quando o gol tende a sair) esperam a foto final por
  até 7 dias. Regras, amostras e critérios não mudaram. Os registros dos jogos recuperados foram conferidos e estavam
  certos. Outros 3 de 228 jogos do estudo da pressão contra a odd (20545, 20547 e 20826, de 29/11) tinham entrada
  registrada sem o fim do jogo visto. Conferidos com a foto final em 14/12, com autorização do usuário
  (`scripts/fix_pressure_odds_stalled.py`): nenhuma das 3 entradas mudou. A conferência ficou anotada no estudo.
- **Primeira execução:** 6 jogos em uma requisição. 683 testes no backend.

## 58. De 11 para 45 competições (15–16/12/2026)

Pedido do usuário, que preferiu incluir já ("pode colocar para validar junto") em vez de esperar as 100 entradas do
método dele.

- **34 novas:** 10 ligas que já tinham ~10 temporadas no banco (França, Holanda, Portugal, Turquia e as divisões
  inferiores de Inglaterra, Itália, Espanha, Alemanha e França); 16 ligas novas (Escócia, Bélgica, Grécia, Áustria,
  Suíça, Dinamarca, Polônia, Arábia Saudita, Japão, Austrália, México, MLS, Argentina, Colômbia, Peru e Chile); 8 copas
  (Liga Inglesa, Inglaterra, Itália, Rei, Alemanha, Portugal, Conferência e Sul-Americana).
- **Quem usa:** o método do usuário, o diário do sistema, as múltiplas e as regras ao vivo. A regra do método não
  limita competições; a ampliação está anotada no registro dele e no das múltiplas "Time marca" (98 de 100 entradas
  liquidadas no momento da mudança).
- **Quem não usa:** os estudos registrados (pressão v2, pressão contra a odd, sinal de gol, escanteio 10', valor das
  linhas, casa lenta, chutes do jogador) e o laboratório seguem nas 11 competições de origem (`leagues.STUDY_LEAGUES`,
  congelada). Os pesos dos modelos de contagem também só são treinados nas ligas de antes (`lines.TRAIN_LEAGUES`).
- **Histórico** (`scripts/import_new_leagues.py`, ~650 requisições): as 3 últimas temporadas das ligas novas (2 nas de
  ano civil), com placar dos 90 minutos, intervalo, árbitro e estatísticas; nas 10 ligas do football-data, os jogos que
  faltavam desde novembro. Daqui para frente, a tarefa `player_stats` preenche as estatísticas na mesma consulta.
- **Cota e ritmo:** odds antecipadas a cada 15 min em pequenos lotes (no máximo 15 jogos com bola rolando, para não
  abrir buraco nas fotos); nas ligas novas, a foto é renovada a cada 12 h, 6 h e 3 h conforme o jogo se aproxima. As 11
  de origem seguem com 3 h.
- **Erro achado e corrigido:** com nomes parecidos, 5 clubes novos caíram no cadastro de outro (Melbourne City, Gimnasia
  de Mendoza, Al-Okhdood, FC Cajamarca e Sant Andreu). Agora, código diferente na fonte é sempre outro clube; 198 jogos
  foram reatribuídos e conferidos contra a fonte, antes de qualquer decisão. O Erzurumspor (dois cadastros) ficou só com o atual.
- **Cuidado na leitura:** com tantas ligas, alguma vai parecer ótima por sorte. O julgamento é do conjunto; escolher uma
  liga depois de ver o resultado é um teste novo (soma no N). **N de tentativas: 111** (inalterado).

## 59. Método do usuário: avaliação das 100 entradas (16/12/2026)

Critério registrado em 12/12: lucro médio > 0 (teste t unilateral, p < 0,05) e acerto acima da chance da casa sem margem.

| Medida | Resultado |
|---|---|
| Acertos | 57 de 100 (a casa previa 49,8) |
| Lucro | +8,54 u (+8,5% por entrada) |
| p do lucro | 0,19 (exigido < 0,05) |
| CLV médio | +0,2% (98 entradas com fechamento) |

**Não aprovado:** a parte do acerto passou, a do lucro não. As 100 entradas saíram de só 37 jogos, e entradas do mesmo
jogo não são independentes. O lucro veio de um dia (13/12: +10,29 u); sem ele, o saldo seria −1,75 u.

Por mercado (descritivo): cartões +4,04 u, gols +3,73 u, escanteios +0,82 u, chutes no gol −0,05 u. Escolher agora só os
mercados no verde seria escolher depois de ver o resultado: exige pré-registro novo e soma no N.

## 60. Método do usuário v2: 400 entradas novas (registrado em 16/12/2026, 18:00)

Código `a74d4e3c` (`services/user_method.py`, `PROTOCOL_V2`), pedido pelo usuário depois de o v1 não ser aprovado.

- **Regra:** a mesma do v1, 1 unidade por entrada.
- **Amostra:** só entradas decididas depois do registro; as 100 do v1 e as já decididas em 16/12 ficam de fora. Valem as
  400 primeiras liquidadas; devolvidas não contam.
- **Aprovação:** lucro médio > 0 com p unilateral < 0,05, com o erro agrupado por jogo, e acerto acima da casa sem
  margem.
- **Parada:** uma avaliação só, automática, ao fechar 400; sem isso até 31/05/2027, inconclusivo.
- **Alcance:** com 400 entradas, uma vantagem real do tamanho da vista no v1 (+8,5%) passaria só em cerca de metade das
  vezes. Reprovar não prova que o método não tem vantagem; prova que ela não apareceu com clareza.

Soma 1 no N (112).

## 61. Funil combado (Hack): 10 regras fiéis aos tempos do método (17/12/2026, pedido do usuário)

O usuário passou os tempos e mercados do "Hack" (funil de combos do Ruy Rizzo). A regra 43 só cobria o escanteio
limite numa janela larga (75–88'): o primeiro disparo dela, Ajax × Getafe aos 87', perdeu no escanteio, e o gol saiu.
O método vale para gol e/ou escanteio, e "bomba atômica" é sair os dois.

- **1º tempo:** Over (mais um gol até o intervalo) 22–35'; se não sair gol, Limite (total + 0,5 escanteios) 36–39',
  Asiático (total + 1, devolve no exato) 39–41' e Zoião gol (escanteio limite e gol limite juntos, "na alta") 39–41'.
- **Fim:** Over 60–65'; Limite 85–87'; Asiático 86–88'; Zoião gol 87–89'.
- **Aborto:** gol entre 22' e 35' cancela as entradas do 1º tempo; gol entre 60' e 65' cancela as do fim (campos
  `no_goal_from`/`no_goal_to` das regras ao vivo, também no replay).
- **Comum:** empate ou favorito perdendo por 1; APPM próprio 0,33+ e CG mínima do mesmo time; odd mínima 1,70; uma
  entrada por jogo em cada regra. CG escolhida sem olhar resultado, pelo valor que ~70% dos times melhores atingem no
  início da janela (~290 jogos gravados): 4 aos 22', 7 aos 36–39', 12 aos 60', 18 aos 85–87'.
- **Zoião gol** são duas regras (lado do escanteio e lado do gol), medidas separadas; a "bomba" é as duas ganharem.
  A versão "na baixa" (32'+) e o Zoião canto (+2 escanteios com proteção no exato) ficaram de fora.
- **Regras 45 a 54**, critério de cada uma: 100 entradas, lucro médio > 0 com p < 0,05, prazo 31/05/2027. As regras 43 e
  44 (versão provisória) foram desligadas e seguem no N.
- **Fontes públicas** (blogs e vídeos de quem vende o método): zoião = +2 escanteios com proteção no exato; nenhum dado
  verificável dos 93–99% de acerto anunciados.

Soma 10 no N (122).

## 62. APPM próprio contra o CornerPro (18/12/2026, pedido do usuário)

O usuário consultou o CornerPro no navegador e colou, de 3 jogos gravados pelo coletor, os ataques perigosos e a
tabela "Índice de pressão minuto a minuto" (arquivos em `backend/data/cornerpro/`, fora do Git; nada foi baixado do
site). `scripts/compare_cornerpro.py` compara com os nossos dados. Sofascore descartado de novo: API interna e termos
que proíbem extração (estudo de 23/11).

| Jogo | Mesmo time por cima (minutos) | Correlação da pressão | CornerPro ÷ nosso (ataques do dominante) |
|---|---|---|---|
| Ajax 1 × 2 Getafe | 74% | 0,36 | 2,6 |
| Santos 4 × 0 Botafogo | 59% | 0,29 | 2,8 (0,8 no Santos) |
| Flamengo 0 × 0 Chapecoense | 82% | 0,18 | 3,5 |

- **Quem domina o jogo**, os dois costumam apontar igual; a exceção é o time que ronda a área sem chutar (Botafogo:
  71% de presença na área de ataque, 61 ataques perigosos, levou 4).
- **O minuto não bate:** o índice do CornerPro reage à bola perto da área; o nosso, a chute, xG e escanteio.
- **Sem fator fixo** de conversão (0,8 a 3,5): "APPM 1+" não se traduz num número nosso por regra de três.
- **Corte no jogo todo:** o APPM próprio separou os times com APPM 1+ no CornerPro dos demais (menor dos 1+: 0,38;
  maior dos demais: 0,36). Com 0,33, deu a mesma resposta em 5 de 6 times.
- **Fórmulas, minuto a minuto (janela de 5 min):** APPM próprio 0,45; chutes + escanteios 0,48; todos os chutes 0,51;
  todos os chutes + no gol 0,53. A melhor por minuto (APPM v2) não separa os times no jogo todo (Flamengo 0,31 contra
  Getafe 0,42).
- **Leitura:** as regras 45 a 54 são o funil com a nossa régua, não uma cópia do Hack. Seguem como estão.

**Versão 2 pronta, não registrada** (`scripts/register_funnel_v2.py`): as regras 45 a 54 com a fórmula (`own` ou
`shots`, campo novo `min_shot_rate_total`) e o corte escolhidos depois de ~5 jogos a mais na comparação, sem olhar
resultado. Registrar soma 10 no N.

## 63. Hack + posse e apelidos das regras (18/12/2026)

- **Apelidos** (pedido do usuário): as 16 regras ativas ganharam nomes curtos, só no campo `name` (fora do hash da
  configuração; critério e N inalterados): Hack Over/Limite/Asiático/Zoião HT e FT (45 a 54), Solto Gol HT, Canto HT,
  Asiático HT, Asiático FT e Gol FT (38 a 42) e Canto Relâmpago (37). As desligadas mantêm o nome original.
- **Hack + posse** (pedido do usuário; `scripts/register_hack_possession.py`): as regras 45 a 54 com posse de 55%+ no
  jogo do mesmo time do APPM e da CG (`min_possession_total`), registradas como regras 55 a 64 ("Hack+P ..."), mesmo
  critério (100 entradas, lucro médio > 0 com p < 0,05, prazo 31/05/2027). As 45 a 54 seguem ativas para comparar.
  Os alertas do Hack colados pelo usuário mostram só APPM e Equação de CG; a posse é uma hipótese do usuário.
  **N de tentativas: 132.**
- **Hack + posse + chutes no gol** (pedido do usuário no mesmo dia; `scripts/register_hack_shots_on.py`): depois de
  comparar as duas entradas do Hack Over HT (Sydney: 74% de posse e 1 chute no gol, perdeu; Frosinone: 45% e 4, ganhou),
  regras 65 a 74 ("Hack+PC ..."): as 45 a 54 com posse de 55%+ e 3+ chutes no gol no 1º tempo ou 5+ no fim, do mesmo
  time, mesmo critério. Hack, Hack+P e Hack+PC seguem ativos para comparar. **N de tentativas: 142.**

## 64. Estratégia 7: contra os times populares (21/12/2026, pedido do usuário)

- **Hipótese** (Levitt, 2004): as casas encurtam a odd dos clubes de maior torcida, e o adversário fica caro demais.
  Regra: em jogo com só um time popular, apostar no adversário vencer (1X2), odd de sexta (média das casas), 1,40–5,00,
  aposta fixa. Lista fixada pela torcida antes de olhar resultados (`forecasting/popular_teams.py`): 27 clubes em 8
  ligas europeias, 2016/17 a 2025/26 (`trials/estrategia_7_contra_populares.json`).
- **Reprovada:** 881 apostas, acerto 26,1% (odd média 3,66), ROI −11,3% (IC −21,3% a −1,2%), CLV −6,5% contra a
  Pinnacle (p = 1,0), banca quebrada na 4ª temporada. Pior que o controle "zebra".
- **Descritivo declarado antes** (`scripts/describe_popular_teams.py`, todos os 7.986 jogos com fechamento da Pinnacle,
  sem filtro de odd): o popular venceu **66,6%** contra **63,7%** previstos (z = 5,65), em 7 das 8 ligas (só a
  Bundesliga abaixo). É o **contrário** da hipótese. As casas comuns põem mais margem no lado do **adversário** (média
  das casas: +8,3% contra +4,4% no popular; BetVictor igual nos dois lados), o desenho do viés favorito–azarão, não o
  de encurtar o popular.
- **Não é achado:** o "a favor do popular" foi visto depois, pode ser só o viés favorito–azarão (os populares são quase
  sempre favoritos) e o controle "favorito" teve CLV −3,8%. Testar exige pré-registro novo em jogos que ainda não
  aconteceram (o histórico com fechamento da Pinnacle já foi todo usado nesta pergunta).
- **N de tentativas: 185.**

## 65. A favor dos times populares, em jogos nunca olhados (21/12/2026, pedido do usuário)

- **Por quê:** no descritivo da Estratégia 7 (seção 64), o popular venceu 66,6% contra 63,7% previstos pela Pinnacle
  em 2016/17–2025/26, visto depois. O usuário pediu uma resposta pelo histórico, não pelos próximos meses.
- **Amostra limpa:** 2012/13 a 2015/16 das 8 ligas (32 CSVs do football-data.co.uk com o fechamento da Pinnacle,
  baixados um a cada 4 s e lidos direto do arquivo, **sem gravar no banco**) e 2026/27 já disputados com fechamento da
  OddsPapi. Antes do registro, só cabeçalhos e nomes foram conferidos.
- **Registrado às 14:47 de Brasília** (`popular_favorites_v1`, código `828dfa18`; `services/popular_protocol.py`,
  `scripts/register_popular_favorites.py`) e rodado uma vez: o popular vence (1X2) na odd de fechamento da Pinnacle,
  sem filtro de odd; aprovação com 500+ jogos, vitórias acima do previsto (p < 0,05) e lucro médio > 0.
- **Aprovado:** 3.589 jogos, o popular venceu **65,3%** contra **62,8%** previstos (z = 3,23, p = 0,0006), lucro médio
  **+1,9%** na odd da Pinnacle. 2012–2016: 65,6% contra 63,0% (3.377 jogos, z = 3,27, +2,5%).
- **Ressalvas (descritivo declarado antes):**
  - 2026/27 sozinho: 61,3% contra 60,6% (212 jogos, z = 0,22), ROI −6,3%. Pouca amostra, mas sem sinal recente.
  - Na faixa do Agente de Risco (odd 1,40–5,00): 55,4% contra 54,0% (2.302 jogos, p = 0,085), +1,3%. A sobra está
    sobretudo nos favoritos muito fortes (odd < 1,40), que o Agente de Risco não deixa apostar.
  - Controle (favoritos não populares, 7.500 jogos): 47,5% contra 48,1%, sem sobra. Mas a chance média do controle
    (48%) é bem menor que a dos populares (63%): o controle não separa por completo popularidade de favorito forte.
  - Com 186 tentativas, p = 0,0006 não passa numa correção total (0,05 ÷ 186 ≈ 0,0003).
  - O lucro é na odd de fechamento da Pinnacle (inacessível do Brasil). Nas casas comuns, a margem no lado do popular
    (~4,4%) é maior que a sobra.
- **Leitura honesta:** o mercado parece subestimar um pouco os clubes de grande torcida quando são muito favoritos, mas
  o efeito não aparece na faixa de odds permitida nem nos jogos recentes, e não dá lucro nas casas comuns. Não gera
  sinal nem aposta. **N de tentativas: 186.**

## 66. Múltipla de valor (21/12/2026, pedido do usuário)

- **Ideia:** a versão do método do usuário ("pequenas múltiplas para somar odd 2") em que as pernas não são escolhidas
  por frequência, e sim pelo valor contra a casa. A múltipla só multiplica o que cada perna tem: margem (−5% por perna
  vira −10% na dupla) ou vantagem.
- **Regra** (`services/multiples.py`, família `value`; registro `multiple_value_v1`, código `8b3d69ab`, 15:00 de
  Brasília; `scripts/register_value_multiple.py`): perna = entrada do Diário do sistema já congelada (+5 pts, odd
  1,40–5,00, uma por família por jogo, calibração v2), de jogo que ainda não começou; dupla de jogos diferentes com
  odd total até 3,00, a de maior chance combinada; cada jogo em uma múltipla só; 1 unidade fixa; liquidação como a
  casa (meia vitória ou meia derrota no handicap entra pelo fator da perna).
- **Por que até 3,00:** as pernas do Diário começam em 1,40, então uma dupla nunca fica abaixo de 1,96. Na simulação
  das duas semanas anteriores (só odds, sem resultado), até 3,00 daria ~1 dupla por dia (odd média ~2,5); até 4,00,
  ~1,6; até 6,00, ~2,5.
- **Critério:** 100 múltiplas liquidadas, lucro médio > 0 com teste t unilateral p < 0,05 e acerto acima da chance
  combinada da casa sem margem; prazo 31/05/2027. Resultado de cada múltipla à mostra.
- **Não é independente** do Diário nem do estudo do Diário de cartões (mesmas entradas). A revisão semanal não corta
  nem ajusta esta múltipla enquanto ela corre. **N de tentativas: 187.**

## 67. Pausa das ideias novas, árbitro e régua do CLV (22/12/2026, decisões do usuário)

- **Pausa até 23/02/2027:** com 187 tentativas no N, nenhuma regra, estratégia ou modelo novo até o relatório da
  observação, salvo decisão explícita do usuário. Estudos e regras ativas seguem. O laboratório não abre ciclo novo
  durante a pausa (`lab.NEW_CYCLES_PAUSED_UNTIL`, fora do protocolo para não mudar o hash); o ciclo 1 segue a
  validação registrada.
- **Árbitro nos cartões:** perna de cartões decidida sem árbitro anunciado (ex.: Chelsea × Aston Villa, 21/12) fica sem
  o fator mais forte do modelo. Anotado para a versão 2 do Diário de cartões, depois da regra de parada do estudo; a
  regra atual não muda.
- **Régua do CLV (descritivo, 87 entradas do Diário desde 13/12 com as duas fotos):** a odd mudou desde a decisão em
  14% das entradas na foto de 1 h e em 22% na de ~5 min; CLV médio −0,04% e +0,09%. Pinnacle: mexe em 27% até os 5 min
  (nas 19 que mexeram, 58% caíram; CLV +0,43%, amostra pequena). **Bet365: não mexeu em nenhuma das 15**, então o CLV
  dessas entradas não mede nada; só o acerto contra a casa conta. Julgar a foto de 5 min com ~300 entradas da Pinnacle.
- **Placar do calendário:** atraso de até 1 h (tarefa de hora em hora); nenhum jogo preso nos últimos 10 dias. Sem
  mudança.

## 68. Aviso pessoal no WhatsApp pela Stevo (26/12/2026, pedido do usuário)

- **Para quem:** só o usuário (o número dele ou um grupo em que só ele está; confirmado em 26/12). Publicar sinais
  continua proibido (regra 10, MP 1.394/2026). Toda mensagem leva "estudo no papel, não é recomendação".
- **O que vai:** entrada ao vivo (uma mensagem cada: jogo, minuto, placar, regra, mercado e odd) e o resultado; o
  Diário do sistema num resumo por rodada de decisões; cada múltipla e o resultado. Só entradas registradas nos
  últimos 30 min; resultado só das entradas avisadas (ligar o aviso não despeja o histórico).
- **Como:** o coletor (`workers/live.py`) chama `whatsapp.run_safely` depois das fotos ao vivo e depois das tarefas
  (Diário e múltiplas). `POST https://openapi.stevo.chat/v1/instances/{id}/messages` com `to` e `text`,
  `Authorization: Bearer stevo_sk_…` e `Idempotency-Key`. A tabela `whatsapp_sent` guarda a chave de cada aviso
  (nunca o texto). Rede, limite (429) e instância desconectada (409): tenta na volta seguinte. Chave ou destino
  recusados: anotado, não repete. No máximo 8 mensagens por volta, 3 s entre elas.
- **Cadastro:** Conexões > WhatsApp (Stevo): chave da conta (`stevo_sk_`, permissões `messages:send` e
  `instances:read`, só a instância do usuário), ID da instância e destino. O teste consulta a conexão e não envia.
- **Risco:** a Stevo SM v2 conecta pelo QR Code do WhatsApp Web (não oficial); o número pode ser bloqueado.
  Usar um número próprio, de preferência secundário, e nunca a instância de um cliente.
