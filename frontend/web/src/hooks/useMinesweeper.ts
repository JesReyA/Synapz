import { useCallback, useRef, useState } from "react";
import { createMineState, reveal, toggleFlag } from "../lib/games/minesweeper.ts";
import { analyzeMineAction } from "../lib/games/minesweeperSignals.ts";
import type { MineActionKind, MineDifficulty, MineState } from "../types/minesweeper.ts";
import type { MoveSignal } from "../types/moveSignals.ts";
import { useGameTimer } from "./useGameTimer.ts";
import { useMoveSignals } from "./useMoveSignals.ts";

export interface UseMinesweeper {
  difficulty: MineDifficulty;
  state: MineState;
  flagMode: boolean;
  /** Segundos desde la primera casilla revelada. */
  elapsed: number;
  /** `mines - flags`; puede ser negativo. */
  minesLeft: number;
  /** Partida ganada o perdida: el tablero no acepta acciones. */
  finished: boolean;
  open: (index: number) => void;
  flag: (index: number) => void;
  toggleFlagMode: () => void;
  changeDifficulty: (difficulty: MineDifficulty) => void;
  reset: () => void;
  /**
   * Todas las señales registradas, también las de sesiones anteriores: "Nueva partida" y el cambio
   * de dificultad inician una sesión nueva pero no borran el registro. Filtrar por `sessionId` para
   * la partida actual, cuya secuencia es consecutiva desde 1.
   */
  signals: readonly MoveSignal[];
}

/** Estado y acciones del Buscaminas. El cronómetro corre solo mientras `status === "playing"`. */
export function useMinesweeper(): UseMinesweeper {
  const signalsApi = useMoveSignals("buscaminas");
  const { emit, startSession } = signalsApi;

  // El estado inicial se guarda una sola vez (StrictMode puede invocar dos veces el inicializador)
  // para que la referencia de abajo parta del mismo valor.
  const [initial] = useState<MineState>(() => createMineState("facil"));
  const [difficulty, setDifficulty] = useState<MineDifficulty>("facil");
  const [state, setState] = useState<MineState>(initial);
  const [flagMode, setFlagMode] = useState(false);
  const timer = useGameTimer(state.status === "playing");
  const resetTimer = timer.reset;
  const finished = state.status === "won" || state.status === "lost";
  useReportOutcome(finished, () => ({
    level: difficulty,
    completed: state.status === "won",
    metrics: { flags_placed: state.flags, elapsed_s: timer.elapsed },
  }));

  // Último estado calculado. Solo se lee y escribe dentro de callbacks, nunca durante el render.
  const latest = useRef<MineState | null>(null);

  const commit = useCallback((next: MineState) => {
    latest.current = next;
    setState(next);
  }, []);

  // El estado siguiente, el análisis y la emisión van aquí y no dentro de un actualizador de
  // `setState`: React puede ejecutar un actualizador dos veces en StrictMode y las señales se
  // duplicarían. Así el actualizador sigue siendo puro.
  // Las funciones del motor devuelven la misma referencia si no cambian nada: sin análisis,
  // sin señales y sin renderizado en jugadas inválidas.
  const play = useCallback(
    (index: number, kind: MineActionKind) => {
      const prev = latest.current ?? initial;
      const next = kind === "flag" ? toggleFlag(prev, index) : reveal(prev, index);
      if (next === prev) return;
      // Se ignora cualquier rechazo (`ok: false`): la partida sigue igual.
      for (const input of analyzeMineAction(prev, next, index, kind)) emit(input);
      commit(next);
    },
    [initial, emit, commit],
  );

  const open = useCallback(
    (index: number) => play(index, flagMode ? "flag" : "reveal"),
    [play, flagMode],
  );

  const flag = useCallback((index: number) => play(index, "flag"), [play]);

  const toggleFlagMode = useCallback(() => setFlagMode((value) => !value), []);

  const changeDifficulty = useCallback(
    (next: MineDifficulty) => {
      setDifficulty(next);
      commit(createMineState(next));
      resetTimer();
      startSession();
    },
    [commit, resetTimer, startSession],
  );

  const reset = useCallback(() => {
    commit(createMineState(difficulty));
    resetTimer();
    startSession();
  }, [difficulty, commit, resetTimer, startSession]);

  return {
    difficulty,
    state,
    flagMode,
    elapsed: timer.elapsed,
    minesLeft: state.mines - state.flags,
    finished,
    open,
    flag,
    toggleFlagMode,
    changeDifficulty,
    reset,
    signals: signalsApi.signals,
  };
}
