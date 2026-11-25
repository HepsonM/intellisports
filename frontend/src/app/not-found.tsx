import Link from "next/link";

export default function NotFound() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
      <h1 className="font-heading text-2xl font-semibold">Página não encontrada</h1>
      <Link href="/" className="text-primary underline">
        Voltar ao painel
      </Link>
    </main>
  );
}
