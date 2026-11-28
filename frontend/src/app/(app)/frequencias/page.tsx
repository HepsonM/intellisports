import { redirect } from "next/navigation";

/** Tela antiga: agora é a aba "frequencias" de Mercados (os parâmetros vão junto). */
export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string | string[]>> }) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(await searchParams)) {
    for (const v of Array.isArray(value) ? value : [value]) params.append(key, v);
  }
  params.set("aba", "frequencias");
  redirect(`/mercados?${params.toString()}`);
}
