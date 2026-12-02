import { redirect } from "next/navigation";

/** Tela antiga: o Comparar virou a aba Explorar de Jogadores (todas as competições, filtros e acerto da linha). */
export default function Page() {
  redirect("/jogadores?aba=explorar");
}
