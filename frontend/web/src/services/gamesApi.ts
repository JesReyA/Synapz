/**
 * Juego rápido, ranking y puntos extra (API_CONTRACT.md §2.7, §2.11 y §2.16).
 * El servidor guarda las respuestas correctas y calcula los puntos: el cliente solo muestra lo que el servidor confirma.
 */
import type {
  LeaderboardResponse,
  QuickGameAnswerRequest,
  QuickGameAnswerResponse,
  QuickGameResponse,
  SubmitQuickGameResponse,
} from "../types/challenges.ts";
import type { GrantBonusPointsRequest, GrantBonusPointsResponse } from "../types/teacher.ts";
import { apiFetch } from "./api.ts";

/** Evento con el que una pantalla pide al ranking que se consulte de inmediato (p. ej. al terminar una partida). */
export const LEADERBOARD_REFRESH_EVENT = "synapz:leaderboard-refresh";

export function requestLeaderboardRefresh(): void {
  window.dispatchEvent(new Event(LEADERBOARD_REFRESH_EVENT));
}

/** `GET /api/math/quick-game`. Puede tardar unos segundos la primera vez: el servidor redacta preguntas del temario. */
export function fetchQuickGame(classroomId: string, count = 14, signal?: AbortSignal): Promise<QuickGameResponse> {
  const query = new URLSearchParams({ classroom_id: classroomId, count: String(count) });
  return apiFetch<QuickGameResponse>(`/api/math/quick-game?${query.toString()}`, { signal, timeoutMs: 60_000 });
}

/** `POST /api/math/quick-game/{game_id}/answer` */
export function answerQuickGame(gameId: string, request: QuickGameAnswerRequest): Promise<QuickGameAnswerResponse> {
  return apiFetch<QuickGameAnswerResponse>(`/api/math/quick-game/${encodeURIComponent(gameId)}/answer`, {
    method: "POST",
    body: request,
  });
}

/** `POST /api/math/quick-game/submit` */
export function submitQuickGame(gameId: string): Promise<SubmitQuickGameResponse> {
  return apiFetch<SubmitQuickGameResponse>("/api/math/quick-game/submit", { method: "POST", body: { game_id: gameId } });
}

/** `GET /api/math/leaderboard` */
export function fetchLeaderboard(classroomId: string, signal?: AbortSignal): Promise<LeaderboardResponse> {
  const query = new URLSearchParams({ classroom_id: classroomId });
  return apiFetch<LeaderboardResponse>(`/api/math/leaderboard?${query.toString()}`, { signal });
}

/** `POST /api/classrooms/{id}/bonus-points`. Lanza `ApiRequestError` si falla. */
export async function grantBonusPoints(
  classroomId: string,
  request: GrantBonusPointsRequest,
): Promise<GrantBonusPointsResponse> {
  const response = await apiFetch<GrantBonusPointsResponse>(`/api/classrooms/${encodeURIComponent(classroomId)}/bonus-points`, {
    method: "POST",
    body: request,
  });
  requestLeaderboardRefresh();
  return response;
}
