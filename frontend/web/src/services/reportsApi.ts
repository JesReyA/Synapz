/** Reportes y resumen del docente (API_CONTRACT.md §2.8 y §2.15). */
import type { ClassroomReport, CreateStrategyRequest, CreateStrategyResponse, TeacherOverviewResponse } from "../types/teacher.ts";
import { apiFetch } from "./api.ts";

/** `GET /api/reports/classroom/{id}` */
export function fetchClassroomReport(classroomId: string, signal?: AbortSignal): Promise<ClassroomReport> {
  return apiFetch<ClassroomReport>(`/api/reports/classroom/${encodeURIComponent(classroomId)}`, { signal });
}

/** `POST /api/reports/classroom/{id}/strategies` */
export function createStrategy(classroomId: string, request: CreateStrategyRequest): Promise<CreateStrategyResponse> {
  return apiFetch<CreateStrategyResponse>(`/api/reports/classroom/${encodeURIComponent(classroomId)}/strategies`, {
    method: "POST",
    body: request,
  });
}

/** `GET /api/teacher/overview` */
export function fetchTeacherOverview(signal?: AbortSignal): Promise<TeacherOverviewResponse> {
  return apiFetch<TeacherOverviewResponse>("/api/teacher/overview", { signal });
}
