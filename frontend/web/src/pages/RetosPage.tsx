import { useState } from "react";
import { FriendsStreakPanel } from "../components/challenges/FriendsStreakPanel.tsx";
import { LiveLeaderboard } from "../components/challenges/LiveLeaderboard.tsx";
import { GAME_COMPONENTS } from "../components/games/gameRegistry.ts";
import { GamesMasonry } from "../components/games/GamesMasonry.tsx";
import { GameView } from "../components/games/GameView.tsx";
import { RetosClassroomContext } from "../context/retosClassroomContextValue.ts";
import { useLeaderboard } from "../hooks/useLeaderboard.ts";
import { gameInfo } from "../lib/games/catalog.ts";
import { toDay } from "../lib/progressAnalysis.ts";
import { MOCK_STREAK_FRIENDS } from "../services/mockChallenges.ts";
import type { ClassroomSummary } from "../types/classes.ts";
import type { GameId } from "../types/games.ts";

interface RetosPageProps {
  /** Aulas del alumno. El ranking y el duelo rápido usan una de ellas. */
  classes: ClassroomSummary[];
}

export function RetosPage({ classes }: RetosPageProps) {
  const [pickedId, setPickedId] = useState<string | null>(null);
  const [openGame, setOpenGame] = useState<GameId | null>(null);
  const [lastOpened, setLastOpened] = useState<GameId | null>(null);

  // Por defecto, la primera aula de Matemáticas; si no hay, la primera aula.
  const classroomId =
    classes.find((c) => c.id === pickedId)?.id ?? classes.find((c) => c.subject_area === "math")?.id ?? classes[0]?.id ?? null;
  const leaderboard = useLeaderboard(classroomId);

  const handleOpen = (id: GameId) => {
    setLastOpened(id);
    setOpenGame(id);
  };

  const OpenGameComponent = openGame === null ? null : GAME_COMPONENTS[openGame];

  return (
    <RetosClassroomContext.Provider value={classroomId}>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_18rem] md:gap-5">
        <div className="min-w-0">
          {openGame === null || OpenGameComponent === null ? (
            <GamesMasonry onOpen={handleOpen} lastOpened={lastOpened} />
          ) : (
            <GameView game={gameInfo(openGame)} onBack={() => setOpenGame(null)}>
              <OpenGameComponent />
            </GameView>
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-4 md:gap-5 lg:sticky lg:top-6 lg:self-start">
          {classes.length > 1 && (
            <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-300">
              Aula del ranking
              <select
                value={classroomId ?? ""}
                onChange={(e) => setPickedId(e.target.value)}
                className="h-10 rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-900 focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:outline-none dark:border-[#2A3347] dark:bg-[#161E30] dark:text-white"
              >
                {classes.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} · {c.grade_group}
                  </option>
                ))}
              </select>
            </label>
          )}
          <LiveLeaderboard entries={leaderboard} />
          <FriendsStreakPanel
            streak={MOCK_STREAK_FRIENDS.streak}
            friends={MOCK_STREAK_FRIENDS.friends}
            inviteCode={MOCK_STREAK_FRIENDS.invite_code}
            today={toDay(MOCK_STREAK_FRIENDS.generated_at)}
          />
        </div>
      </div>
    </RetosClassroomContext.Provider>
  );
}
