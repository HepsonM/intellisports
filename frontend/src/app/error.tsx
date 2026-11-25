"use client";

import { Button } from "@/components/ui/button";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
      <h1 className="font-heading text-2xl font-semibold">Algo deu errado nesta tela</h1>
      <p className="text-muted-foreground">Tente carregar de novo.</p>
      <Button className="h-11 px-5" onClick={reset}>
        Tentar de novo
      </Button>
    </main>
  );
}
