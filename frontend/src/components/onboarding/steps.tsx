"use client";

import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { DataConnection, useConnections } from "@/components/data-connection";
import { HelpChannels } from "@/components/help-channels";
import { Term } from "@/components/term";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatBrl, formatPct } from "@/lib/api";
import { cn } from "@/lib/utils";

type StepProps = { onReady: (ready: boolean) => void };

const DATA_PROVIDERS = ["football_data_org", "the_odds_api", "oddspapi"];

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="font-heading text-lg font-semibold">{title}</h3>
      <div className="text-muted-foreground flex flex-col gap-2 leading-relaxed">{children}</div>
    </section>
  );
}

function Example({ children }: { children: React.ReactNode }) {
  return <div className="bg-muted/50 text-foreground rounded-lg p-3 font-mono text-sm">{children}</div>;
}

function Acknowledge({ onReady, label }: StepProps & { label: string }) {
  const [checked, setChecked] = useState(false);
  useEffect(() => onReady(checked), [checked, onReady]);
  return (
    <label className="flex min-h-11 items-center gap-3 rounded-lg border p-3">
      <input type="checkbox" className="size-4" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

// --- Passo 1: conceitos mínimos e mini-quiz ------------------------------------------------------------------------

type Question = { id: string; prompt: string; options: string[]; answer: number; explanation: string };

const QUIZ: Question[] = [
  {
    id: "q1",
    prompt: "Uma odd de 2,50 corresponde a qual probabilidade implícita?",
    options: ["25%", "40%", "60%"],
    answer: 1,
    explanation: "1 ÷ 2,50 = 0,40, ou seja, 40%.",
  },
  {
    id: "q2",
    prompt: "Um jogo tem odds 1,90 (mandante), 3,50 (empate) e 4,20 (visitante). Qual é a margem da casa?",
    options: ["0%: as odds são justas", "Cerca de 5%", "Cerca de 20%"],
    answer: 1,
    explanation: "1/1,90 + 1/3,50 + 1/4,20 = 52,6% + 28,6% + 23,8% = 105,0%. O que passa de 100% é a margem: 5%.",
  },
  {
    id: "q3",
    prompt: "O modelo estima 30% de chance para um resultado pago a odd 3,00. Há valor?",
    options: ["Sim, a odd é alta", "Não: o valor esperado é −10%"],
    answer: 1,
    explanation: "Valor esperado = 0,30 × 3,00 − 1 = −0,10. A odd exige mais de 33,3% de chance para ter valor.",
  },
];

function ConceptsStep({ onReady }: StepProps) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const allCorrect = QUIZ.every((q) => answers[q.id] === q.answer);
  useEffect(() => onReady(allCorrect), [allCorrect, onReady]);

  return (
    <div className="flex flex-col gap-6">
      <Section title="Odd decimal e probabilidade implícita">
        <p>
          A <Term id="odd-decimal">odd decimal</Term> diz quanto volta para cada R$ 1 apostado, já contando o R$ 1. A{" "}
          <Term id="probabilidade-implicita">probabilidade implícita</Term> é o inverso dela: é a chance que o preço
          &quot;diz&quot;.
        </p>
        <Example>odd 2,50 → 1 ÷ 2,50 = 40% · aposta de R$ 10 devolve R$ 25 (lucro de R$ 15)</Example>
      </Section>
      <Section title="Margem da casa">
        <p>
          Somando as probabilidades implícitas de todos os resultados, o total passa de 100%. O excesso é a{" "}
          <Term id="margem">margem</Term>: o lucro embutido da casa, cobrado em toda aposta, ganhe ou perca.
        </p>
        <Example>2,10 / 3,40 / 3,60 → 47,6% + 29,4% + 27,8% = 104,8% → margem de 4,8%</Example>
      </Section>
      <Section title="Valor">
        <p>
          Existe <Term id="valor">valor</Term> quando a chance real é maior do que a que a odd paga. O{" "}
          <Term id="valor-esperado">valor esperado</Term> é probabilidade × odd − 1. É o que importa no longo prazo, não
          a taxa de acerto.
        </p>
        <Example>chance real 45%, odd 2,50 → 0,45 × 2,50 − 1 = +12,5% por real apostado</Example>
      </Section>
      <Section title="Variância">
        <p>
          Mesmo com valor real, os resultados oscilam muito. Com odds perto de 2,00, o resultado de 1.000 apostas varia
          cerca de ±3 pontos percentuais só por sorte. Por isso o sistema mede o <Term id="clv">CLV</Term>, que mostra a
          vantagem bem antes do lucro.
        </p>
      </Section>

      <Section title="Mini-quiz">
        <QuizBlock questions={QUIZ} answers={answers} onAnswer={(id, i) => setAnswers((p) => ({ ...p, [id]: i }))} />
      </Section>
    </div>
  );
}

function QuizBlock({
  questions,
  answers,
  onAnswer,
}: {
  questions: Question[];
  answers: Record<string, number>;
  onAnswer: (id: string, option: number) => void;
}) {
  return (
    <div className="text-foreground flex flex-col gap-5">
      {questions.map((q) => {
        const chosen = answers[q.id];
        const answered = chosen !== undefined;
        return (
          <fieldset key={q.id} className="flex flex-col gap-2">
            <legend className="mb-1 font-medium">{q.prompt}</legend>
            {q.options.map((option, i) => (
              <label
                key={option}
                className={cn(
                  "flex min-h-11 items-center gap-3 rounded-lg border px-3",
                  answered && i === q.answer && chosen === i && "border-up",
                  answered && chosen === i && i !== q.answer && "border-down",
                )}
              >
                <input
                  type="radio"
                  name={q.id}
                  className="size-4"
                  checked={chosen === i}
                  onChange={() => onAnswer(q.id, i)}
                />
                {option}
              </label>
            ))}
            {answered && (
              <p className={cn("text-sm", chosen === q.answer ? "text-up" : "text-down")}>
                {chosen === q.answer ? "Certo. " : "Ainda não. "}
                <span className="text-muted-foreground">{q.explanation}</span>
              </p>
            )}
          </fieldset>
        );
      })}
    </div>
  );
}

// --- Passo 2: por que a maioria perde ------------------------------------------------------------------------------

function WhyMostLoseStep({ onReady }: StepProps) {
  return (
    <div className="flex flex-col gap-6">
      <Section title="A margem é um imposto sobre cada aposta">
        <p>
          Quem aposta sem vantagem perde, em média, a <Term id="margem">margem</Term> sobre tudo o que apostou. Com
          margem de 5% e R$ 100 apostados por semana, são cerca de R$ 260 por ano entregues à casa, antes de qualquer
          azar.
        </p>
      </Section>
      <Section title="Acertar muito não é dar lucro">
        <p>
          Apostar sempre em favoritos a odd 1,30 e acertar 75% das vezes parece ótimo, mas o valor esperado é 0,75 ×
          1,30 − 1 = −2,5%. A taxa de acerto alta esconde o prejuízo.
        </p>
      </Section>
      <Section title="Viés de confirmação e memória seletiva">
        <p>
          Lembramos dos acertos e esquecemos os erros. Por isso este sistema registra cada aposta no papel, com a odd do
          momento, e mede tudo contra a <Term id="odd-fechamento">odd de fechamento</Term>.
        </p>
      </Section>
      <Section title='"Recuperar perdas" leva à ruína'>
        <p>
          Aumentar a aposta depois de perder (o <Term id="martingale">martingale</Term>) não muda o valor esperado, só
          aumenta o tamanho do buraco numa sequência ruim. Aqui isso é proibido no código, e um dia ruim pausa o
          sistema.
        </p>
      </Section>
      <Section title="Onde pedir ajuda">
        <div className="text-foreground">
          <HelpChannels />
        </div>
      </Section>
      <Acknowledge onReady={onReady} label="Li e entendi por que a maioria dos apostadores perde dinheiro." />
    </div>
  );
}

// --- Passo 3: a lei no Brasil --------------------------------------------------------------------------------------

const LAW_LINKS = [
  {
    label: "Texto da MP 1.394/2026 (Planalto)",
    href: "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/mpv/mpv1394.htm",
  },
  {
    label: "Tramitação no Congresso",
    href: "https://www.congressonacional.leg.br/materias/medidas-provisorias/-/mpv/175871",
  },
  {
    label: "Ministério da Fazenda: entenda as novas regras",
    href: "https://www.gov.br/fazenda/pt-br/composicao/orgaos/secretaria-de-premios-e-apostas/medida-provisoria-ndeg-1-394-2026-entenda-as-novas-regras-para-as-apostas-de-quota-fixa",
  },
  {
    label: "Lei 14.790/2023, com as revogações anotadas",
    href: "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14790.htm",
  },
];

function LawStep({ onReady }: StepProps) {
  return (
    <div className="flex flex-col gap-6">
      <p className="bg-accent-soft rounded-lg p-3 text-sm">
        Verificado em fontes oficiais em <strong>21/11/2026</strong>. A situação pode mudar: o sistema mostra sempre a
        data da última verificação.
      </p>
      <Section title="Hoje: apostas de quota fixa estão proibidas">
        <p>
          A Medida Provisória 1.394, de 25/09/2026, proíbe no Brasil a exploração, a oferta, a intermediação e a
          publicidade de apostas de quota fixa, inclusive por casas sediadas no exterior. As autorizações das casas
          (domínio .bet.br) foram extintas, os sites saíram do ar em outubro e os bancos não podem processar pagamentos
          de apostas.
        </p>
        <p>
          A MP ainda precisa ser votada pelo Congresso. A vigência foi prorrogada e vai até 04/03/2027. Se não for
          aprovada até lá, perde a validade.
        </p>
      </Section>
      <Section title="O que isso significa para quem aposta">
        <p>
          A MP não prevê punição para o apostador pessoa física, mas também não deixa nenhum caminho legal para apostar:
          não há casa autorizada e não há proteção ao consumidor.
        </p>
      </Section>
      <Section title="Antes da MP: Lei 14.790/2023">
        <p>
          A lei criou o mercado regulado (casas autorizadas pelo Ministério da Fazenda, idade mínima de 18 anos) e o
          imposto de 15% sobre o ganho líquido anual acima da faixa de isenção. Esses artigos foram revogados, mas
          continuam valendo para os fatos anteriores à MP.
        </p>
      </Section>
      <Section title="E este sistema?">
        <p>
          O IntelliSports.AI é uma ferramenta pessoal de estudo, com banca fictícia: não aposta, não intermedia e não
          divulga apostas, e não tem links nem códigos de afiliado de casas. Público: maiores de 18 anos.
        </p>
      </Section>
      <ul className="flex flex-col gap-1 text-sm">
        {LAW_LINKS.map((link) => (
          <li key={link.href}>
            <a
              href={link.href}
              target="_blank"
              rel="noreferrer"
              className="text-primary inline-flex items-center gap-1 underline underline-offset-4"
            >
              {link.label} <ExternalLink className="size-3.5" aria-hidden="true" />
            </a>
          </li>
        ))}
      </ul>
      <Acknowledge onReady={onReady} label="Entendi a situação legal e que aqui tudo é banca fictícia." />
    </div>
  );
}

// --- Passo 4: banca e Kelly fracionado -----------------------------------------------------------------------------

const MAX_STAKE = 0.01;
const KELLY_FRACTION = 0.25;

function parseNumber(value: string): number {
  return Number(value.replace(",", "."));
}

function KellyStep({ onReady }: StepProps) {
  const [bankroll, setBankroll] = useState("1000");
  const [odd, setOdd] = useState("2,20");
  const [prob, setProb] = useState("50");

  const b = parseNumber(bankroll);
  const o = parseNumber(odd);
  const p = parseNumber(prob) / 100;
  const valid = b > 0 && o > 1 && p > 0 && p < 1;
  const edge = valid ? p * o - 1 : 0;
  const fullKelly = valid ? Math.max(0, edge / (o - 1)) : 0;
  const quarter = fullKelly * KELLY_FRACTION;
  const stake = Math.min(quarter, MAX_STAKE);

  return (
    <div className="flex flex-col gap-6">
      <Section title="O que é a banca">
        <p>
          A <Term id="banca">banca</Term> é o dinheiro separado só para apostar (aqui, fictício). Tudo é medido em
          percentual dela: assim, uma sequência ruim nunca quebra o resto. Neste sistema, nenhuma aposta passa de{" "}
          <strong>1% da banca</strong>.
        </p>
      </Section>
      <Section title="Kelly fracionado">
        <p>
          O <Term id="kelly">critério de Kelly</Term> calcula a fração da banca que maximiza o crescimento:{" "}
          <span className="font-mono">(odd × p − 1) ÷ (odd − 1)</span>. Ele supõe que a probabilidade p está certa, e
          ela nunca está. Por isso o sistema usa no máximo <Term id="kelly-fracionado">1/4 de Kelly</Term>, e nunca
          acima de 1%.
        </p>
      </Section>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="k-bankroll">Banca (R$)</Label>
          <Input
            id="k-bankroll"
            inputMode="decimal"
            className="h-11"
            value={bankroll}
            onChange={(e) => setBankroll(e.target.value)}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="k-odd">Odd</Label>
          <Input id="k-odd" inputMode="decimal" className="h-11" value={odd} onChange={(e) => setOdd(e.target.value)} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="k-prob">Chance estimada (%)</Label>
          <Input
            id="k-prob"
            inputMode="decimal"
            className="h-11"
            value={prob}
            onChange={(e) => setProb(e.target.value)}
          />
        </div>
      </div>
      {valid ? (
        <Example>
          <div>Valor esperado: {formatPct(edge)} por real apostado</div>
          <div>Kelly cheio: {formatPct(fullKelly)} da banca</div>
          <div>1/4 de Kelly: {formatPct(quarter)} da banca</div>
          <div>
            Aposta final (teto de 1%): {formatPct(stake)} = <strong>{formatBrl(stake * b)}</strong>
          </div>
          {edge <= 0 && <div className="text-down mt-1">Sem valor: o sistema não aposta.</div>}
        </Example>
      ) : (
        <p className="text-down text-sm">Use banca positiva, odd acima de 1 e chance entre 0 e 100%.</p>
      )}
      <p className="text-muted-foreground text-sm">
        Exemplo padrão: banca de R$ 1.000, odd 2,20 e chance de 50%. O Kelly cheio manda apostar 8,3% (R$ 83). Um quarto
        disso dá 2,1%, e o teto corta para 1%: <strong>R$ 10</strong>.
      </p>
      <Acknowledge onReady={onReady} label="Entendi como o tamanho da aposta é calculado e limitado." />
    </div>
  );
}

// --- Passos 5 e 6: conexões ----------------------------------------------------------------------------------------

function useConnectedReady(providers: string[], onReady: (ready: boolean) => void) {
  const connections = useConnections();
  const ready = (connections.data ?? []).some((c) => providers.includes(c.provider) && c.status === "connected");
  useEffect(() => onReady(ready), [ready, onReady]);
}

function DataSourcesStep({ onReady }: StepProps) {
  useConnectedReady(DATA_PROVIDERS, onReady);
  return (
    <div className="flex flex-col gap-4">
      <p className="text-muted-foreground">
        Cadastre o token de pelo menos uma fonte e use &quot;Testar conexão&quot;. Todas têm plano grátis, suficiente
        até a Fase 4. O histórico de resultados e odds de fechamento vem dos arquivos do football-data.co.uk, que não
        precisam de chave.
      </p>
      <DataConnection provider="football_data_org" />
      <DataConnection provider="the_odds_api" />
      <DataConnection provider="oddspapi" />
    </div>
  );
}

function ClaudeStep({ onReady }: StepProps) {
  useConnectedReady(["anthropic"], onReady);
  return (
    <div className="flex flex-col gap-4">
      <p className="text-muted-foreground">
        A API do Claude alimenta, a partir da Fase 6, o agente de Notícias e Escalações e o Professor. Ela nunca decide
        probabilidade, valor ou aposta: só lê, contextualiza e explica. Defina um limite de gastos no console da
        Anthropic. Este passo é opcional por enquanto: dá para seguir com &quot;Próximo passo&quot;.
      </p>
      <DataConnection provider="anthropic" />
    </div>
  );
}

// --- Passo 7: primeiro backtest guiado -----------------------------------------------------------------------------

const BACKTEST_QUIZ: Question[] = [
  {
    id: "b1",
    prompt:
      'O controle "sempre no favorito" teve ROI de −2,2% e CLV de −3,8% contra a Pinnacle, em 4.509 apostas. O que isso mostra?',
    options: ["O favorito é uma boa aposta, só faltou sorte", "Sem vantagem, quem aposta paga a margem"],
    answer: 1,
    explanation:
      "O CLV negativo mostra que, em média, a odd apostada era pior que a justa de fechamento: a perda vem da margem, não do azar.",
  },
  {
    id: "b2",
    prompt: "Um teste teve ROI de +4%, com intervalo de confiança de −6% a +14%. Ele dá lucro?",
    options: ["Sim, o ROI é positivo", "Não dá para saber: o intervalo inclui o zero"],
    answer: 1,
    explanation:
      "O intervalo mostra onde o ROI verdadeiro provavelmente está. Se ele vai do prejuízo ao lucro, a amostra não decide nada.",
  },
  {
    id: "b3",
    prompt: "Por que o CLV é a métrica principal, e não o ROI?",
    options: ["Porque é mais fácil de calcular", "Porque varia muito menos e mostra a vantagem antes do lucro"],
    answer: 1,
    explanation:
      "O ROI depende de quem ganhou cada jogo e oscila muito. O CLV compara preços: em poucas centenas de apostas já diz se a odd batia o mercado.",
  },
  {
    id: "b4",
    prompt: "Você testou 50 variações de uma regra e a melhor teve ROI de +8%. O que o Sharpe deflacionado faz?",
    options: ["Desconta a sorte de ter escolhido a melhor entre 50", "Aumenta a confiança, porque foram muitos testes"],
    answer: 0,
    explanation:
      "Entre 50 regras sem vantagem nenhuma, alguma sempre parece boa. O Sharpe deflacionado compara com o melhor resultado esperado só por sorte.",
  },
];

function BacktestStep({ onReady }: StepProps) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const allCorrect = BACKTEST_QUIZ.every((q) => answers[q.id] === q.answer);
  useEffect(() => onReady(allCorrect), [allCorrect, onReady]);

  return (
    <div className="flex flex-col gap-6">
      <Section title="O que o Avaliador faz">
        <p>
          Ele testa uma ideia contra o histórico sem deixar o modelo ver o futuro: cada jogo é decidido com a odd de
          sexta ou terça à tarde, e o resultado só chega depois do jogo (<Term id="walk-forward">walk-forward</Term>).
          Antes de rodar, a hipótese e o critério de aprovação ficam congelados no{" "}
          <Term id="pre-registro">pré-registro</Term>.
        </p>
      </Section>
      <Section title="Abra um controle e leia o resultado">
        <p>
          Os <Term id="controle">controles</Term> têm resultado conhecido de antemão e servem para provar que o motor
          não inventa lucro. Abra a tela{" "}
          <Link href="/avaliacao" className="text-primary underline underline-offset-4">
            Avaliação
          </Link>
          , escolha &quot;Controle 2: sempre no favorito&quot; e procure:
        </p>
        <ul className="ml-5 list-disc">
          <li>
            o <Term id="roi">ROI</Term> e o seu <Term id="intervalo-confianca">intervalo de confiança</Term>;
          </li>
          <li>
            o <Term id="clv">CLV</Term> contra a Pinnacle, a Betfair e a média, cada um separado;
          </li>
          <li>
            a banca ao longo do tempo, até a <Term id="quebra-banca">quebra</Term>;
          </li>
          <li>
            a <Term id="calibracao">curva de calibração</Term>: o mercado é bem calibrado, então os pontos ficam colados
            na diagonal.
          </li>
        </ul>
      </Section>
      <Section title="Confira o que você leu">
        <QuizBlock
          questions={BACKTEST_QUIZ}
          answers={answers}
          onAnswer={(id, i) => setAnswers((p) => ({ ...p, [id]: i }))}
        />
      </Section>
    </div>
  );
}

// --- Passo 8: primeira aposta no papel ----------------------------------------------------------------------------

const PAPER_QUIZ: Question[] = [
  {
    id: "p1",
    prompt: "Banca de R$ 1.000. Um modelo aprovado vê 52% de chance numa odd 2,10. Quanto o Agente de Risco aposta?",
    options: ["R$ 83,60 (Kelly cheio)", "R$ 20,90 (1/4 de Kelly)", "R$ 10,00 (teto de 1% da banca)"],
    answer: 2,
    explanation:
      "Valor esperado = 0,52 × 2,10 − 1 = 9,2%. Kelly cheio = 9,2% ÷ 1,10 = 8,4%; 1/4 de Kelly = 2,1%. O teto de 1% vence: R$ 10.",
  },
  {
    id: "p2",
    prompt: "Você perdeu 3% da banca hoje. O que acontece?",
    options: [
      "Dá para apostar mais para recuperar ainda hoje",
      "O sistema pausa as apostas novas até a meia-noite (Brasília)",
      "Nada muda",
    ],
    answer: 1,
    explanation: "É o stop diário. Aumentar a aposta para recuperar perdas é exatamente o que o sistema proíbe.",
  },
  {
    id: "p3",
    prompt:
      "Você apostou a 2,00 e o jogo fechou a 1,85 na Pinnacle (odd justa perto de 1,90). Você perdeu a aposta. Foi uma boa aposta?",
    options: [
      "Não: perdeu dinheiro",
      "Sim: o CLV foi positivo (a odd era melhor que a justa de fechamento); no longo prazo, é isso que dá lucro",
    ],
    answer: 1,
    explanation:
      "Uma aposta isolada é quase só sorte. O CLV mede se você pegou um preço melhor que o mercado no fechamento: é o sinal de vantagem que aparece primeiro.",
  },
];

function PaperBetStep({ onReady }: StepProps) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const allCorrect = PAPER_QUIZ.every((q) => answers[q.id] === q.answer);
  useEffect(() => onReady(allCorrect), [allCorrect, onReady]);

  return (
    <div className="flex flex-col gap-6">
      <Section title="Sinal e palpite">
        <p>
          Um <strong className="text-foreground">sinal</strong> só vem de um modelo ou estratégia aprovado no Avaliador.
          Hoje nenhum foi aprovado (os testes da Fase 4 não mostraram <Term id="valor">valor</Term> depois da{" "}
          <Term id="margem">margem</Term>), então a fila de sinais fica vazia. É o sistema sendo honesto.
        </p>
        <p>
          Um <strong className="text-foreground">palpite manual</strong> é seu. Ele passa pelas mesmas regras e serve
          para medir, com o mesmo rigor, se os seus palpites batem o fechamento (<Term id="clv">CLV</Term>).
        </p>
      </Section>
      <Section title="Do clique ao registro">
        <ol className="ml-5 list-decimal">
          <li>
            Em{" "}
            <Link href="/apostas" className="text-primary underline underline-offset-4">
              Sinais e apostas
            </Link>
            , atualize as odds de uma liga (gasta 3 créditos da The Odds API).
          </li>
          <li>Escolha um jogo e uma seleção. A odd é a média das casas na foto de até 30 minutos.</li>
          <li>
            O Agente de Risco mostra cada verificação e o tamanho: <Term id="kelly-fracionado">1/4 de Kelly</Term>, no
            máximo 1% da banca. Você não escolhe o valor.
          </li>
          <li>
            Registrada, a aposta é liquidada pelo placar e ganha o CLV quando o fechamento for importado. Tudo fica em{" "}
            <Link href="/banca" className="text-primary underline underline-offset-4">
              Banca
            </Link>
            .
          </li>
        </ol>
        <Example>
          Banca R$ 1.000 · odd 2,10 · modelo 52% → valor esperado +9,2% → Kelly cheio 8,4% → 1/4 = 2,1% → teto 1% = R$
          10,00
        </Example>
        <p>
          Registrar uma aposta não é obrigatório para concluir este passo. O botão <strong>Parar tudo</strong>, no topo
          da tela, trava tudo na hora.
        </p>
      </Section>
      <Section title="Confira o que você leu">
        <QuizBlock
          questions={PAPER_QUIZ}
          answers={answers}
          onAnswer={(id, i) => setAnswers((p) => ({ ...p, [id]: i }))}
        />
      </Section>
    </div>
  );
}

// --- Passo 9: ao vivo, pressão e alertas --------------------------------------------------------------------------

const LIVE_QUIZ: Question[] = [
  {
    id: "l1",
    prompt: "No gráfico de pressão, as barras do mandante ficaram altas por 8 minutos seguidos. O que isso garante?",
    options: [
      "Que ele vai marcar",
      "Nada: é uma hipótese ainda não testada; só mostra que ele está finalizando e cobrando escanteios",
    ],
    answer: 1,
    explanation:
      "A pressão ainda não provou que prevê gol. Ela descreve o jogo; quem testa se ela antecipa algo é o Avaliador, com muitos jogos.",
  },
  {
    id: "l2",
    prompt: "Por que criar uma regra de alerta soma no N de tentativas?",
    options: [
      "Porque cada regra inventada olhando jogos é mais uma tentativa de achar um padrão, e muitas tentativas geram acertos por sorte",
      "Por burocracia",
    ],
    answer: 0,
    explanation:
      "Com regras suficientes, alguma parece funcionar só por acaso. Contar as tentativas é o que separa achado de sorte.",
  },
  {
    id: "l3",
    prompt:
      "No plano grátis da API-Football, os dados ao vivo chegam com 3 a 7 minutos de atraso. O que isso significa?",
    options: [
      "Dá para reagir antes do mercado",
      "Quando o alerta chega, o mercado já viu o lance; serve para estudar, não para correr",
    ],
    answer: 1,
    explanation: "As casas recebem dados em segundos. Com minutos de atraso, o alerta é material de estudo.",
  },
];

function LiveStep({ onReady }: StepProps) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const allCorrect = LIVE_QUIZ.every((q) => answers[q.id] === q.answer);
  useEffect(() => onReady(allCorrect), [allCorrect, onReady]);
  return (
    <div className="flex flex-col gap-6">
      <Section title="O gráfico de pressão">
        <p>
          Em{" "}
          <Link href="/ao-vivo" className="text-primary underline underline-offset-4">
            Ao vivo
          </Link>
          , escolha um jogo em andamento e clique em Acompanhar. A cada ~2 minutos, o sistema grava uma foto com placar,
          finalizações, escanteios e <Term id="xg">xG</Term>. Cada barra do gráfico é um minuto: o mandante para cima, o
          visitante para baixo, com gols e cartões marcados.
        </p>
        <p>
          A pressão olha os últimos 10 minutos, com mais peso para o agora. Finalização no gol e dentro da área valem
          mais que chute de longe. Os pesos são uma hipótese: ainda não sabemos se a pressão prevê gols.
        </p>
      </Section>
      <Section title="Probabilidades ao vivo">
        <p>
          O modelo parte das odds pré-jogo sem <Term id="margem">margem</Term> e atualiza com o placar, o tempo que
          falta e as expulsões. É como o mercado &quot;deveria&quot; andar; não gera apostas ao vivo.
        </p>
      </Section>
      <Section title="Sua primeira regra de alerta">
        <p>
          Na mesma tela, em Regras de alerta: escolha a faixa de minutos, o placar e a pressão sustentada; exigir
          finalizações e escanteios juntos reduz os alarmes falsos. Registrar a regra é um{" "}
          <Term id="pre-registro">pré-registro</Term> e soma no <Term id="n-tentativas">N</Term>. A taxa de gol nos 15
          minutos seguintes aparece conforme os jogos acompanhados acumulam.
        </p>
      </Section>
      <Section title="Confira o que você leu">
        <QuizBlock
          questions={LIVE_QUIZ}
          answers={answers}
          onAnswer={(id, i) => setAnswers((p) => ({ ...p, [id]: i }))}
        />
      </Section>
    </div>
  );
}

export const STEP_CONTENT: Record<number, React.ComponentType<StepProps>> = {
  1: ConceptsStep,
  2: WhyMostLoseStep,
  3: LawStep,
  4: KellyStep,
  5: DataSourcesStep,
  6: ClaudeStep,
  7: BacktestStep,
  8: PaperBetStep,
  9: LiveStep,
};

export const LOCKED_SUMMARY: Record<number, string> = {};
