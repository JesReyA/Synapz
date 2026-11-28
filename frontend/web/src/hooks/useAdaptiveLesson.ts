import { useEffect, useState } from "react";
import { ApiRequestError } from "../services/api.ts";
import { adaptLesson } from "../services/lessonsApi.ts";
import type { AdaptLessonResponse, ApiError, Modality } from "../types/classes.ts";

type LessonState =
  | { key: string; status: "ready"; lesson: AdaptLessonResponse }
  | { key: string; status: "error"; error: ApiError };

interface Args {
  classroomId: string;
  topicId: string;
  modality: Modality;
  previousModality?: Modality;
  /** Cambia para forzar una regeneración con la misma modalidad. */
  nonce: number;
}

const API_ERROR_CODES: readonly string[] = ["NO_TEACHER_MATERIAL", "AI_INVALID_OUTPUT", "AI_UNAVAILABLE", "NOT_FOUND"];

function toApiError(err: unknown): ApiError {
  if (err instanceof ApiRequestError) {
    const code = API_ERROR_CODES.includes(err.code) ? (err.code as ApiError["code"]) : "INTERNAL";
    return { code, message: err.message };
  }
  return { code: "INTERNAL", message: "No pudimos generar la explicación. Intenta de nuevo." };
}

export function useAdaptiveLesson({ classroomId, topicId, modality, previousModality, nonce }: Args) {
  const [state, setState] = useState<LessonState | null>(null);
  const key = `${topicId}:${modality}:${nonce}`;

  useEffect(() => {
    const controller = new AbortController();
    adaptLesson(
      {
        classroom_id: classroomId,
        topic_id: topicId,
        modality,
        ...(previousModality ? { previous_modality: previousModality } : {}),
      },
      controller.signal,
    )
      .then((lesson) => {
        if (!controller.signal.aborted) setState({ key, status: "ready", lesson });
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setState({ key, status: "error", error: toApiError(err) });
      });
    return () => controller.abort();
  }, [key, classroomId, topicId, modality, previousModality]);

  const loading = state?.key !== key;
  return {
    loading,
    lesson: !loading && state?.status === "ready" ? state.lesson : null,
    error: !loading && state?.status === "error" ? state.error : null,
  };
}
