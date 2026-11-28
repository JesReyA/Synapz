/**
 * Cliente de Foundathyon Accounts (autenticación). El navegador solo usa la clave publicable (`pk_live_…`).
 * Documentación: https://docs.foundathyon.com/en/accounts
 *
 * Desde el navegador la API directa no permite CORS con `X-API-Key` ni `Authorization`. Se usa el modo
 * "embedded auth" (https://docs.foundathyon.com/en/accounts/embedded): las mismas rutas, pero con las cabeceras
 * `X-Accounts-*`, y el `Origin` de la página debe estar en `allowed_origins` de la app.
 */
import type { Tokens } from "./session.ts";

const BASE_URL = String(import.meta.env.VITE_FOUNDATHYON_AUTH_URL ?? "")
  .trim()
  .replace(/\/+$/, "");
const PUBLISHABLE_KEY = String(import.meta.env.VITE_FOUNDATHYON_PUBLIC_KEY ?? "").trim();
const REDIRECT_URL = String(import.meta.env.VITE_FOUNDATHYON_REDIRECT_URL ?? "").trim();

export const foundathyonConfigured = BASE_URL !== "" && PUBLISHABLE_KEY !== "";

/** Error de Accounts con un mensaje para mostrar al usuario. `scope` es el `error.scope` de la respuesta. */
export class AccountsError extends Error {
  readonly status: number;
  readonly scope: string;
  constructor(status: number, scope: string, message: string) {
    super(message);
    this.status = status;
    this.scope = scope;
  }
}

const MESSAGES: Record<string, string> = {
  "emails.signin.invalid_credentials": "Correo o contraseña incorrectos.",
  "emails.signup.email_already_exists": "Ese correo ya tiene una cuenta. Inicia sesión.",
  "auth.rate_limited": "Demasiados intentos. Espera un momento e inténtalo de nuevo.",
  "sessions.limit_reached": "Llegaste al máximo de sesiones abiertas. Cierra alguna e inténtalo de nuevo.",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function errorFrom(status: number, body: unknown): AccountsError {
  const error = isRecord(body) && isRecord(body.error) ? body.error : null;
  const scope = typeof error?.scope === "string" ? error.scope : "";
  const known = MESSAGES[scope];
  if (known) return new AccountsError(status, scope, known);
  if (status === 422) {
    return new AccountsError(
      status,
      scope,
      "Revisa el correo y la contraseña: mínimo 8 caracteres, con mayúsculas, minúsculas, un número y un símbolo (*, & o $).",
    );
  }
  if (status === 403 && scope.startsWith("embedded_auth.")) {
    return new AccountsError(status, scope, "Este sitio no está autorizado en Foundathyon. Avisa al administrador.");
  }
  if (status === 429) return new AccountsError(status, scope, MESSAGES["auth.rate_limited"] ?? "");
  if (status >= 500) return new AccountsError(status, scope, "Foundathyon no está disponible. Inténtalo en unos segundos.");
  return new AccountsError(status, scope, "No se pudo completar el acceso. Inténtalo de nuevo.");
}

async function call(path: string, init: RequestInit & { bearer?: string } = {}): Promise<unknown> {
  if (!foundathyonConfigured) {
    throw new AccountsError(0, "config", "Falta configurar VITE_FOUNDATHYON_AUTH_URL y VITE_FOUNDATHYON_PUBLIC_KEY.");
  }
  const { bearer, ...rest } = init;
  const headers = new Headers(rest.headers);
  if (rest.body) headers.set("Content-Type", "application/json");
  headers.set("X-Accounts-Client", "embedded/1");
  headers.set("X-Accounts-Publishable-Key", PUBLISHABLE_KEY);
  if (bearer) headers.set("X-Accounts-Authorization", `Bearer ${bearer}`);

  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, { ...rest, headers });
  } catch {
    throw new AccountsError(0, "network", "No pude conectar con el servicio de acceso. Revisa tu conexión.");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw errorFrom(response.status, body);
  return isRecord(body) ? body.data : null;
}

function toTokens(data: unknown): Tokens | null {
  if (!isRecord(data) || typeof data.access_token !== "string" || typeof data.refresh_token !== "string") return null;
  return { access_token: data.access_token, refresh_token: data.refresh_token };
}

/** `POST /emails/signin`. */
export async function signInWithEmail(email: string, password: string): Promise<Tokens> {
  const tokens = toTokens(await call("/emails/signin", { method: "POST", body: JSON.stringify({ email, password }) }));
  if (!tokens) throw new AccountsError(200, "invalid_response", "Foundathyon respondió algo inesperado. Inténtalo de nuevo.");
  return tokens;
}

/** `POST /emails/signup`. Devuelve `null` si la app exige verificar el correo antes de abrir sesión. */
export async function signUpWithEmail(email: string, password: string): Promise<Tokens | null> {
  return toTokens(await call("/emails/signup", { method: "POST", body: JSON.stringify({ email, password }) }));
}

/** `GET /refresh-jwt`. Devuelve el par nuevo: el refresh token anterior deja de servir. */
export async function refreshTokens(refreshToken: string): Promise<Tokens> {
  const tokens = toTokens(await call("/refresh-jwt", { bearer: refreshToken }));
  if (!tokens) throw new AccountsError(200, "invalid_response", "No se pudo renovar la sesión.");
  return tokens;
}

/** Cierra la sesión en Foundathyon si el servicio lo permite. Un fallo no impide cerrar sesión localmente. */
export async function revokeSession(refreshToken: string): Promise<void> {
  try {
    await call("/logout", { method: "POST", bearer: refreshToken });
  } catch {
    /* La sesión local se borra de todos modos. */
  }
}

/** `GET /oauths/link`: URL a la que hay que enviar al navegador para entrar con Google. */
export async function getOAuthLink(provider: "google"): Promise<string> {
  // Debe ser una de las URLs registradas en el proveedor. Sin `VITE_FOUNDATHYON_REDIRECT_URL`, se vuelve al sitio actual.
  const params = new URLSearchParams({ provider, platform: "web", redirect_url: REDIRECT_URL || `${window.location.origin}/` });
  const data = await call(`/oauths/link?${params.toString()}`);
  if (typeof data !== "string") throw new AccountsError(200, "invalid_response", "No se pudo iniciar el acceso con Google.");
  return data;
}

/** `POST /oauth/exchange`: cambia el `code` de la URL de retorno por tokens (válido 60 s y una sola vez). */
export async function exchangeOAuthCode(code: string): Promise<Tokens> {
  const redirect_uri = REDIRECT_URL || `${window.location.origin}/`;
  const tokens = toTokens(await call("/oauth/exchange", { method: "POST", body: JSON.stringify({ code, redirect_uri }) }));
  if (!tokens) throw new AccountsError(200, "invalid_response", "No se pudo completar el acceso con Google.");
  return tokens;
}
