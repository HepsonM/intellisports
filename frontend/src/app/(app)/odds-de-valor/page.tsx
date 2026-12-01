import { redirect } from "next/navigation";

/** Tela antiga: a lista de diferenças saiu (30/11/2026); vai para Jogos da semana. */
export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string | string[]>> }) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(await searchParams)) {
    for (const v of Array.isArray(value) ? value : [value]) params.append(key, v);
  }
  params.set("aba", "projecoes");
  redirect(`/mercados?${params.toString()}`);
}
