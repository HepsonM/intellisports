"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { api } from "@/lib/api";
import { type NavItem, SECTIONS, type Section, currentSection, isActive } from "@/lib/nav";
import type { LiveBoard } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Quantos jogos estão rolando agora (mesma consulta do quadro ao vivo: o cache é compartilhado). */
export function useLiveCount() {
  const query = useQuery({
    queryKey: ["live-board"],
    queryFn: () => api<LiveBoard>("/api/live/board"),
    refetchInterval: 60_000,
  });
  return query.data?.rows.filter((r) => r.status === "live").length ?? 0;
}

export function NavLink({
  item,
  collapsed = false,
  liveCount = 0,
  onNavigate,
  active: forced,
}: {
  item: NavItem;
  collapsed?: boolean;
  liveCount?: number;
  onNavigate?: () => void;
  active?: boolean;
}) {
  const pathname = usePathname();
  const active = forced ?? isActive(pathname, item.href);
  const Icon = item.icon;
  const badge = item.badge === "live" && liveCount > 0 ? liveCount : null;
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      title={collapsed ? item.label : undefined}
      className={cn(
        "group relative flex min-h-10 items-center gap-3 rounded-lg px-2.5 text-sm font-medium transition-colors",
        active ? "bg-card text-foreground" : "text-muted-foreground hover:bg-card/60 hover:text-foreground",
        collapsed && "justify-center px-0",
      )}
    >
      {active && <span className="bg-primary absolute inset-y-2 left-0 w-0.5 rounded-full" aria-hidden="true" />}
      <Icon className={cn("size-[18px] shrink-0", active && "text-primary")} />
      {!collapsed && <span className="truncate">{item.label}</span>}
      {badge !== null && (
        <span
          className={cn(
            "bg-primary text-primary-foreground rounded-full px-1.5 text-[10px] leading-4 font-semibold tabular-nums",
            collapsed ? "absolute top-1 right-1" : "ml-auto",
          )}
          aria-label={`${badge} jogos ao vivo`}
        >
          {badge}
        </span>
      )}
    </Link>
  );
}

/** As seções do menu (barra lateral e painel "Mais" do celular): uma linha por seção. */
export function NavGroups({
  collapsed = false,
  onNavigate,
  skip = [],
  sections = SECTIONS,
}: {
  collapsed?: boolean;
  onNavigate?: () => void;
  skip?: string[];
  sections?: Section[];
}) {
  const pathname = usePathname();
  const liveCount = useLiveCount();
  const here = currentSection(pathname);
  return (
    <div className="flex flex-col gap-0.5">
      {sections
        .filter((s) => !skip.includes(s.key))
        .map((s) => (
          <NavLink
            key={s.key}
            item={s}
            collapsed={collapsed}
            liveCount={liveCount}
            onNavigate={onNavigate}
            active={here?.key === s.key}
          />
        ))}
    </div>
  );
}

/** As telas da seção aberta, em abas no topo do conteúdo (só quando a seção tem mais de uma). */
export function SectionTabs() {
  const pathname = usePathname();
  const section = currentSection(pathname);
  if (!section || section.pages.length < 2) return null;
  const active = section.pages
    .filter((p) => isActive(pathname, p.href))
    .sort((a, b) => b.href.length - a.href.length)[0];
  return (
    <nav aria-label={section.label} className="-mx-3 mb-4 overflow-x-auto border-b px-3 sm:-mx-5 sm:px-5">
      <ul className="flex min-w-max gap-1">
        {section.pages.map((p) => {
          const on = active?.href === p.href;
          return (
            <li key={p.href}>
              <Link
                href={p.href}
                aria-current={on ? "page" : undefined}
                className={cn(
                  "-mb-px flex h-10 items-center border-b-2 px-3 text-sm font-medium whitespace-nowrap transition-colors",
                  on
                    ? "border-primary text-foreground"
                    : "text-muted-foreground hover:text-foreground border-transparent",
                )}
              >
                {p.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
