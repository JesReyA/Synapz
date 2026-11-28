import { useCallback, useEffect, useState } from "react";
import { ApiRequestError } from "../services/api.ts";
import { fetchClassroomReport } from "../services/reportsApi.ts";
import type { ClassroomReport } from "../types/teacher.ts";

interface Result {
  id: string;
  report: ClassroomReport | null;
  error: string | null;
}

/**
 * Reporte del aula (`GET /api/reports/classroom/{id}`). `loading` es verdadero mientras llega el del aula elegida.
 * Un aula sin puntajes todavía se informa como `report = null` (sin datos), no como error.
 */
export function useClassroomReport(classroomId: string | null) {
  const [result, setResult] = useState<Result | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!classroomId) return;
    const controller = new AbortController();
    fetchClassroomReport(classroomId, controller.signal)
      .then((report) => {
        if (!controller.signal.aborted) setResult({ id: classroomId, report: report.topics.length > 0 ? report : null, error: null });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setResult({
          id: classroomId,
          report: null,
          error: err instanceof ApiRequestError ? err.message : "No pudimos cargar el reporte.",
        });
      });
    return () => controller.abort();
  }, [classroomId, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const ready = classroomId !== null && result?.id === classroomId;
  return {
    report: ready ? result.report : null,
    error: ready ? result.error : null,
    loading: classroomId !== null && !ready,
    reload,
  };
}
