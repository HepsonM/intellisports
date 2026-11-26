"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { api } from "@/lib/api";
import { NAV_GROUPS, type NavItem, isActive } from "@/lib/nav";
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
}: {
  item: NavItem;
  collapsed?: boolean;
  liveCount?: number;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const active = isActive(pathname, item.href);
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

/** Todas as telas, em grupos (barra lateral e painel "Mais" do celular). */
export function NavGroups({
  collapsed = false,
  onNavigate,
  skip = [],
}: {
  collapsed?: boolean;
  onNavigate?: () => void;
  skip?: string[];
}) {
  const liveCount = useLiveCount();
  return (
    <div className="flex flex-col gap-4">
      {NAV_GROUPS.map((group) => {
        const items = group.items.filter((i) => !skip.includes(i.href));
        if (!items.length) return null;
        return (
          <div key={group.title} className="flex flex-col gap-0.5">
            {!collapsed && (
              <p className="text-muted-foreground px-2.5 pb-1 text-[11px] font-semibold tracking-wide uppercase">
                {group.title}
              </p>
            )}
            {items.map((item) => (
              <NavLink
                key={item.href}
                item={item}
                collapsed={collapsed}
                liveCount={liveCount}
                onNavigate={onNavigate}
              />
            ))}
          </div>
        );
      })}
    </div>
  );
}
