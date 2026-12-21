import {
  BadgePercent,
  Bell,
  BookOpen,
  CircleHelp,
  ClipboardCheck,
  ClipboardList,
  Compass,
  Database,
  FlaskConical,
  GraduationCap,
  History,
  House,
  KeyRound,
  Layers,
  ListChecks,
  Newspaper,
  NotebookPen,
  Radio,
  ScanSearch,
  Settings,
  Shield,
  ShieldCheck,
  ShieldHalf,
  Sparkles,
  Timer,
  Trophy,
  Users,
  Wallet,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  short?: string; // rótulo curto da barra inferior do celular
  icon: React.ComponentType<{ className?: string }>;
  badge?: "live";
};

/** Uma seção do menu: um item na barra lateral e, dentro dela, as telas em abas no topo. */
export type Section = NavItem & {
  key: string;
  about: string;
  pages: NavItem[];
  hidden?: string[]; // telas da seção abertas só por links (sem aba), para a seção ficar marcada
};

export type NavGroup = { title: string; items: NavItem[] };

/** Os 5 itens do menu (decisão do usuário em 30/11/2026: antes eram 22 telas em 7 grupos). */
export const SECTIONS: Section[] = [
  {
    key: "hoje",
    href: "/",
    label: "Hoje",
    icon: House,
    about: "Os jogos de hoje, o que o sistema anotou em cada um e se a coleta está bem.",
    pages: [{ href: "/", label: "Hoje", icon: House }],
    hidden: ["/jogo"],
  },
  {
    key: "aovivo",
    href: "/ao-vivo",
    label: "Ao vivo",
    icon: Radio,
    badge: "live",
    about: "Os jogos rolando, os alertas das regras (com o resultado de cada um) e as regras ligadas.",
    // Alertas e regras viraram abas daqui (pedido do usuário, 19/12/2026): antes só abriam por link, dentro de Estudos.
    pages: [
      { href: "/ao-vivo", label: "Jogos ao vivo", icon: Radio },
      { href: "/diario", label: "Alertas das regras", short: "Alertas", icon: NotebookPen },
      { href: "/ao-vivo/regras", label: "Regras", icon: Bell },
    ],
  },
  {
    key: "resultados",
    href: "/resultados",
    label: "Resultados",
    icon: ListChecks,
    about: "Como as anotações do sistema estão indo, cada anotação, a banca fictícia e os seus palpites.",
    pages: [
      { href: "/resultados", label: "Resumo", icon: ListChecks },
      { href: "/entradas", label: "Anotações", icon: ClipboardList },
      { href: "/banca", label: "Banca e palpites", short: "Banca", icon: Wallet },
      { href: "/resultados/revisao", label: "Revisão", icon: ScanSearch },
    ],
    hidden: ["/apostas", "/ranking", "/multiplas"],
  },
  {
    key: "estudos",
    href: "/estudos",
    label: "Estudos",
    icon: FlaskConical,
    about: "O que está sendo testado e quando sai cada resposta, o que já foi testado e a máquina do tempo.",
    pages: [
      { href: "/estudos", label: "Em teste", icon: FlaskConical },
      { href: "/estudos/historico", label: "Já testados", icon: ClipboardCheck },
      { href: "/maquina-do-tempo", label: "Explorar o passado", short: "Explorar", icon: History },
    ],
    hidden: ["/observacao", "/avaliacao", "/diario-pre"],
  },
  {
    key: "futebol",
    href: "/competicoes",
    label: "Futebol",
    icon: Trophy,
    about: "Consulta: competições, clubes, jogadores, jogos da semana, casa lenta e notícias.",
    pages: [
      { href: "/competicoes", label: "Competições", icon: Trophy },
      { href: "/clubes", label: "Clubes", icon: Shield },
      { href: "/jogadores", label: "Jogadores", icon: Users },
      { href: "/mercados", label: "Jogos da semana", short: "Jogos", icon: BadgePercent },
      { href: "/casa-lenta", label: "Casa lenta", icon: Timer },
      { href: "/noticias", label: "Notícias", icon: Newspaper },
    ],
    hidden: ["/linhas", "/odds-de-valor", "/frequencias"],
  },
];

/** Fora do menu principal: ícones de ajuda e de sistema no topo. */
export const UTILITY: Section[] = [
  {
    key: "ajuda",
    href: "/como-funciona",
    label: "Ajuda",
    icon: CircleHelp,
    about: "Como o sistema funciona, o curso do zero, o glossário e o jogo responsável.",
    pages: [
      { href: "/como-funciona", label: "Como funciona", icon: Compass },
      { href: "/onboarding", label: "Começando do zero", icon: GraduationCap },
      { href: "/aprendizado", label: "Glossário", icon: BookOpen },
      { href: "/jogo-responsavel", label: "Jogo responsável", icon: ShieldHalf },
    ],
  },
  {
    key: "sistema",
    href: "/dados",
    label: "Sistema",
    icon: Settings,
    about: "Dados e coleta, conexões com as fontes, notificações e segurança.",
    pages: [
      { href: "/dados", label: "Dados e coleta", short: "Dados", icon: Database },
      { href: "/configuracoes/conexoes", label: "Conexões", icon: KeyRound },
      { href: "/configuracoes/notificacoes", label: "Notificações", icon: Bell },
      { href: "/configuracoes/claude", label: "Claude", icon: Sparkles },
      { href: "/configuracoes/seguranca", label: "Segurança", icon: ShieldCheck },
    ],
  },
];

/** Todas as telas em grupos (busca Ctrl+K e "Como funciona"). */
export const NAV_GROUPS: NavGroup[] = [...SECTIONS, ...UTILITY].map((s) => ({ title: s.label, items: s.pages }));

/** As quatro seções da barra inferior do celular (a quinta é "Mais": Futebol, Ajuda, Sistema e aparência). */
export const MOBILE_PRIMARY = ["hoje", "aovivo", "resultados", "estudos"];

export const ALL_NAV: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

export function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

/** A seção da tela aberta (pelas abas e pelas telas só de link). */
export function currentSection(pathname: string): Section | undefined {
  const all = [...SECTIONS, ...UTILITY];
  let best: { section: Section; length: number } | undefined;
  for (const section of all) {
    for (const href of [...section.pages.map((p) => p.href), ...(section.hidden ?? [])]) {
      if (isActive(pathname, href) && (!best || href.length > best.length)) best = { section, length: href.length };
    }
  }
  return best?.section;
}

// Telas fora das abas (abertas por links), só para o título no topo.
const HIDDEN: NavItem[] = [
  { href: "/jogo", label: "Jogo", icon: Radio },
  { href: "/apostas", label: "Sinais e palpites", icon: Wallet },
  { href: "/resultados/estrategia", label: "Estratégia", icon: ListChecks },
  { href: "/observacao", label: "Regra e registro do estudo", icon: FlaskConical },
  { href: "/avaliacao", label: "Testes com todos os números", icon: ClipboardCheck },
  { href: "/diario-pre", label: "Calibração do modelo", icon: Layers },
  { href: "/linhas", label: "Linhas", icon: BadgePercent },
  { href: "/odds-de-valor", label: "Odds de valor", icon: BadgePercent },
  { href: "/frequencias", label: "Frequências", icon: BadgePercent },
];

export function currentItem(pathname: string): NavItem | undefined {
  return [...ALL_NAV, ...HIDDEN].sort((a, b) => b.href.length - a.href.length).find((i) => isActive(pathname, i.href));
}

// Ícone do Avaliador de testes, reaproveitado na busca (etapa 9).
export const EVALUATION_ICON = ClipboardCheck;
