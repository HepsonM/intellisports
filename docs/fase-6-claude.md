# Fase 6: Notícias e Escalações (Claude) e Professor

Concluída em 23/11/2026. Orçamento do Claude definido pelo usuário: **US$ 10/mês**. Gasto nos testes: US$ 0,72 em
5 chamadas.

## 1. Regra 3 na prática

O Claude não decide nada. Ele faz três coisas:
- lê texto (as notas do usuário ou a web, pela busca da Anthropic);
- organiza esse texto em fatos com formato fechado;
- explica números que o código já calculou.

Nada que sai dele entra em modelo, sinal, tamanho de aposta ou no Agente de Risco. Também não é o Claude que calcula a
situação na tabela nem as estatísticas de confronto: isso vem dos dados.

## 2. Base do Claude (`services/llm.py`)

- **Teto mensal.** Antes de cada chamada, o pior caso precisa caber no que resta do mês (horário de Brasília); se não
  couber, a chamada é recusada sem ir à API. O pior caso soma:
  - entrada estimada;
  - `max_tokens` inteiro como saída;
  - buscas e páginas, no caso da pesquisa.
- **Custo real gravado** em `llm_usage`, também quando a chamada falha. Entram os tokens, o cache e as buscas
  (US$ 0,01 cada). Preços da tabela de 03/11/2026: Opus 5.5 US$ 4/20, Sonnet 5.5 US$ 2/10, Haiku 5.5 US$ 0,10/0,50
  por milhão de tokens.
- **Modelo por uso.** Notas e pesquisa usam um modelo, o Professor usa outro; os dois começam no Opus 5.5, o
  recomendado pela documentação. O usuário troca na tela.
- **Saída validada.** JSON com esquema estrito e validação pelo Pydantic.
- **Falhas sem gravação.** Recusa, resposta cortada ou formato errado não gravam nada. O texto de exceções externas
  nunca chega à tela.
- **Cache do system prompt** e fallback no servidor para recusas: `fallbacks: "default"` no Opus e no Sonnet.

## 3. Notícias e escalações

**Feeds RSS (verificados em 23/11/2026):** dos 8 feeds verificados, 6 proíbem leitura automatizada, armazenamento
ou processamento por IA:
- BBC;
- Sky;
- ge (Globo, cláusula 7.3);
- Marca;
- Gazzetta;
- Football Italia (cobra £ 500 por item).

AS e kicker ficam em zona cinzenta: reservam a mineração de dados e bloqueiam os robôs da Anthropic. **Nenhum feed é
usado.** O código continua pronto para uma fonte licenciada (`FEEDS` vazio). As 100 manchetes do ge lidas por um
clique antes da verificação foram apagadas com autorização do usuário.

**Highlightly:** fica de fora por decisão do usuário. A seção 7 dos termos proíbe usar os dados para "support any
gambling, betting, wagering… operations".

**API-Football grátis:** não cobre a temporada atual. Segundo relatos de 20/11/2026, o plano grátis vai só até 2024.

**O que ficou:**
1. **Notas do usuário.** Você cola o que leu e o Claude organiza em fatos por time e jogo.
   - O time sai de uma lista fechada de ids, e o jogo é ligado pelo código.
   - O texto é tratado como dado, nunca como instrução.
2. **Pesquisar com o Claude**, em cada jogo. É a mesma busca na web do chat: a Anthropic busca e lê, respeitando o
   `robots.txt`, e o nosso código não baixa nenhuma página.
   - Limites: até 4 buscas e 3 páginas, com no máximo 6 mil tokens por página.
   - Os fatos voltam pela ferramenta `registrar_fatos` (esquema estrito), cada um com a URL da fonte.
   - Se a API devolver `pause_turn`, o pedido é reenviado e a busca continua de onde parou.
   - **Ajuste depois do teste real.** A versão com filtragem dinâmica gastou as buscas ajustando o próprio código e não
     registrou nada. Com as versões básicas (`web_search_20250305` e `web_fetch_20250910`), o mesmo jogo
     (Chapecoense × Palmeiras) rendeu **13 fatos com fonte**, mas custou **US$ 0,42**, porque cada página lida entrava
     inteira. O limite de 6 mil tokens por página foi posto depois disso; o custo com limite ainda precisa ser medido.
     Para gastar menos, o Sonnet custa metade e o Haiku, ~40 vezes menos.
3. **Estatísticas (grátis, sem o Claude)** (`services/match_context.py`):
   - confronto direto (últimos 10);
   - forma dos últimos 6 jogos;
   - média de cartões e escanteios dos últimos 10 jogos.

   Só usa jogos anteriores ao apito. Cartões e escanteios não existem no histórico do Brasileirão.

## 4. Professor (`services/professor.py`)

- **Explicar a aposta:** odd, probabilidade implícita, como o Agente de Risco decidiu o tamanho, resultado, CLV e as
  notícias do jogo. Os números vêm do código. Uma aposta tem um texto enquanto está aberta e outro depois de liquidada.
- **Resumo da semana:** um texto por semana e por número de apostas liquidadas.
- **Textos guardados:** abrir de novo não gasta nada. O prompt proíbe recomendar apostas ou "recuperar perdas" e exige
  lembrar a variância.
- **Teste real:** resumo da semana, US$ 0,022 com o Opus.

## 5. Telas

- **Notícias** (`/noticias`):
  - por liga, com campo de nota e "Organizar com o Claude";
  - em cada jogo, "Estatísticas (grátis)", "Pesquisar com o Claude" e os fatos com link da fonte;
  - cartão de custo do mês, com teto, modelos e últimas chamadas.
- **Banca:** botão "Explicar" em cada aposta e o cartão "Resumo da semana".

## 6. Tabelas e testes

- **Migrações:**
  - 0007: `llm_settings`, `llm_usage`, `news_items`, `news_feed_fetches`, `news_notes`, `professor_notes`;
  - 0008: `llm_usage.web_searches`.
- **Testes:** `test_assistant.py`, com cliente falso (nenhum teste chama a API):
  - custo e cache;
  - teto que bloqueia antes da chamada;
  - recusa, resposta cortada e JSON inválido;
  - erro sem vazar texto;
  - leitura de RSS e Atom;
  - notas manuais;
  - análise com times fora da lista descartados;
  - pesquisa com continuação após `pause_turn` e custo das buscas;
  - Professor com fatos calculados e texto reaproveitado;
  - estatísticas só com jogos passados.
- **Total:** 381 testes no backend. Build, lint e tipos do frontend passando.

## 7. Para a Fase 7

- **Ao vivo** (placar, eventos e gráfico de pressão) e **escanteios, cartões e finalizações do Brasileirão** pedem uma
  fonte licenciada paga (API-Football Pro, ~US$ 19/mês, a confirmar). O football-data.org grátis só dá status e
  placar com atraso.
- **Referência de experiência de uso indicada pelo usuário: CornerPro** (sem API aberta; nada de raspagem). Ideias:
  - lista ao vivo com escanteios;
  - médias da liga por jogo, separadas por mandante e visitante;
  - alertas e "bots" de regras.

  O equivalente ao "Time Machine" deles já existe aqui: o Avaliador, com pré-registro e N.
