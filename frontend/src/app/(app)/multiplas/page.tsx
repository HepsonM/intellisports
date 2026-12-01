import { redirect } from "next/navigation";

/** Tela antiga: as prévias das múltiplas saíram (30/11/2026); as anotações estão em Resultados. */
export default function Page() {
  redirect("/entradas?aba=todas&tipo=multiple&periodo=tudo");
}
