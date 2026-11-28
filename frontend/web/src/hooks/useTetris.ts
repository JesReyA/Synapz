import { useCallback, useEffect, useRef, useState } from "react";
import {
  createTetris,
  dropIntervalMs,
  hardDrop,
  moveHorizontal,
  rotate,
  softDrop,
  tick,
  togglePause as togglePauseState,
} from "../lib/games/tetris.ts";
import { analyzeTetrisAction, didLock } from "../lib/games/tetrisSignals.ts";
import type { MoveSignal } from "../types/moveSignals.ts";
import type { TetrisState, TetrisVia } from "../types/tetris.ts";
import { useMoveSignals } from "./useMoveSignals.ts";

export interface TetrisApi {
  state: TetrisState;
  signals: readonly MoveSignal[];
  left: () => void;
  right: () => void;
  rotateCw: () => void;
  rotateCcw: () => void;
  soft: () => void;
  hard: () => void;
  togglePause: () => void;
  reset: () => void;
}

/**
 * Estado del Tetris y gravedad. El intervalo solo existe mientras la partida
 * está en curso y se reprograma al subir de nivel, al reanudar y al reiniciar.
 * El teclado lo gestiona el componente, en su contenedor.
 */
export function useTetris(): TetrisApi {
  const signalsApi = useMoveSignals("tetris");
  const { emit, startSession } = signalsApi;

  // El estado inicial se guarda una sola vez (StrictMode puede invocar dos veces
  // el inicializador) para que la referencia de abajo parta del mismo valor.
  const [initial] = useState<TetrisState>(createTetris);
  const [state, setState] = useState<TetrisState>(initial);
  // Cambia en cada reinicio para que la gravedad empiece con un intervalo nuevo.
  const [session, setSession] = useState(0);

  // Último estado calculado. Solo se lee y escribe dentro de callbacks (incluido
  // el del intervalo), nunca durante el render.
  const latest = useRef<TetrisState | null>(null);

  // El estado siguiente se calcula, se analiza y se emite aquí, fuera de los
  // actualizadores de setState: React puede ejecutar un actualizador dos veces
  // en StrictMode y las señales se duplicarían. Así los actualizadores no
  // hacen falta y el análisis corre una sola vez por acción. Se ignora
  // cualquier rechazo (`ok: false`): la partida sigue igual.
  const play = useCallback(
    (step: (s: TetrisState) => TetrisState, via?: TetrisVia) => {
      const prev = latest.current ?? initial;
      const next = step(prev);
      if (next === prev) return;
      if (via !== undefined && didLock(prev, next)) {
        for (const input of analyzeTetrisAction(prev, next, via)) emit(input);
      }
      latest.current = next;
      setState(next);
    },
    [initial, emit],
  );

  const { status, level } = state;
  useReportOutcome(status === "over", () => ({
    level: null,
    completed: true,
    metrics: { lines: state.lines, score: state.score, level: state.level },
  }));
  useEffect(() => {
    if (status !== "playing") return undefined;
    // El tic pasa por `play` para leer el último estado de la referencia y
    // analizar el fijado por gravedad igual que el resto de acciones.
    const id = setInterval(() => {
      play(tick, "gravity");
    }, dropIntervalMs(level));
    return () => {
      clearInterval(id);
    };
  }, [status, level, session, play]);

  const left = useCallback(() => {
    play((prev) => moveHorizontal(prev, -1));
  }, [play]);
  const right = useCallback(() => {
    play((prev) => moveHorizontal(prev, 1));
  }, [play]);
  const rotateCw = useCallback(() => {
    play((prev) => rotate(prev, 1));
  }, [play]);
  const rotateCcw = useCallback(() => {
    play((prev) => rotate(prev, -1));
  }, [play]);
  const soft = useCallback(() => {
    play(softDrop, "soft_drop");
  }, [play]);
  const hard = useCallback(() => {
    play(hardDrop, "hard_drop");
  }, [play]);
  const togglePause = useCallback(() => {
    play(togglePauseState);
  }, [play]);
  const reset = useCallback(() => {
    const next = createTetris();
    latest.current = next;
    setState(next);
    setSession((n) => n + 1);
    startSession();
  }, [startSession]);

  return {
    state,
    signals: signalsApi.signals,
    left,
    right,
    rotateCw,
    rotateCcw,
    soft,
    hard,
    togglePause,
    reset,
  };
}
