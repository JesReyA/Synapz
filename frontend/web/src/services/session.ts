/**
 * Tokens de sesión de Foundathyon Accounts. Se guardan en `localStorage` para sobrevivir a recargas.
 * El access token dura 15 minutos y se renueva con el refresh token (`GET /refresh-jwt`); el refresh token
 * rota en cada renovación, así que siempre se guarda el par nuevo.
 */
const STORAGE_KEY = "synapz.session";

export interface Tokens {
  access_token: string;
  refresh_token: string;
}

function isTokens(value: unknown): value is Tokens {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.access_token === "string" && typeof v.refresh_token === "string";
}

export function getTokens(): Tokens | null {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
    return isTokens(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function saveTokens(tokens: Tokens): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ access_token: tokens.access_token, refresh_token: tokens.refresh_token }));
}

export function clearTokens(): void {
  localStorage.removeItem(STORAGE_KEY);
}

/** Evento que se emite cuando la sesión ya no se puede renovar. */
export const SESSION_EXPIRED_EVENT = "synapz:session-expired";
