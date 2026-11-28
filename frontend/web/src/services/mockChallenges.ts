import type { StreakFriendsResponse } from "../types/challenges.ts";

/**
 * Rachas y amigos (`GET /api/social/streak-friends`, §2.12): el backend aún no tiene este endpoint, así que
 * el panel sigue mostrando datos de ejemplo. Ranking, juego rápido y puntos extra ya usan `gamesApi.ts`.
 */
export const MOCK_CLASSROOM_ID = "mock-classroom-matematicas";
const MY_STUDENT_ID = "me";

/** Semana del lunes 5 al domingo 11 de mayo de 2025, igual que el mock de Progreso. */
export const MOCK_STREAK_FRIENDS: StreakFriendsResponse = {
  classroom_id: MOCK_CLASSROOM_ID,
  generated_at: "2025-05-11T12:00:00Z",
  invite_code: "K7P2Q9",
  streak: {
    current_days: 5,
    best_days: 12,
    week: [
      { date: "2025-05-05", active: false },
      { date: "2025-05-06", active: false },
      { date: "2025-05-07", active: true },
      { date: "2025-05-08", active: true },
      { date: "2025-05-09", active: true },
      { date: "2025-05-10", active: true },
      { date: "2025-05-11", active: true },
    ],
  },
  friends: [
    { student_id: "s1", name: "Valeria M.", weekly_points: 1240, is_me: false },
    { student_id: MY_STUDENT_ID, name: "Alex R.", weekly_points: 980, is_me: true },
    { student_id: "s2", name: "Diego R.", weekly_points: 910, is_me: false },
    { student_id: "s3", name: "Camila T.", weekly_points: 640, is_me: false },
  ],
};