import { redirect } from "next/navigation";

/** Tela antiga: a lista de diferenças saiu (30/11/2026); vai para Jogos da semana. */
export default function Page() {
  redirect("/mercados");
}
