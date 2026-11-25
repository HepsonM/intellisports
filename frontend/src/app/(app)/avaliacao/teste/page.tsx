import { Suspense } from "react";

import { TrialDetailView } from "@/components/evaluation/trial-detail";
import { LoadingState } from "@/components/states";

// Rota estática com o id na query (?id=...): uma rota dinâmica obrigaria o menu (que lê o caminho da URL) a
// renderizar só no navegador, o que o build do Next.js 16 recusa. O id é lido no cliente, dentro do Suspense.
export default function TrialPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <TrialDetailView />
    </Suspense>
  );
}
