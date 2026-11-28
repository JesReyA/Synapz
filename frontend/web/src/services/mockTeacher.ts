/**
 * Reportes del aula (`GET /api/reports/classroom/{id}`, §2.8). El backend aún no tiene este endpoint, así que
 * se sigue usando el dato de ejemplo: solo existe para las aulas de demostración. Con aulas reales devuelve `null`.
 * Aulas, temas y material ya usan el backend (`classroomsApi.ts` y `materialsApi.ts`).
 */
import { MOCK_REPORTS } from "../data/mockTeacher.ts";
import type { ClassroomReport } from "../types/teacher.ts";

const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export async function fetchClassroomReport(classroomId: string): Promise<ClassroomReport | null> {
  await delay(350);
  return MOCK_REPORTS[classroomId] ?? null;
}
