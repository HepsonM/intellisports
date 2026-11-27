import {
  BadgePercent,
  BarChart3,
  BookOpen,
  ChartColumnBig,
  ClipboardCheck,
  Database,
  Eye,
  FlaskConical,
  GraduationCap,
  KeyRound,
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
      { href: "/diario", label: "Diário de entradas", short: "Diário", icon: NotebookPen },
      { href: "/banca", label: "Banca", icon: Wallet },
      { href: "/apostas", label: "Sinais e apostas", short: "Sinais", icon: Signal },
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
    title: "Análise",
    items: [
      { href: "/linhas", label: "Linhas", icon: ChartColumnBig },
      { href: "/odds-de-valor", label: "Odds de valor", icon: BadgePercent },
      { href: "/frequencias", label: "Frequências", icon: BarChart3 },
      { href: "/observacao", label: "Observação", icon: Eye },
      { href: "/avaliacao", label: "Avaliação", icon: FlaskConical },
      { href: "/dados", label: "Dados", icon: Database },
      { href: "/noticias", label: "Notícias", icon: Newspaper },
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

export function currentItem(pathname: string): NavItem | undefined {
  return [...ALL_NAV].sort((a, b) => b.href.length - a.href.length).find((i) => isActive(pathname, i.href));
}

// Ícone do Avaliador de testes, reaproveitado na busca (etapa 9).
export const EVALUATION_ICON = ClipboardCheck;
