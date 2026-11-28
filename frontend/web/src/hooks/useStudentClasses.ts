import { useCallback, useEffect, useState } from "react";
import { ApiRequestError } from "../services/api.ts";
import { fetchMyClasses } from "../services/classroomsApi.ts";
import type { ClassroomSummary } from "../types/classes.ts";

/** Aulas del alumno con su temario, desde `GET /api/classrooms` y `GET /api/classrooms/{id}/topics`. */
export function useStudentClasses() {
  const [classes, setClasses] = useState<ClassroomSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchMyClasses()
      .then((rooms) => {
        if (!active) return;
        setClasses(rooms);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof ApiRequestError ? err.message : "No pudimos cargar tus aulas.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const addClass = useCallback((classroom: ClassroomSummary) => {
    setClasses((prev) => (prev.some((c) => c.id === classroom.id) ? prev : [...prev, classroom]));
  }, []);

  return { classes, loading, error, addClass };
}
