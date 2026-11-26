import { cn } from "@/lib/utils";

/** Bloco de espera com o tamanho do conteúdo final: a página não "pula" quando os dados chegam. */
export function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div aria-hidden="true" className={cn("bg-muted rounded-md motion-safe:animate-pulse", className)} {...props} />
  );
}
