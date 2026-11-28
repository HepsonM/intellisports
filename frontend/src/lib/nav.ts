import {
  BadgePercent,
  BarChart3,
  BookOpen,
  ChartColumnBig,
  ClipboardCheck,
  ClipboardList,
  Database,
  FlaskConical,
  GraduationCap,
  KeyRound,
  Layers,
  Medal,
  LayoutDashboard,
  ListChecks,
  Bell,
  Newspaper,
  NotebookPen,
  Radio,
  Shield,
  ShieldCheck,
  ShieldHalf,
  Signal,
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

export type NavGroup = { title: string; items: NavItem[] };

/** Telas agrupadas: a barra lateral mostra os grupos; a barra inferior do celular, as principais. */
export const NAV_GROUPS: NavGroup[] = [
  {
    title: "Principal",
    items: [
      { href: "/", label: "Painel", icon: LayoutDashboard },
      { href: "/ao-vivo", label: "Ao vivo", icon: Radio, badge: "live" },
      { href: "/entradas", label: "Entradas", icon: ListChecks },
      { href: "/banca", label: "Banca", icon: Wallet },
    ],
  },
  {
    title: "Estudo",
    items: [
      { href: "/estudos", label: "Estudos", icon: FlaskConical },
      { href: "/linhas", label: "Linhas", icon: ChartColumnBig },
      { href: "/odds-de-valor", label: "Odds de valor", icon: BadgePercent },
      { href: "/diario-pre", label: "Diário pré-live", short: "Diário", icon: ClipboardList },
      { href: "/multiplas", label: "Múltiplas", icon: Layers },
      { href: "/ranking", label: "Ranking das estratégias", short: "Ranking", icon: Medal },
      { href: "/avaliacao", label: "Avaliação dos modelos", short: "Avaliação", icon: ClipboardCheck },
    ],
  },
  {
    title: "Futebol",
    items: [
      { href: "/competicoes", label: "Competições", icon: Trophy },
      { href: "/clubes", label: "Clubes", icon: Shield },
      { href: "/jogadores", label: "Jogadores", icon: Users },
    ],
  },
  {
    title: "Ferramentas",
    items: [
      { href: "/apostas", label: "Sinais e palpites", short: "Sinais", icon: Signal },
      { href: "/diario", label: "Regras e laboratório", short: "Regras", icon: NotebookPen },
      { href: "/frequencias", label: "Frequências", icon: BarChart3 },
      { href: "/noticias", label: "Notícias", icon: Newspaper },
      { href: "/dados", label: "Dados", icon: Database },
    ],
  },
  {
    title: "Aprender",
    items: [
      { href: "/onboarding", label: "Começando do zero", icon: GraduationCap },
      { href: "/aprendizado", label: "Aprendizado", icon: BookOpen },
      { href: "/jogo-responsavel", label: "Jogo responsável", icon: ShieldHalf },
    ],
  },
  {
    title: "Configurações",
    items: [
      { href: "/configuracoes/conexoes", label: "Conexões", icon: KeyRound },
      { href: "/configuracoes/notificacoes", label: "Notificações", icon: Bell },
      { href: "/configuracoes/seguranca", label: "Segurança", icon: ShieldCheck },
    ],
  },
];

/** As quatro da barra inferior do celular (a quinta é "Mais"). */
export const MOBILE_PRIMARY = ["/", "/ao-vivo", "/diario", "/banca"];

export const ALL_NAV: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

export function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

// Telas fora do menu (abertas por links), só para o título no topo.
const HIDDEN: NavItem[] = [
  { href: "/jogo", label: "Jogo", icon: Radio },
  { href: "/observacao", label: "Estudos · regra e registro", icon: FlaskConical },
];

export function currentItem(pathname: string): NavItem | undefined {
  return [...ALL_NAV, ...HIDDEN].sort((a, b) => b.href.length - a.href.length).find((i) => isActive(pathname, i.href));
}

// Ícone do Avaliador de testes, reaproveitado na busca (etapa 9).
export const EVALUATION_ICON = ClipboardCheck;
