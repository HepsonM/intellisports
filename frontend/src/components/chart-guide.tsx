import { HelpCircle } from "lucide-react";

/**
 * "Como ler este gráfico": todo gráfico do sistema vem acompanhado deste bloco recolhível.
 * Os textos de cada tipo de gráfico (pressão, probabilidades, banca, calibração) entram nas fases que os criam.
 */
export function ChartGuide({
  children,
  title = "Como ler este gráfico",
}: {
  children: React.ReactNode;
  title?: string;
}) {
  return (
    <details className="group rounded-xl border p-3 text-sm">
      <summary className="text-muted-foreground hover:text-foreground flex min-h-11 cursor-pointer list-none items-center gap-2 font-medium">
        <HelpCircle className="size-4" aria-hidden="true" />
        {title}
      </summary>
      <div className="text-muted-foreground mt-2 flex flex-col gap-2 leading-relaxed">{children}</div>
    </details>
  );
}
