"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";

import { PageHeader } from "@/components/patterns/page-header";
import { ErrorState, LoadingState } from "@/components/states";
import { Term } from "@/components/term";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import type { Me } from "@/lib/types";

const CODE = /^\d{6}$/;

export default function SecurityPage() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/api/auth/me") });
  const [setup, setSetup] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["me"] });
  const start = useMutation({
    mutationFn: () => api<{ secret: string; uri: string }>("/api/auth/2fa/setup", { method: "POST" }),
    onSuccess: setSetup,
  });
  const enable = useMutation({
    mutationFn: () => api<void>("/api/auth/2fa/enable", { method: "POST", body: { code } }),
    onSuccess: () => {
      setSetup(null);
      setCode("");
      return refresh();
    },
  });
  const disable = useMutation({
    mutationFn: () => api<void>("/api/auth/2fa/disable", { method: "POST", body: { code, password } }),
    onSuccess: () => {
      setCode("");
      setPassword("");
      return refresh();
    },
  });

  return (
    <div className="flex flex-col gap-4">
      <PageHeader icon={ShieldCheck} title="Segurança" summary="Autenticação em dois fatores para entrar no painel." />
      <Card className="max-w-2xl">
        <CardHeader>
          <CardTitle>Autenticação em dois fatores</CardTitle>
          <CardDescription>
            Com o <Term id="2fa">2FA</Term> ativo, o login pede também um código de 6 dígitos do aplicativo autenticador
            (Google Authenticator, Microsoft Authenticator, Authy e outros).
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {me.isPending && <LoadingState />}
          {me.isError && <ErrorState message={me.error.message} onRetry={() => me.refetch()} />}

          {me.data && !me.data.totp_enabled && !setup && (
            <div className="flex flex-col gap-3">
              <p>
                Status: <strong>desativado</strong>
              </p>
              <div>
                <Button className="h-11 px-5" onClick={() => start.mutate()} disabled={start.isPending}>
                  Ativar 2FA
                </Button>
              </div>
              {start.isError && <ErrorState message={start.error.message} />}
            </div>
          )}

          {setup && (
            <form
              className="flex flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                enable.mutate();
              }}
            >
              <p>1. Escaneie o QR code com o aplicativo autenticador.</p>
              <div className="w-fit rounded-xl bg-white p-3">
                <QRCodeSVG value={setup.uri} size={176} title="QR code para o aplicativo autenticador" />
              </div>
              <p className="text-muted-foreground text-sm">
                Sem câmera? Digite esta chave no aplicativo:{" "}
                <code className="text-foreground font-mono">{setup.secret}</code>
              </p>
              <Label htmlFor="enable-code">2. Digite o código de 6 dígitos que aparece no aplicativo</Label>
              <Input
                id="enable-code"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.trim())}
                className="h-11 max-w-40 font-mono"
              />
              {enable.isError && <ErrorState message={enable.error.message} />}
              <div className="flex gap-2">
                <Button type="submit" className="h-11 px-5" disabled={!CODE.test(code) || enable.isPending}>
                  Confirmar e ativar
                </Button>
                <Button type="button" variant="outline" className="h-11" onClick={() => setSetup(null)}>
                  Cancelar
                </Button>
              </div>
            </form>
          )}

          {me.data?.totp_enabled && (
            <form
              className="flex flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                disable.mutate();
              }}
            >
              <p>
                Status: <strong className="text-up">ativado</strong>
              </p>
              <p className="text-muted-foreground text-sm">Para desativar, confirme a senha e um código atual.</p>
              <Label htmlFor="disable-password">Senha</Label>
              <Input
                id="disable-password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="h-11 max-w-sm"
              />
              <Label htmlFor="disable-code">Código do aplicativo</Label>
              <Input
                id="disable-code"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.trim())}
                className="h-11 max-w-40 font-mono"
              />
              {disable.isError && <ErrorState message={disable.error.message} />}
              <div>
                <Button
                  type="submit"
                  variant="outline"
                  className="h-11"
                  disabled={!CODE.test(code) || !password || disable.isPending}
                >
                  Desativar 2FA
                </Button>
              </div>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
