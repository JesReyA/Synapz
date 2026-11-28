const BASE_POINTS = 100;
const SPEED_BONUS_MAX = 50;
const SPEED_WINDOW_MS = 5000;

/**
 * Fórmula de puntos del juego rápido. Solo sirve para mostrar el avance mientras se juega: el puntaje oficial
 * lo calcula el servidor (`backend/app/services/quick_game_service.py`, mismas constantes) al cerrar la partida.
 */

/** Multiplicador por acierto consecutivo: x1 → x3 (tope). */
export function comboMultiplier(combo: number): number {
  return Math.min(3, 1 + Math.floor(combo / 3) * 0.5);
}

/** `combo` incluye el acierto actual. */
export function scoreForAnswer(responseMs: number, combo: number): number {
  const speed = Math.max(0, 1 - responseMs / SPEED_WINDOW_MS);
  const base = BASE_POINTS + Math.round(SPEED_BONUS_MAX * speed);
  return Math.round(base * comboMultiplier(combo));
}
