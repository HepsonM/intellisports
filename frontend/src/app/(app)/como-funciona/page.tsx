"use client";

import { ArrowRight, Compass } from "lucide-react";
import Link from "next/link";

import { Callout } from "@/components/patterns/callout";
import { PageHeader } from "@/components/patterns/page-header";
import { Term } from "@/components/term";
import { FAMILIES, KINDS } from "@/lib/games";
import { NAV_GROUPS } from "@/lib/nav";

const FLOW = [
  { title: "Jogo", text: "Uma partida, antes, durante ou depois.", href: "/" },
  { title: "Mercado", text: "O que se pode prever: resultado, gols, escanteios, cartões, chutes.", href: "/mercados" },
  {
    title: "Modelo estima",
    text: "A conta que dá a chance de cada lado de cada linha.",
    href: "/mercados?aba=projecoes",
  },
  { title: "Compara com a casa", text: "A chance do modelo contra a da casa sem a margem.", href: "/mercados" },
  { title: "Entrada no papel", text: "A decisão registrada, com odd, motivo e momento.", href: "/entradas" },
  {
    title: "Resultado",
    text: "Ganhou, perdeu, devolvida; e o CLV contra o fechamento.",
    href: "/entradas?aba=encerradas",
  },
  { title: "Prova", text: "Muitas entradas, critério registrado antes: aprova ou reprova.", href: "/estudos" },
];

const GROUP_ABOUT: Record<string, string> = {
  Hoje: "O que está acontecendo agora: jogos do dia e o ao vivo.",
  "Minhas entradas": "Tudo o que foi registrado no papel e a banca fictícia.",
  Mercados: "A opinião dos modelos sobre os próximos jogos. Opinião, não prova.",
  Provas: "A evidência acumulada: estudos, ranking, diário, testes no histórico.",
  Futebol: "Consulta: competições, clubes, jogadores e notícias.",
  Aprender: "Para quem está começando: passos, glossário e jogo responsável.",
  Sistema: "Dados coletados, conexões, notificações e segurança.",
};

export default function HowItWorksPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        icon={Compass}
        title="Como funciona"
        summary="O mapa do sistema: o caminho de um jogo até a prova, e onde fica cada coisa."
        about={
          <>
            Uma página para quem chega agora. Cada bloco tem links para a tela onde aquilo mora. Os termos sublinhados
            abrem a explicação do glossário.
          </>
        }
      />
      <Callout tone="honest" title="Em uma frase">
        O sistema estuda apostas de futebol com dinheiro fictício: os modelos estimam chances, comparam com a casa sem a{" "}
        <Term id="margem">margem</Term>, registram entradas no papel e só chamam de vantagem o que passa num teste
        registrado antes. Até hoje, a maior parte das ideias foi reprovada, e isso é o sistema funcionando.
      </Callout>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">1. O caminho de um jogo até a prova</h2>
        <ol className="grid gap-2 md:grid-cols-4 xl:grid-cols-7">
          {FLOW.map((step, i) => (
            <li key={step.title} className="relative">
              <Link
                href={step.href}
                className="bg-card hover:border-primary/60 flex h-full flex-col gap-1 rounded-xl border p-3"
              >
                <span className="text-primary text-xs font-semibold">{i + 1}</span>
                <span className="text-sm font-semibold">{step.title}</span>
                <span className="text-muted-foreground text-xs">{step.text}</span>
              </Link>
              {i < FLOW.length - 1 && (
                <ArrowRight
                  className="text-muted-foreground absolute top-1/2 -right-2.5 hidden size-4 -translate-y-1/2 xl:block"
                  aria-hidden="true"
                />
              )}
            </li>
          ))}
        </ol>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">2. Os tipos de entrada</h2>
        <p className="text-muted-foreground text-sm">
          Toda entrada tem três informações fixas: o <b>tipo</b> (abaixo), o <b>momento</b> (decidida antes do jogo ou
          ao vivo) e a <b>família</b> do mercado. Todas aparecem juntas em{" "}
          <Link href="/entradas" className="text-primary hover:underline">
            Entradas
          </Link>
          , com filtros.
        </p>
        <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
          {KINDS.map((k) => (
            <Link
              key={k.key}
              href={`/entradas?aba=todas&tipo=${k.key}&periodo=tudo`}
              className="bg-card hover:border-primary/60 flex flex-col gap-1 rounded-xl border p-3"
            >
              <span className="text-sm font-semibold">{k.label}</span>
              <span className="text-muted-foreground text-xs">{k.about}</span>
            </Link>
          ))}
        </div>
        <p className="text-muted-foreground text-xs">
          Só a aposta no papel e o palpite mexem na banca fictícia. Estudo, diário e múltipla são entradas de teste, de
          1 unidade.
        </p>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">3. As famílias de mercado</h2>
        <div className="flex flex-wrap gap-2">
          {FAMILIES.map((f) => (
            <Link
              key={f.key}
              href={`/entradas?aba=todas&familia=${f.key}&periodo=7d`}
              className="hover:bg-muted rounded-full border px-3 py-1.5 text-sm"
            >
              {f.label}
            </Link>
          ))}
        </div>
        <p className="text-muted-foreground text-xs">
          Os mesmos nomes, na mesma ordem, em todas as telas. Gols e resultado foram reprovados no teste histórico; a
          chance real está em escanteios e cartões, que não têm odds antigas e só os estudos em andamento vão responder.
        </p>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">4. Quando a banca começa</h2>
        <p className="text-sm">
          Entradas de teste → o estudo chega à quantidade combinada → é aprovado ou reprovado pelo critério registrado
          antes → só o aprovado gera sinais → o sinal vira aposta no papel, sob o Agente de Risco. Hoje nenhum estudo
          foi aprovado, então a banca está parada de propósito.{" "}
          <Link href="/estudos" className="text-primary hover:underline">
            Ver o caminho até a banca ›
          </Link>
        </p>
        <p className="text-muted-foreground text-xs">
          Enquanto isso, o{" "}
          <Link href="/ranking" className="text-primary hover:underline">
            Ranking das estratégias
          </Link>{" "}
          mostra cada estratégia com a sua banca fictícia: liderar o ranking não é prova, e a margem de erro aparece ao
          lado. Na{" "}
          <Link href="/maquina-do-tempo" className="text-primary hover:underline">
            Máquina do tempo
          </Link>{" "}
          você monta uma estratégia pré-jogo por condições, vê como teria ido nas temporadas passadas e valida uma vez
          em temporadas reservadas.
        </p>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">5. Onde fica cada coisa</h2>
        <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
          {NAV_GROUPS.map((g) => (
            <div key={g.title} className="bg-card flex flex-col gap-2 rounded-xl border p-3">
              <span className="text-sm font-semibold">{g.title}</span>
              <span className="text-muted-foreground text-xs">{GROUP_ABOUT[g.title] ?? ""}</span>
              <span className="flex flex-wrap gap-1.5">
                {g.items.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    className="hover:bg-muted rounded-full border px-2 py-0.5 text-xs"
                  >
                    {item.label}
                  </Link>
                ))}
              </span>
            </div>
          ))}
        </div>
        <p className="text-muted-foreground text-xs">
          Atalho: Ctrl+K abre a busca de telas, jogos, times, estudos, mercados e termos do glossário.
        </p>
      </section>

      <section className="flex flex-col gap-2">
        <h2 className="font-semibold">6. As regras que não mudam</h2>
        <ul className="text-muted-foreground list-disc space-y-1 pl-5 text-sm">
          <li>Só banca fictícia. Nada de dinheiro real nem envio de apostas.</li>
          <li>
            Toda ideia testada é registrada antes e soma no <Term id="n-tentativas">N de tentativas</Term>: quanto mais
            ideias, mais exigente a prova.
          </li>
          <li>
            O que conta é vencer a casa depois da margem, de preferência com <Term id="clv">CLV</Term> positivo, em
            jogos que o modelo não viu. &quot;Acerta muito&quot; não é &quot;dá lucro&quot;.
          </li>
          <li>
            O &quot;Parar tudo&quot; fica sempre no topo. A maioria dos apostadores perde dinheiro por causa da margem.
          </li>
        </ul>
      </section>
    </div>
  );
}
