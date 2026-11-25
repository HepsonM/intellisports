import { ShieldAlert } from "lucide-react";
import Link from "next/link";

/** Aviso fixo de jogo responsável: aparece em todas as telas e não pode ser fechado. */
export function ResponsibleBanner() {
  return (
    <div
      role="note"
      className="bg-accent-soft text-foreground flex flex-wrap items-center gap-x-2 gap-y-1 px-4 py-2 text-sm sm:px-5"
    >
      <ShieldAlert className="text-primary size-4 shrink-0" aria-hidden="true" />
      <span>
        <strong>Somente banca fictícia.</strong> A maioria dos apostadores perde dinheiro por causa da margem das casas.
      </span>
      <Link href="/jogo-responsavel" className="text-primary font-medium underline underline-offset-4">
        Jogo responsável e onde pedir ajuda
      </Link>
    </div>
  );
}
