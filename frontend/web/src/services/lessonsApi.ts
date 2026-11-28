import type { AdaptLessonRequest, AdaptLessonResponse } from "../types/classes.ts";
import { apiFetch } from "./api.ts";

/** `POST /api/lessons/adapt` (API_CONTRACT.md §2.2). El backend lee el material y los gustos del alumno de la base. */
export function adaptLesson(request: AdaptLessonRequest, signal?: AbortSignal): Promise<AdaptLessonResponse> {
  // Gemini puede tardar: se da más margen que en el resto de llamadas.
  return apiFetch<AdaptLessonResponse>("/api/lessons/adapt", { method: "POST", body: request, signal, timeoutMs: 60_000 });
}
