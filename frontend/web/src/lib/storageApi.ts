/**
 * Material de los temas (API_CONTRACT.md §2.1). El frontend nunca habla con Supabase:
 * sube y consulta a través del backend, que firma las URLs de los buckets privados.
 *
 * `apiFetch` envía `Authorization: Bearer <access token>` hacia `VITE_API_URL`. El token lo guarda
 * y refresca el SDK de Foundathyon (ver `services/session.ts`), por eso aquí no se lee de `localStorage`.
 */
import { apiFetch } from "../services/api.ts";
import type { UploadMaterialResponse } from "../types/teacher.ts";

export interface TopicMaterial {
  id: string;
  filename: string;
  mime: string;
  chars: number;
  size: number;
  /** URL firmada temporal. `null` si el backend no pudo firmarla. */
  url: string | null;
}

export interface TopicMaterialsResponse {
  topic_id: string;
  /** Segundos de vigencia de las URLs. */
  expires_in: number;
  files: TopicMaterial[];
}

export class StorageApiError extends Error {
  readonly code: string;
  readonly status: number;
  constructor(code: string, status: number, message: string) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Los datos de demostración usan ids como `t-mate-1`; solo los UUID existen en la base de datos. */
export function isRealId(id: string): boolean {
  return UUID_RE.test(id);
}

async function failure(response: Response, fallback: string): Promise<StorageApiError> {
  let code = "INTERNAL";
  let message = fallback;
  try {
    const body: unknown = await response.json();
    const detail = typeof body === "object" && body !== null ? (body as { detail?: unknown }).detail : undefined;
    if (typeof detail === "object" && detail !== null) {
      const d = detail as { code?: unknown; message?: unknown };
      if (typeof d.code === "string") code = d.code;
      if (typeof d.message === "string") message = d.message;
    } else if (Array.isArray(detail)) {
      code = "VALIDATION_ERROR";
    }
  } catch {
    /* cuerpo sin JSON: se usa el mensaje por defecto */
  }
  if (response.status === 401) message = "Tu sesión expiró. Vuelve a iniciar sesión.";
  return new StorageApiError(code, response.status, message);
}

async function request(path: string, init: RequestInit, fallback: string): Promise<Response> {
  let response: Response;
  try {
    response = await apiFetch(path, init);
  } catch {
    throw new StorageApiError("NETWORK", 0, "No se pudo conectar con el servidor. Revisa tu conexión.");
  }
  if (!response.ok) throw await failure(response, fallback);
  return response;
}

/** Sube un PDF o PPTX al tema. El backend extrae el texto y lo guarda para el grounding de Feyn. */
export async function uploadMaterial(topicId: string, file: File): Promise<UploadMaterialResponse> {
  const form = new FormData();
  form.append("topic_id", topicId);
  form.append("file", file, file.name);
  // Sin `Content-Type`: el navegador añade el boundary del multipart.
  const response = await request("/api/materials/upload", { method: "POST", body: form }, "No se pudo subir el archivo.");
  return (await response.json()) as UploadMaterialResponse;
}

/** Archivos del tema con URLs firmadas. Docente dueño del aula o alumno inscrito. */
export async function listTopicMaterials(topicId: string, signal?: AbortSignal): Promise<TopicMaterialsResponse> {
  const response = await request(
    `/api/topics/${encodeURIComponent(topicId)}/materials`,
    signal ? { signal } : {},
    "No se pudieron cargar los materiales.",
  );
  return (await response.json()) as TopicMaterialsResponse;
}

/** Borra un archivo del tema (solo el docente dueño). */
export async function deleteMaterial(topicId: string, materialId: string): Promise<void> {
  await request(
    `/api/topics/${encodeURIComponent(topicId)}/materials/${encodeURIComponent(materialId)}`,
    { method: "DELETE" },
    "No se pudo eliminar el archivo.",
  );
}
