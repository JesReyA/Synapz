import { expireSession, getToken } from "./session.ts";

/**
 * URL base del backend. Variable de entorno: `VITE_API_URL`
 * (`VITE_API_BASE_URL` se acepta por compatibilidad con configuraciones anteriores).
 *
 * Vite incrusta el valor al compilar: en producción hay que definirla antes del build y volver a desplegar.
 * Se quitan la barra final y un `/api` final, porque las rutas ya empiezan por `/api`.
 */
const DEV_FALLBACK = import.meta.env.DEV ? "http://localhost:8000" : "";
const raw: unknown = import.meta.env.VITE_API_URL || import.meta.env.VITE_API_BASE_URL || DEV_FALLBACK;

export const API_URL: string = String(raw)
  .trim()
  .replace(/\/+$/, "")
  .replace(/\/api$/, "");

/**
 * `fetch` hacia el backend. Adjunta `Authorization: Bearer <token>` si hay sesión y, si el backend
 * responde 401, limpia la sesión local para que la interfaz vuelva al login.
 */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = await getToken();
  if (token && !headers.has("Authorization")) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (response.status === 401 && token) await expireSession();
  return response;
}
