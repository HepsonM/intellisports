import { redirect } from "next/navigation";

/** Tela antiga: o ranking virou Resultados › Resumo (sem posição nem ordem por saldo; estudos só em Estudos). */
export default function Page() {
  redirect("/resultados");
}
