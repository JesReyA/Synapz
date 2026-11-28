import type { DifficultyRecommendation, GameAttemptRequest, GameAttemptResponse } from "../types/adaptive.ts";
import type { GameId } from "../types/games.ts";
import { apiFetch } from "./api.ts";

/** Motor adaptativo PISA (API_CONTRACT.md §2.17). Todas las rutas son de rol `student`. */

/** `GET /api/adaptive/difficulty/{game_id}` */
export function fetchDifficulty(gameId: GameId, signal?: AbortSignal): Promise<DifficultyRecommendation> {
  return apiFetch<DifficultyRecommendation>(`/api/adaptive/difficulty/${encodeURIComponent(gameId)}`, { signal });
}

/** `POST /api/adaptive/game-attempts` */
export function submitGameAttempt(request: GameAttemptRequest): Promise<GameAttemptResponse> {
  return apiFetch<GameAttemptResponse>("/api/adaptive/game-attempts", { method: "POST", body: request });
}
