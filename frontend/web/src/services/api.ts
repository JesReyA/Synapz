import { refreshTokens } from "./foundathyon.ts";
import { SESSION_EXPIRED_EVENT, clearTokens, getTokens, saveTokens } from "./session.ts";

/**
 * URL base del backend. Variable de entorno: `VITE_API_URL`
 * (`VITE_API_BASE_URL` se acepta por compatibilidad con configuraciones anteriores).
 *
 * Vite incrusta el valor al compilar: en producción hay que definirla antes del build y volver a desplegar.
 * Se quitan la barra final y un `/api` final, porque las rutas ya empiezan por `/api`.
 */
const raw: unknown = import.meta.env.VITE_API_URL ?? import.meta.env.VITE_API_BASE_URL ?? "";

export const API_URL: string = String(raw)
  .trim()
  .replace(/\/+$/, "")
  .replace(/\/api$/, "");

const DEFAULT_TIMEOUT_MS = 20_000;

/** Códigos de `ApiError` (API_CONTRACT.md §0) más los que genera el cliente. */
export type ApiErrorCode =
  | "VALIDATION_ERROR"
  | "UNAUTHORIZED"
  | "FORBIDDEN"
  | "NOT_FOUND"
  | "NO_TEACHER_MATERIAL"
  | "UNSUPPORTED_FILE"
  | "FILE_TOO_LARGE"
  | "AI_INVALID_OUTPUT"
  | "AI_UNAVAILABLE"
  | "INTERNAL"
  | "CONFIG"
  | "NETWORK"
  | "TIMEOUT"
  | "ABORTED";

/** Error de una llamada al backend, con un mensaje apto para mostrar al usuario. */
export class ApiRequestError extends Error {
  readonly code: ApiErrorCode;
  readonly status: number;
  constructor(code: ApiErrorCode, message: string, status = 0) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

const KNOWN_CODES: readonly string[] = [
  "VALIDATION_ERROR",
  "UNAUTHORIZED",
  "FORBIDDEN",
  "NOT_FOUND",
  "NO_TEACHER_MATERIAL",
  "UNSUPPORTED_FILE",
  "FILE_TOO_LARGE",
  "AI_INVALID_OUTPUT",
  "AI_UNAVAILABLE",
  "INTERNAL",
];

function isKnownCode(value: unknown): value is ApiErrorCode {
  return typeof value === "string" && KNOWN_CODES.includes(value);
}

/** Lee el error del backend: `{ detail: { code, message } }` o, en validaciones de FastAPI, `{ detail: [...] }`. */
function toRequestError(status: number, body: unknown): ApiRequestError {
  const detail = isRecord(body) ? body.detail : undefined;
  if (isRecord(detail) && isKnownCode(detail.code)) {
    const message = typeof detail.message === "string" ? detail.message : "No se pudo completar la solicitud.";
    return new ApiRequestError(detail.code, message, status);
  }
  if (status === 401) return new ApiRequestError("UNAUTHORIZED", "Tu sesión expiró. Inicia sesión de nuevo.", status);
  if (status === 403) return new ApiRequestError("FORBIDDEN", "No tienes permiso para hacer esto.", status);
  if (status === 404) return new ApiRequestError("NOT_FOUND", "No encontramos lo que buscas.", status);
  if (status === 422) return new ApiRequestError("VALIDATION_ERROR", "Revisa los datos e inténtalo de nuevo.", status);
  return new ApiRequestError("INTERNAL", "El servidor no pudo responder. Inténtalo en unos segundos.", status);
}

/** Una sola renovación a la vez: el refresh token rota y reutilizar el anterior cierra la sesión. */
let refreshing: Promise<string | null> | null = null;

function renewAccessToken(): Promise<string | null> {
  refreshing ??= (async () => {
    const current = getTokens();
    if (!current) return null;
    try {
      const next = await refreshTokens(current.refresh_token);
      saveTokens(next);
      return next.access_token;
    } catch {
      clearTokens();
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
      return null;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

export interface ApiFetchOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  /** Objeto que se envía como JSON. */
  body?: unknown;
  /** Cuerpo `multipart/form-data` (subida de archivos). El navegador fija el `Content-Type` con su boundary. */
  formData?: FormData;
  signal?: AbortSignal | undefined;
  timeoutMs?: number;
}

async function send(path: string, token: string, options: ApiFetchOptions): Promise<Response> {
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  options.signal?.addEventListener("abort", onAbort);
  const timer = window.setTimeout(() => controller.abort(), options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  try {
    const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
    if (options.body !== undefined) headers["Content-Type"] = "application/json";
    return await fetch(`${API_URL}${path}`, {
      method: options.method ?? "GET",
      headers,
      ...(options.formData ? { body: options.formData } : {}),
      ...(options.body !== undefined ? { body: JSON.stringify(options.body) } : {}),
      signal: controller.signal,
    });
  } catch {
    if (options.signal?.aborted) throw new ApiRequestError("ABORTED", "Solicitud cancelada.");
    if (controller.signal.aborted) throw new ApiRequestError("TIMEOUT", "El servidor tardó demasiado en responder.");
    throw new ApiRequestError("NETWORK", "No pude conectar con el servidor. Revisa tu conexión.");
  } finally {
    window.clearTimeout(timer);
    options.signal?.removeEventListener("abort", onAbort);
  }
}

/**
 * Llamada autenticada al backend. Añade `Authorization: Bearer <access token>`; si responde 401 renueva el token
 * una vez y reintenta. Sin sesión no hace ninguna petición de red. El llamador decide el tipo `T` de la respuesta,
 * que debe corresponder al contrato de `API_CONTRACT.md`.
 */
export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  if (!API_URL) throw new ApiRequestError("CONFIG", "Falta configurar VITE_API_URL.");
  const tokens = getTokens();
  if (!tokens) throw new ApiRequestError("UNAUTHORIZED", "Inicia sesión para continuar.", 401);

  let response = await send(path, tokens.access_token, options);
  if (response.status === 401) {
    const renewed = await renewAccessToken();
    if (renewed === null) throw new ApiRequestError("UNAUTHORIZED", "Tu sesión expiró. Inicia sesión de nuevo.", 401);
    response = await send(path, renewed, options);
  }

  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw toRequestError(response.status, body);
  return body as T;
}
