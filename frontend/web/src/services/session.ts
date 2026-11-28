/**
 * Sesión de Foundathyon. El SDK embebido (`window.Accounts`) guarda y refresca los tokens;
 * aquí solo se lee el access token vigente y se avisa cuando el backend lo rechaza.
 */
import type { AccountsSdk } from "../types/accounts.ts";

export function getAccounts(): AccountsSdk | null {
  return typeof window !== "undefined" ? (window.Accounts ?? null) : null;
}

/** Access token vigente, o `null` si no hay sesión (o el SDK no cargó). */
export async function getToken(): Promise<string | null> {
  const accounts = getAccounts();
  if (!accounts) return null;
  try {
    return await accounts.getToken();
  } catch {
    return null;
  }
}

/** Cierra la sesión en Foundathyon y borra los tokens del navegador. */
export async function clearToken(): Promise<void> {
  try {
    await getAccounts()?.signOut();
  } catch {
    /* sin red: el SDK ya limpió la sesión local */
  }
}

type Listener = () => void;
const listeners = new Set<Listener>();

/** Se llama cuando el backend responde 401: la sesión local ya no sirve. Devuelve la función para cancelar. */
export function onSessionExpired(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Cierra la sesión local y avisa a la interfaz para volver al login. */
export async function expireSession(): Promise<void> {
  await clearToken();
  listeners.forEach((fn) => fn());
}
