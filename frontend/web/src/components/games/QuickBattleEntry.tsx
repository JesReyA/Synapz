import { useRetosClassroom } from "../../hooks/useRetosClassroom.ts";
import { QuickBattleGame } from "../challenges/QuickBattleGame.tsx";

/** Duelo rápido del aula elegida en Retos, sin props. */
export function QuickBattleEntry() {
  return <QuickBattleGame classroomId={useRetosClassroom()} />;
}
