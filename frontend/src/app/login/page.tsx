"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { ErrorState, LoadingState } from "@/components/states";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/stores";

const loginSchema = z.object({
  email: z.email("Digite um e-mail válido."),
  password: z.string().min(1, "Digite a senha."),
  totp_code: z
    .string()
    .regex(/^\d{6}$/, "O código tem 6 dígitos.")
    .optional(),
  confirm: z.string().optional(),
  adult_confirmed: z.boolean().optional(),
});

const setupSchema = loginSchema
  .extend({
    password: z.string().min(12, "Use ao menos 12 caracteres.").max(128),
    confirm: z.string(),
    adult_confirmed: z.literal(true, "O IntelliSports.AI é só para maiores de 18 anos."),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "As senhas não conferem." });

type FormValues = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const router = useRouter();
  const status = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => api<{ needs_setup: boolean }>("/api/auth/status"),
  });
  const setup = status.data?.needs_setup ?? false;
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const form = useForm<FormValues>({
    resolver: zodResolver(setup ? (setupSchema as unknown as typeof loginSchema) : loginSchema),
    defaultValues: { email: "", password: "", confirm: "", totp_code: undefined, adult_confirmed: false },
  });
  const { errors, isSubmitting } = form.formState;

  async function onSubmit(values: FormValues) {
    setError(null);
    try {
      const path = setup ? "/api/auth/register" : "/api/auth/login";
      const body = setup
        ? { email: values.email, password: values.password, adult_confirmed: values.adult_confirmed }
        : { email: values.email, password: values.password, totp_code: values.totp_code || null };
      const { access_token } = await api<{ access_token: string }>(path, { method: "POST", body });
      useAuth.getState().setAccessToken(access_token);
      router.replace(setup ? "/onboarding" : "/");
    } catch (e) {
      if (e instanceof ApiError && e.code === "totp_required") {
        setNeedsCode(true);
        return;
      }
      setError(e instanceof Error ? e.message : "Não foi possível entrar.");
    }
  }

  return (
    <main className="flex flex-1 items-center justify-center p-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <p className="font-heading text-2xl font-semibold">
            Intelli<span className="text-primary">Sports</span>
            <span className="text-muted-foreground">.AI</span>
          </p>
          <CardTitle>{setup ? "Criar a conta de acesso" : "Entrar"}</CardTitle>
          <CardDescription>
            {setup
              ? "Primeiro acesso: esta será a única conta. Depois disso o cadastro fica fechado."
              : "Laboratório de modelos para o mercado de futebol, somente com banca fictícia."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {status.isPending && <LoadingState />}
          {status.isError && <ErrorState message={status.error.message} onRetry={() => status.refetch()} />}
          {status.isSuccess && (
            <form onSubmit={form.handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="email">E-mail</Label>
                <Input id="email" type="email" autoComplete="email" className="h-11" {...form.register("email")} />
                {errors.email && <p className="text-down text-sm">{errors.email.message}</p>}
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="password">Senha</Label>
                <Input
                  id="password"
                  type="password"
                  autoComplete={setup ? "new-password" : "current-password"}
                  className="h-11"
                  {...form.register("password")}
                />
                {errors.password && <p className="text-down text-sm">{errors.password.message}</p>}
              </div>
              {setup && (
                <>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor="confirm">Repita a senha</Label>
                    <Input
                      id="confirm"
                      type="password"
                      autoComplete="new-password"
                      className="h-11"
                      {...form.register("confirm")}
                    />
                    {errors.confirm && <p className="text-down text-sm">{errors.confirm.message}</p>}
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <label className="flex min-h-11 items-start gap-3 text-sm">
                      <input type="checkbox" className="mt-1 size-4" {...form.register("adult_confirmed")} />
                      <span>
                        Declaro que tenho <strong>18 anos ou mais</strong> e que entendo que este sistema usa somente
                        banca fictícia, para estudo.
                      </span>
                    </label>
                    {errors.adult_confirmed && <p className="text-down text-sm">{errors.adult_confirmed.message}</p>}
                  </div>
                </>
              )}
              {needsCode && (
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="totp">Código do aplicativo autenticador</Label>
                  <Input
                    id="totp"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    className="h-11"
                    autoFocus
                    {...form.register("totp_code")}
                  />
                  {errors.totp_code && <p className="text-down text-sm">{errors.totp_code.message}</p>}
                </div>
              )}
              {error && (
                <Alert variant="destructive">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <Button type="submit" disabled={isSubmitting} className="h-11 text-base font-semibold">
                {isSubmitting ? "Aguarde..." : setup ? "Criar conta" : "Entrar"}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </main>
  );
}
