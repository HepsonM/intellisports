import { useAuth } from "@/lib/stores";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

type Detail = { code?: string; message?: string } | string | { msg: string }[] | undefined;

function toApiError(status: number, detail: Detail): ApiError {
  if (detail && typeof detail === "object" && !Array.isArray(detail) && detail.message) {
    return new ApiError(status, detail.code ?? "error", detail.message);
  }
  if (status === 422) return new ApiError(status, "invalid_fields", "Confira os campos preenchidos.");
  return new ApiError(status, "error", "Algo deu errado. Tente de novo em instantes.");
}

// Várias chamadas podem expirar ao mesmo tempo: todas esperam a mesma renovação.
// Duas renovações paralelas reapresentariam o mesmo refresh token, o que a API trata como roubo.
let refreshing: Promise<string | null> | null = null;

export function refreshSession(): Promise<string | null> {
  refreshing ??= fetch("/api/auth/refresh", { method: "POST", credentials: "same-origin" })
    .then(async (res) => (res.ok ? ((await res.json()) as { access_token: string }).access_token : null))
    .catch(() => null)
    .then((token) => {
      useAuth.getState().setAccessToken(token);
      return token;
    })
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

type Options = { method?: string; body?: unknown };

export async function api<T>(path: string, { method = "GET", body }: Options = {}, retry = true): Promise<T> {
  const token = useAuth.getState().accessToken;
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline", "Sem conexão com o servidor. Verifique se o sistema está rodando.");
  }

  if (res.status === 401 && retry && path !== "/api/auth/login") {
    if (await refreshSession()) return api<T>(path, { method, body }, false);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => undefined);
  if (!res.ok) throw toApiError(res.status, (data as { detail?: Detail } | undefined)?.detail);
  return data as T;
}

export const formatBrl = (value: number) => value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export const formatPct = (value: number, digits = 1) =>
  value.toLocaleString("pt-BR", { style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits });

export const formatOdd = (value: number) =>
  value.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Horários são gravados em UTC e exibidos no horário de Brasília. */
export const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" });

export const formatUsd = (value: number, digits = 2) =>
  value.toLocaleString("pt-BR", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
