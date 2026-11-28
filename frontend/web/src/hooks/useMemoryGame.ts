import { useCallback, useEffect, useRef, useState } from "react";
import { MISMATCH_DELAY_MS, createMemory, flip, isLocked, resolveMismatch } from "../lib/games/memory.ts";
import { analyzeMemoryFlip, createRecall } from "../lib/games/memorySignals.ts";
import type { MemoryDifficulty, MemoryRecall, MemoryState } from "../types/memory.ts";
import type { MoveSignal } from "../types/moveSignals.ts";
import { useGameTimer } from "./useGameTimer.ts";
import { useMoveSignals } from "./useMoveSignals.ts";

export interface MemoryGameApi {
  difficulty: MemoryDifficulty;
  state: MemoryState;
  /** Segundos desde el primer volteo; se detiene al ganar. */
  elapsed: number;
  /** Hay un par fallido a la vista: no se aceptan más volteos. */
  locked: boolean;
  /** Partida ganada. */
  finished: boolean;
  flipCard: (index: number) => void;
  changeDifficulty: (difficulty: MemoryDifficulty) => void;
  reset: () => void;
  /**
   * Todas las señales registradas, también las de sesiones anteriores: "Nueva partida" y el cambio
   * de nivel inician una sesión nueva pero no borran el registro. Filtrar por `sessionId` para la
   * partida actual, cuya secuencia es consecutiva desde 1.
   */
  signals: readonly MoveSignal[];
}

/** Estado, espera del par fallido, cronómetro y señales de jugada del Memorama. */
export function useMemoryGame(): MemoryGameApi {
  const signalsApi = useMoveSignals("memorama");
  const { emit, startSession } = signalsApi;

  const [difficulty, setDifficulty] = useState<MemoryDifficulty>("facil");
  // El estado inicial se guarda una sola vez (StrictMode puede invocar dos veces el inicializador)
  // para que la referencia de abajo parta del mismo valor.
  const [initial] = useState<MemoryState>(() => createMemory("facil"));
  const [state, setState] = useState<MemoryState>(initial);
  const [started, setStarted] = useState(false);

  // Último estado calculado y cartas vistas. Solo se leen y escriben dentro de callbacks (incluido
  // el del temporizador), nunca durante el render.
  const latest = useRef<MemoryState | null>(null);
  const recall = useRef<MemoryRecall | null>(null);

  const finished = state.status === "won";
  const locked = isLocked(state);
  const timer = useGameTimer(started && !finished);
  const resetTimer = timer.reset;
  useReportOutcome(finished, () => {
    const { rows, cols } = MEMORY_LEVELS[difficulty];
    return {
      level: difficulty,
      completed: true,
      metrics: { attempts: state.attempts, pairs: (rows * cols) / 2, elapsed_s: timer.elapsed },
    };
  });

  const commit = useCallback((next: MemoryState) => {
    latest.current = next;
    setState(next);
  }, []);

  // Con un par fallido a la vista, lo oculta tras la espera. El cleanup cancela
  // la espera al reiniciar, cambiar de nivel o desmontar. No emite señales.
  useEffect(() => {
    if (!locked) return;
    const id = setTimeout(() => commit(resolveMismatch(latest.current ?? initial)), MISMATCH_DELAY_MS);
    return () => clearTimeout(id);
  }, [locked, commit, initial]);

  // El estado anterior sale de la referencia y no del cierre: así dos volteos en el mismo evento
  // se ven en orden. El análisis y la emisión van aquí y no dentro de un actualizador de
  // `setState`: React puede ejecutar un actualizador dos veces en StrictMode y las señales se
  // duplicarían. Si el motor ignora el volteo devuelve la misma referencia: sin análisis ni señales.
  const flipCard = useCallback(
    (index: number) => {
      const prev = latest.current ?? initial;
      const next = flip(prev, index);
      if (next === prev) return;
      const analysis = analyzeMemoryFlip(prev, next, index, recall.current ?? createRecall());
      // Se ignora cualquier rechazo (`ok: false`): la partida sigue igual.
      for (const input of analysis.signals) emit(input);
      recall.current = analysis.recall;
      setStarted(true);
      commit(next);
    },
    [initial, emit, commit],
  );

  const start = useCallback(
    (level: MemoryDifficulty) => {
      commit(createMemory(level));
      setStarted(false);
      resetTimer();
      recall.current = createRecall();
      startSession();
    },
    [commit, resetTimer, startSession],
  );

  const changeDifficulty = useCallback(
    (level: MemoryDifficulty) => {
      setDifficulty(level);
      start(level);
    },
    [start],
  );

  const reset = useCallback(() => start(difficulty), [start, difficulty]);

  return {
    difficulty,
    state,
    elapsed: timer.elapsed,
    locked,
    finished,
    flipCard,
    changeDifficulty,
    reset,
    signals: signalsApi.signals,
  };
}
