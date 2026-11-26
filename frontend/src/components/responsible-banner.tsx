import { ShieldAlert } from "lucide-react";
import Link from "next/link";

/** Aviso fixo de jogo responsável: aparece em todas as telas, no topo fixo, e não pode ser fechado. */
export function ResponsibleBanner() {
  return (
    <div
      role="note"
      className="bg-accent-soft text-foreground flex items-center gap-2 border-t px-3 py-1.5 text-xs sm:px-5 sm:text-sm"
    >
      <ShieldAlert className="text-primary size-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0">
        <strong>Somente banca fictícia.</strong>{" "}
        <span>A maioria dos apostadores perde dinheiro por causa da margem das casas.</span>
      </span>
      <Link href="/jogo-responsavel" className="text-primary ml-auto shrink-0 font-medium underline underline-offset-4">
        <span className="sm:hidden">Ajuda</span>
        <span className="hidden sm:inline">Jogo responsável e onde pedir ajuda</span>
      </Link>
    </div>
  );
}
