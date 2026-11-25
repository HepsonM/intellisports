import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { GLOSSARY } from "@/lib/glossary";

export default function LearningPage() {
  const sorted = [...GLOSSARY].sort((a, b) => a.term.localeCompare(b.term, "pt-BR"));
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-heading text-2xl font-semibold">Aprendizado</h1>
        <p className="text-muted-foreground">
          O glossário dos conceitos usados no sistema. As explicações do Agente Professor chegam na Fase 6.
        </p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Glossário</CardTitle>
          <CardDescription>
            {sorted.length} termos. Os termos sublinhados no painel trazem você até aqui.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-8 gap-y-4 md:grid-cols-2">
            {sorted.map((entry) => (
              <div key={entry.id} id={entry.id} className="target:bg-accent-soft scroll-mt-24 rounded-lg p-2">
                <dt className="font-semibold">{entry.term}</dt>
                <dd className="text-muted-foreground">{entry.definition}</dd>
              </div>
            ))}
          </dl>
        </CardContent>
      </Card>
    </div>
  );
}
