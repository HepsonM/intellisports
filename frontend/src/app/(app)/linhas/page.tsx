import { redirect } from "next/navigation";

/** Tela antiga: o detalhe de um jogo é o Pré-jogo da página dele; a lista virou Jogos da semana (02/12/2026). */
export default async function Page({ searchParams }: { searchParams: Promise<Record<string, string | string[]>> }) {
  const params = await searchParams;
  const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);
  const id = one(params.id);
  const market = one(params.m);
  redirect(id ? `/jogo?id=${id}&aba=pre${market ? `&m=${market}` : ""}` : "/mercados");
}
