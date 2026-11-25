"use client";

import Link from "next/link";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { GLOSSARY_BY_ID } from "@/lib/glossary";

/** Termo com explicação ao passar o mouse; o clique leva ao glossário. */
export function Term({ id, children }: { id: string; children?: React.ReactNode }) {
  const entry = GLOSSARY_BY_ID[id];
  if (!entry) return <>{children}</>;
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Link
            href={`/aprendizado#${id}`}
            className="decoration-muted-foreground cursor-help underline decoration-dotted underline-offset-4"
          />
        }
      >
        {children ?? entry.term}
      </TooltipTrigger>
      <TooltipContent className="max-w-72 text-left leading-snug">{entry.definition}</TooltipContent>
    </Tooltip>
  );
}
