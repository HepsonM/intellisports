# Estudo: dá para usar a API do Sofascore? (23/11/2026)

Pedido do usuário: verificar se as APIs do Sofascore (ex.: `https://www.sofascore.com/api/v1/sport/football/live-tournaments`)
são públicas e poderiam servir para tudo, inclusive ao vivo, gráfico de pressão, jogadores e outros esportes.

Método: leitura de páginas institucionais, central de ajuda, robots.txt, repositórios e artigos. **Nenhum endpoint
`/api/` foi chamado**: o próprio uso automatizado é o que estava em questão.

## Conclusão

**Não é uma API pública.** É a API interna que o site usa. O Sofascore diz, na central de ajuda (atualizada em
06/11/2025): *"due to agreements with our data providers, we are unable to share the data sources in the form of API
endpoints"* (por causa de contratos com os fornecedores de dados, não podemos compartilhar os dados como endpoints de
API). <https://sofascore.helpscoutdocs.com/article/129-sports-data-api-availability>

Os Termos e Condições confirmam: raspagem, agregação e solicitações automatizadas são proibidas sem consentimento
explícito (cláusula 2.9), e a extração do banco de dados também (2.8).

Recomendação: **manter a regra do CLAUDE.md (sem raspagem do Sofascore)** e, para o ao vivo, usar fonte licenciada.

## Os motivos

1. **Sem licença.** Não existe API oficial nem licença de dados para terceiros. O que há: publicidade, parcerias de
   mídia e com clubes e **widgets grátis** (um quadro para colar num site, não dados reutilizáveis).
2. **Os dados não são deles para ceder.** Vêm de "fornecedores de dados de primeira linha" não nomeados; o próprio
   gráfico de pressão (Attack Momentum) é uma métrica deles, de fórmula não publicada, feita sobre esses dados
   licenciados. <https://www.sofascore.com/news/how-sofascores-attack-momentum-changed-sport-analysis>
3. **Bloqueio ativo contra robôs.** Relatos de junho a novembro de 2026 em projetos que usam a API: erro 403 com
   "challenge" (desafio anti-robô), IPs de nuvem e até de casa bloqueados, captcha. Passar disso exige simular um
   navegador, roubar cookies de sessão ou resolver captcha: é **contornar uma proteção**, não usar algo liberado.
   Ex.: <https://github.com/oseymour/ScraperFC/issues/93> (12/06/2026). A própria biblioteca não oficial avisa: *"You
   may be at risk via Sofascore's TOS"* (você pode estar violando os termos do Sofascore).
4. **Lei europeia.** A empresa é a Sofa IT d.o.o. (Zagreb, Croácia). Na União Europeia, bases de dados esportivas ao
   vivo podem ter proteção própria (caso Football Dataco × Sportradar, C-173/11, 2012), e os termos de um site que
   proíbem a raspagem podem valer mesmo sem essa proteção (Ryanair × PR Aviation, C-30/14, 2015). Citados de
   conhecimento geral; conferir no EUR-Lex antes de qualquer uso dessa informação.
5. **Fragilidade técnica.** Mesmo ignorando o resto, um sistema ao vivo que depende de driblar um anti-robô quebra a
   qualquer mudança do lado deles, justamente no meio do jogo.

## O que dizem os Termos e Condições (versão de 18/09/2024, colada pelo usuário em 23/11/2026)

Valem também para quem não tem cadastro (cláusula 1.2 aplica as cláusulas 1, 2 e 6 a 14 a todos os usuários).

- **2.9 Interrupção não autorizada:** *"Sobrecarregar o servidor da Sofascore com solicitações automatizadas ou ajudar
  outros a fazer isso é estritamente proibido. [...] O uso do conteúdo do site por meio de incorporação, agregação,
  raspagem ou reprodução sem consentimento explícito é proibido, exceto conforme permitido por lei."*
- **2.8 Segurança do banco de dados:** *"nenhuma extração (cópia) ou utilização (disponibilidade pública) do Conteúdo
  do Banco de Dados, ou de uma parte significativa dele, é permitida sem o consentimento explícito da Sofascore."*
- **2.2:** uso por conta e risco do usuário, *"para uso pessoal"*; *"A Plataforma não deve ser utilizada para
  quaisquer empreendimentos comerciais."*
- **2.11:** *"A Plataforma não é para fins de jogos ou apostas."*
- **14.1 e 14.2:** lei da Croácia e foro na Croácia.

Ou seja: o que o projeto precisaria (coletar de forma automatizada e guardar o histórico de jogos, estatísticas e
pressão) é exatamente o que as cláusulas 2.8 e 2.9 proíbem, e o propósito do projeto (estudo de apostas) é o que a
2.11 diz que a plataforma não serve. Usar o site manualmente, no navegador, para acompanhar jogos continua normal.

## Alternativas licenciadas para o ao vivo (Fase 7)

Preços levantados em 23/11/2026, a confirmar na hora de assinar:

| Fonte | Ao vivo e eventos | Escalações e jogadores | Pressão | Outros esportes | Preço |
|---|---|---|---|---|---|
| **API-Football** | Sim | Sim | Não pronta: dá para calcular dos eventos e estatísticas | Família API-Sports tem APIs separadas (basquete, NBA, futebol americano etc.) | Grátis 100 req/dia; Pro US$ 19/mês; Ultra US$ 29 |
| **Sportmonks** | Sim | Sim | **Sim: Pressure Index por time e minuto** (add-on) | Não verificado | Starter € 29/mês (5 ligas) + xG e Pressure € 24/mês; teste grátis de 14 dias |
| football-data.org | Placar ao vivo a partir de € 12 | Escalações a partir de € 29 | Não | Não | Grátis com atraso |
| StatsBomb open data | Só histórico (eventos com xG) | Sim | Calculável | Algum futebol americano | Grátis, com atribuição (licença não lida) |

O CLAUDE.md já prevê que os pesos do índice de pressão começam como hipótese e só valem depois de testados. Por isso o
caminho mais coerente e barato é **calcular o nosso índice** com os eventos da API-Football (que já está no plano da
Fase 7) e testá-lo pelo Avaliador. O Pressure Index da Sportmonks fica como alternativa paga, se o nosso não for
bom o bastante.
