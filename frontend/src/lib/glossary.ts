export type GlossaryEntry = { id: string; term: string; definition: string };

// Fonte única do glossário: alimenta os tooltips e a página Aprendizado.
export const GLOSSARY: GlossaryEntry[] = [
  {
    id: "odd-decimal",
    term: "Odd decimal",
    definition:
      "Quanto volta para cada R$ 1 apostado, já contando o R$ 1. Odd 2,50: aposta de R$ 10 devolve R$ 25 (lucro de R$ 15) se acertar.",
  },
  {
    id: "probabilidade-implicita",
    term: "Probabilidade implícita",
    definition:
      "A chance que a odd 'diz': 1 dividido pela odd. Odd 2,50 → 1/2,50 = 40%. Ainda inclui a margem da casa.",
  },
  {
    id: "margem",
    term: "Margem da casa (overround)",
    definition:
      "O quanto a soma das probabilidades implícitas passa de 100%. Ex.: 1X2 com 2,10 / 3,40 / 3,60 soma 104,8%: a margem é 4,8%. É o lucro embutido da casa.",
  },
  {
    id: "remocao-margem",
    term: "Remoção da margem",
    definition:
      "Converter as probabilidades implícitas em probabilidades 'justas' que somam 100%. O método proporcional divide pela soma; Shin e power corrigem o viés favorito-zebra.",
  },
  {
    id: "valor",
    term: "Valor (aposta de valor)",
    definition:
      "Quando a chance real estimada é maior do que a odd paga. Odd 2,50 (40%) com chance estimada de 45%: há valor. Sem valor, apostar perde dinheiro no longo prazo.",
  },
  {
    id: "valor-esperado",
    term: "Valor esperado (EV)",
    definition:
      "O ganho médio por real apostado se a mesma aposta fosse repetida muitas vezes: probabilidade × odd − 1. Positivo é bom; a margem torna quase tudo negativo.",
  },
  {
    id: "odd-fechamento",
    term: "Odd de fechamento",
    definition:
      "A última odd antes do apito inicial. Reúne toda a informação e o dinheiro do mercado, por isso é o melhor previsor público que existe.",
  },
  {
    id: "clv",
    term: "CLV (closing line value)",
    definition:
      "Quanto a odd apostada foi melhor que a odd de fechamento sem margem. É a métrica principal: varia muito menos que o lucro e mostra cedo se existe vantagem.",
  },
  {
    id: "casa-afiada",
    term: "Casa afiada",
    definition:
      "Casa de margem baixa que aceita apostadores profissionais e ajusta a linha pelo dinheiro informado (ex.: Pinnacle). A odd dela é a referência do mercado.",
  },
  {
    id: "exchange",
    term: "Bolsa de apostas (exchange)",
    definition:
      "Mercado onde apostadores apostam entre si (ex.: Betfair Exchange). Não tem margem embutida, mas cobra comissão sobre o lucro.",
  },
  {
    id: "1x2",
    term: "1X2",
    definition: "Mercado do resultado final: 1 = vitória do mandante, X = empate, 2 = vitória do visitante.",
  },
  {
    id: "mais-menos",
    term: "Mais/menos 2,5 gols",
    definition:
      "Aposta em o jogo ter 3 gols ou mais (mais de 2,5) ou no máximo 2 gols (menos de 2,5). O ',5' impede o empate da aposta.",
  },
  {
    id: "handicap-asiatico",
    term: "Handicap asiático",
    definition:
      "Dá uma vantagem ou desvantagem de gols a um time e elimina o empate. Ex.: mandante −0,5 precisa vencer; +0,5 ganha com vitória ou empate. Linhas inteiras podem devolver a aposta.",
  },
  {
    id: "ambos-marcam",
    term: "Ambos marcam",
    definition: "Aposta em os dois times fazerem pelo menos um gol cada (sim ou não).",
  },
  {
    id: "banca",
    term: "Banca",
    definition:
      "O dinheiro separado só para apostar (aqui, fictício). Tudo é medido em percentual dela, para uma sequência de perdas nunca quebrar o resto.",
  },
  {
    id: "banca-ficticia",
    term: "Banca fictícia (apostas no papel)",
    definition:
      "Apostas registradas com a odd real do momento, mas sem dinheiro. Mede se a estratégia teria valor, sem risco. É o único modo deste sistema.",
  },
  {
    id: "kelly",
    term: "Critério de Kelly",
    definition:
      "Fórmula do tamanho de aposta que maximiza o crescimento da banca: (odd × p − 1) / (odd − 1). Supõe que p está certo, por isso é agressivo demais na prática.",
  },
  {
    id: "kelly-fracionado",
    term: "Kelly fracionado",
    definition:
      "Apostar só uma fração do Kelly (aqui, no máximo 1/4 e nunca acima de 1% da banca). Protege contra o erro na estimativa da probabilidade.",
  },
  {
    id: "variancia",
    term: "Variância",
    definition:
      "O quanto os resultados oscilam por sorte. Mesmo com valor real, dá para perder por centenas de apostas seguidas; sem valor, dá para ganhar por um bom tempo.",
  },
  {
    id: "roi",
    term: "ROI",
    definition:
      "Lucro dividido pelo total apostado. Muito ruidoso: com 1.000 apostas a odd 2,0, o erro é de cerca de ±3 pontos percentuais.",
  },
  {
    id: "drawdown",
    term: "Drawdown (queda)",
    definition: "Quanto a banca caiu desde o seu ponto mais alto. Aqui, uma queda de 15% pausa o sistema.",
  },
  {
    id: "xg",
    term: "xG (gols esperados)",
    definition:
      "A chance de cada finalização virar gol, somada no jogo. Mede a qualidade das chances criadas, com menos sorte que o placar.",
  },
  {
    id: "appm-proprio",
    term: "APPM próprio (lances de perigo por minuto)",
    definition:
      "Nossa versão do APPM: (chutes de dentro da área + chutes no gol + escanteios) ÷ minutos, no jogo e nos últimos 10 minutos. O APPM dos apps de trader usa ataques perigosos, anotados por scouts e vendidos em feeds pagos; nenhuma fonte grátis os entrega. A escala é outra: por time, a mediana fica perto de 0,18 no jogo e 0,20 nos últimos 10 min; 0,33 no jogo ou 0,40–0,50 nos últimos 10 min já está entre os 10% mais fortes. Descreve o jogo; não é sinal até ser testado.",
  },
  {
    id: "elo",
    term: "Rating Elo",
    definition:
      "Nota de força de cada time que sobe ao vencer e cai ao perder, mais ou menos conforme a força do adversário.",
  },
  {
    id: "poisson",
    term: "Modelo de Poisson",
    definition:
      "Modela os gols de cada time como contagens aleatórias com uma média (ataque × defesa do adversário). Dá a probabilidade de cada placar.",
  },
  {
    id: "dixon-coles",
    term: "Dixon-Coles",
    definition:
      "Ajuste do modelo de Poisson que corrige placares baixos (0x0, 1x0, 0x1, 1x1) e dá mais peso aos jogos recentes.",
  },
  {
    id: "calibracao",
    term: "Calibração",
    definition:
      "Se o modelo diz 60%, deveria acontecer cerca de 60% das vezes. Um modelo bem calibrado é confiável nos números, não só na ordem.",
  },
  {
    id: "brier",
    term: "Brier score",
    definition:
      "Erro quadrático médio entre a probabilidade prevista e o que aconteceu (0 ou 1). Quanto menor, melhor.",
  },
  {
    id: "log-loss",
    term: "Log loss",
    definition:
      "Penaliza muito quem dá probabilidade baixa ao que acabou acontecendo. Quanto menor, melhor; pune o excesso de confiança.",
  },
  {
    id: "vies-favorito-zebra",
    term: "Viés favorito-zebra",
    definition:
      "As casas pagam relativamente pior nas zebras (odds altas) do que nos favoritos. Apostar em zebras costuma perder mais do que a margem média.",
  },
  {
    id: "walk-forward",
    term: "Walk-forward",
    definition:
      "Teste em que o modelo é treinado só com o passado e avaliado no período seguinte, avançando no tempo, como seria na vida real.",
  },
  {
    id: "overfitting",
    term: "Overfitting (sobreajuste)",
    definition:
      "Quando o modelo decora o histórico em vez de aprender um padrão. Brilha no backtest e falha nos jogos novos.",
  },
  {
    id: "vazamento",
    term: "Vazamento de dados",
    definition:
      "Usar, sem querer, informação que só existiria depois do apito (ex.: a odd de fechamento para decidir uma aposta de manhã). Faz o backtest mentir.",
  },
  {
    id: "pre-registro",
    term: "Pré-registro",
    definition:
      "Anotar a hipótese, os mercados, o período e o critério de aprovação antes de testar. Impede ajustar a régua depois de ver o resultado.",
  },
  {
    id: "n-tentativas",
    term: "N de tentativas",
    definition:
      "Quantas estratégias ou regras já foram testadas. Quanto mais tentativas, maior a chance de um resultado bom ser sorte, e mais exigente fica o teste.",
  },
  {
    id: "sharpe-deflacionado",
    term: "Sharpe deflacionado",
    definition:
      "A probabilidade de o lucro por aposta, ajustado pelo risco, ser de verdade positivo, descontando o N de tentativas: compara o resultado com o melhor que se esperaria só por sorte entre N testes. 0,95 ou mais é evidência forte.",
  },
  {
    id: "intervalo-confianca",
    term: "Intervalo de confiança",
    definition:
      "A faixa em que o valor verdadeiro provavelmente está. ROI de −2% com intervalo de −5% a +1%: com essa amostra, não dá para descartar nem um pequeno lucro nem um prejuízo maior. Se o intervalo cruza o zero, o resultado não é conclusivo.",
  },
  {
    id: "controle",
    term: "Teste de controle",
    definition:
      "Um teste com resultado conhecido de antemão (ex.: apostar sempre no favorito perde a margem). Serve para provar que o motor de avaliação não inventa lucro. Não conta no N e nunca é aprovado.",
  },
  {
    id: "quebra-banca",
    term: "Quebra da banca",
    definition:
      "Quando o saldo não cobre mais nem a menor aposta. Quem aposta sem vantagem quebra: nos controles, apostar sempre na zebra quebrou a banca em poucos meses.",
  },
  {
    id: "martingale",
    term: "Martingale",
    definition:
      "Dobrar a aposta depois de cada perda para 'recuperar'. Proibido aqui: não muda o valor esperado e leva à ruína numa sequência ruim.",
  },
  {
    id: "pausa-voluntaria",
    term: "Pausa voluntária",
    definition:
      "Travar o sistema por um número de dias escolhido por você. Pode ser estendida, mas não encurtada nem cancelada antes do prazo.",
  },
  {
    id: "kill-switch",
    term: "Kill switch (Parar tudo)",
    definition:
      'Botão "Parar tudo", no topo de todas as telas: trava as apostas no papel na hora. Parar é um clique; retomar pede confirmação.',
  },
  {
    id: "pressao",
    term: "Índice de pressão",
    definition:
      "Quanto um time está atacando agora: finalizações (no gol e na área valem mais), escanteios e xG dos últimos 10 minutos, com mais peso para o mais recente. Escala de 0 a 100. É hipótese até ser testada.",
  },
  {
    id: "alerta",
    term: "Regra de alerta",
    definition:
      "Condições escolhidas por você (minuto, placar, pressão sustentada) que avisam durante o jogo. Cada regra registrada soma no N de tentativas.",
  },
  {
    id: "stop-diario",
    term: "Stop diário",
    definition:
      "Quando a perda do dia chega ao limite (3% da banca, no máximo), o Agente de Risco pausa as apostas novas até a meia-noite de Brasília. Serve para cortar o impulso de recuperar perdas.",
  },
  {
    id: "exposicao",
    term: "Exposição",
    definition:
      "Quanto da banca está preso em apostas ainda abertas. O limite (5%, no máximo) evita que uma rodada ruim leve um pedaço grande da banca.",
  },
  {
    id: "sinal",
    term: "Sinal",
    definition:
      "Sugestão de aposta gerada por um modelo ou estratégia aprovado no Avaliador, com a justificativa. Só vira aposta no papel com a sua aprovação e o aval do Agente de Risco.",
  },
  {
    id: "observacao",
    term: "Observação no papel",
    definition:
      "Período (aqui, 3 meses) em que o sistema roda como se fosse de verdade, mas só no papel, com as perguntas e os critérios congelados no início. Mede o que acontece fora do histórico, com odds e jogos que ninguém viu antes.",
  },
  {
    id: "regra-parada",
    term: "Regra de parada",
    definition:
      "Quando um teste termina, decidido antes de começar. Olhar o resultado no meio e parar quando ele está bonito faz qualquer ruído parecer descoberta; por isso a tela esconde o resultado até a regra ser cumprida.",
  },
  {
    id: "2fa",
    term: "2FA (dois fatores)",
    definition:
      "Além da senha, o login pede um código de 6 dígitos que muda a cada 30 segundos no aplicativo autenticador do celular.",
  },
];

export const GLOSSARY_BY_ID: Record<string, GlossaryEntry> = Object.fromEntries(GLOSSARY.map((e) => [e.id, e]));
