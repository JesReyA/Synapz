import { useCallback, useRef, useState } from "react";
import { isSolved, moveByDirection, moveTile, shuffledBoard } from "../lib/games/slidingPuzzle.ts";
import {
  analyzeSlideBlocked,
  analyzeSlideMove,
  createSlideMemory,
} from "../lib/games/slidingSignals.ts";
import type { MoveSignal, MoveSignalInput } from "../types/moveSignals.ts";
import type { SlideBoard, SlideDirection, SlideSignalMemory } from "../types/slidingPuzzle.ts";
import { useGameTimer } from "./useGameTimer.ts";
import { useMoveSignals } from "./useMoveSignals.ts";

interface PuzzleState {
  board: SlideBoard;
  moves: number;
}

function newGame(): PuzzleState {
  return { board: shuffledBoard(), moves: 0 };
}

/** Un movimiento solo cuenta si cambia el tablero; con la partida ganada no hace nada. */
function applyMove(state: PuzzleState, next: (board: SlideBoard) => SlideBoard): PuzzleState {
  if (isSolved(state.board)) return state;
  const board = next(state.board);
  return board === state.board ? state : { board, moves: state.moves + 1 };
}

export interface SlidingPuzzleApi {
  board: SlideBoard;
  moves: number;
  started: boolean;
  won: boolean;
  elapsed: number;
  signals: readonly MoveSignal[];
  tapTile: (index: number) => void;
  move: (dir: SlideDirection) => void;
  reset: () => void;
}

export function useSlidingPuzzle(): SlidingPuzzleApi {
  const signalsApi = useMoveSignals("quince");
  const { emit, startSession } = signalsApi;

  // El estado inicial se guarda una sola vez (StrictMode puede invocar dos veces
  // el inicializador) para que las referencias de abajo partan del mismo valor.
  const [initial] = useState<PuzzleState>(newGame);
  const [game, setGame] = useState<PuzzleState>(initial);

  // Último estado y memoria calculados. Solo se leen y escriben dentro de
  // callbacks, nunca durante el render.
  const latest = useRef<PuzzleState | null>(null);
  const memory = useRef<SlideSignalMemory | null>(null);

  const won = isSolved(game.board);
  const started = game.moves > 0;
  const { elapsed, reset: resetTimer } = useGameTimer(started && !won);
  useReportOutcome(won, () => ({
    level: null,
    completed: true,
    metrics: { moves: game.moves, elapsed_s: elapsed },
  }));

  const commit = useCallback((next: PuzzleState, memoryNext: SlideSignalMemory) => {
    latest.current = next;
    memory.current = memoryNext;
    setGame(next);
  }, []);

  // Se ignora cualquier rechazo (`ok: false`): la partida sigue igual.
  const emitAll = useCallback(
    (inputs: readonly MoveSignalInput[]) => {
      for (const input of inputs) emit(input);
    },
    [emit],
  );

  // El análisis y la emisión van aquí, fuera de los actualizadores de setState:
  // React puede ejecutar un actualizador dos veces en StrictMode y las señales
  // se duplicarían. Así el actualizador sigue siendo puro.
  const play = useCallback(
    (
      step: (board: SlideBoard) => SlideBoard,
      blocked: (board: SlideBoard) => MoveSignalInput | null,
    ) => {
      const prev = latest.current ?? initial;
      if (isSolved(prev.board)) return;
      const mem = memory.current ?? createSlideMemory();
      const next = applyMove(prev, step);
      if (next !== prev) {
        const analysis = analyzeSlideMove(prev.board, next.board, mem);
        emitAll(analysis.signals);
        commit(next, analysis.memory);
        return;
      }
      const input = blocked(prev.board);
      if (input !== null) emitAll([input]);
    },
    [initial, emitAll, commit],
  );

  const tapTile = useCallback(
    (index: number) => {
      play(
        (board) => moveTile(board, index),
        (board) => {
          const tile = Number.isInteger(index) ? board[index] : undefined;
          // Índice fuera del tablero o hueco: el toque no emite señal.
          if (tile === undefined || tile === 0) return null;
          return analyzeSlideBlocked(board, "tap", { tile });
        },
      );
    },
    [play],
  );

  const move = useCallback(
    (dir: SlideDirection) => {
      play(
        (board) => moveByDirection(board, dir),
        (board) => analyzeSlideBlocked(board, "key", { direction: dir }),
      );
    },
    [play],
  );

  const reset = useCallback(() => {
    commit(newGame(), createSlideMemory());
    resetTimer();
    startSession();
  }, [commit, resetTimer, startSession]);

  return {
    board: game.board,
    moves: game.moves,
    started,
    won,
    elapsed,
    signals: signalsApi.signals,
    tapTile,
    move,
    reset,
  };
}
