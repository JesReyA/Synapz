import { useEffect, useState } from "react";
import { LEADERBOARD_REFRESH_EVENT, fetchLeaderboard } from "../services/gamesApi.ts";
import type { LeaderboardEntry } from "../types/challenges.ts";

/** Cada cuántos milisegundos se vuelve a consultar el ranking mientras la pantalla está visible (§2.11). */
export const LEADERBOARD_POLL_MS = 5000;

/**
 * Ranking del aula. Se consulta al abrir la pantalla y cada 5 s mientras esté visible, y de inmediato cuando
 * alguien pide `requestLeaderboardRefresh()` (al terminar una partida o al dar puntos extra).
 * Si una consulta falla, se conserva el último ranking recibido.
 */
export function useLeaderboard(classroomId: string | null): LeaderboardEntry[] {
  const [state, setState] = useState<{ classroomId: string; entries: LeaderboardEntry[] } | null>(null);

  useEffect(() => {
    if (!classroomId) return;
    let active = true;
    let controller: AbortController | null = null;

    const load = () => {
      controller?.abort();
      controller = new AbortController();
      fetchLeaderboard(classroomId, controller.signal)
        .then((r) => {
          if (active) setState({ classroomId, entries: r.entries });
        })
        .catch(() => undefined);
    };

    load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") load();
    }, LEADERBOARD_POLL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") load();
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener(LEADERBOARD_REFRESH_EVENT, load);
    return () => {
      active = false;
      controller?.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener(LEADERBOARD_REFRESH_EVENT, load);
    };
  }, [classroomId]);

  // Un ranking de otra aula no se muestra mientras llega el nuevo.
  return state !== null && state.classroomId === classroomId ? state.entries : [];
}
