import { useCallback, useMemo, useRef, useState } from "react";
import { applyMove, initialState, isInCheck, legalMoves, statusOf } from "../lib/games/chess.ts";
import {
  analyzeChessAttempt,
  analyzeChessMove,
  createChessMemory,
  illegalAttemptOf,
} from "../lib/games/chessSignals.ts";
import type {
  ChessSignalMemory,
  ChessState,
  ChessStatus,
  Move,
  PromotionPiece,
  Square,
} from "../types/chess.ts";
import type { MoveSignal, MoveSignalInput } from "../types/moveSignals.ts";
import { useMoveSignals } from "./useMoveSignals.ts";

export interface PendingPromotion {
  from: Square;
  to: Square;
}

export interface ChessUiState {
  game: ChessState;
  selected: Square | null;
  pendingPromotion: PendingPromotion | null;
}

export function createChessUi(): ChessUiState {
  return { game: initialState(), selected: null, pendingPromotion: null };
}

/**
 * Toque en una casilla. Con la partida terminada o una promoción pendiente no hace nada.
 * Solo llama a `applyMove` con movimientos tomados de `legalMoves`.
 */
export function tapReducer(state: ChessUiState, sq: Square): ChessUiState {
  if (state.pendingPromotion !== null) return state;
  const { game, selected } = state;
  if (statusOf(game).kind !== "playing") return state;

  const piece = game.board[sq];
  const isOwn = piece !== null && piece !== undefined && piece.color === game.turn;

  if (selected !== null) {
    const moves = legalMoves(game, selected).filter((m) => m.to === sq);
    if (moves.length > 0) {
      if (moves.some((m) => m.promotion !== undefined)) {
        return { ...state, pendingPromotion: { from: selected, to: sq } };
      }
      return { game: applyMove(game, moves[0]), selected: null, pendingPromotion: null };
    }
    if (isOwn && sq !== selected) return { ...state, selected: sq };
    return { ...state, selected: null };
  }

  return isOwn ? { ...state, selected: sq } : state;
}

/** Completa la promoción pendiente con la pieza elegida. */
export function promoteReducer(state: ChessUiState, piece: PromotionPiece): ChessUiState {
  const pending = state.pendingPromotion;
  if (pending === null) return state;
  const move: Move = { from: pending.from, to: pending.to, promotion: piece };
  return { game: applyMove(state.game, move), selected: null, pendingPromotion: null };
}

export function cancelPromotionReducer(state: ChessUiState): ChessUiState {
  return state.pendingPromotion === null ? state : { ...state, selected: null, pendingPromotion: null };
}

export interface ChessApi {
  game: ChessState;
  selected: Square | null;
  pendingPromotion: PendingPromotion | null;
  status: ChessStatus;
  /** Partida terminada (mate o tablas). */
  ended: boolean;
  /** Destinos legales de la pieza seleccionada. */
  targets: ReadonlySet<Square>;
  /** Casilla del rey en jaque del jugador en turno, o null. */
  checkSquare: Square | null;
  lastMove: Move | null;
  tapSquare: (sq: Square) => void;
  choosePromotion: (piece: PromotionPiece) => void;
  cancelPromotion: () => void;
  reset: () => void;
  /**
   * Todas las señales registradas, también las de sesiones anteriores: "Nueva partida" inicia una
   * sesión nueva pero no borra el registro. Filtrar por `sessionId` para la partida actual, cuya
   * secuencia es consecutiva desde 1.
   */
  signals: readonly MoveSignal[];
}

export function useChess(): ChessApi {
  const signalsApi = useMoveSignals("ajedrez");
  const { emit, startSession } = signalsApi;
  const [initial] = useState<ChessUiState>(createChessUi);
  const [ui, setUi] = useState<ChessUiState>(initial);

  // Último estado calculado y memoria de señales. Solo se leen y escriben dentro de callbacks
  // (nunca durante el render). Así el estado siguiente se calcula y se analiza fuera de los
  // actualizadores de `setState`, que deben ser puros: React los puede invocar dos veces en
  // StrictMode y emitir señales dentro de ellos las duplicaría.
  const latest = useRef<ChessUiState | null>(null);
  const memory = useRef<ChessSignalMemory | null>(null);
  const { game, selected, pendingPromotion } = ui;

  const status = useMemo(() => statusOf(game), [game]);

  const targets = useMemo<ReadonlySet<Square>>(
    () => (selected === null ? new Set<Square>() : new Set(legalMoves(game, selected).map((m) => m.to))),
    [game, selected],
  );

  const checkSquare = useMemo<Square | null>(() => {
    if (!isInCheck(game, game.turn)) return null;
    const index = game.board.findIndex((p) => p !== null && p.type === "k" && p.color === game.turn);
    return index >= 0 ? index : null;
  }, [game]);

  const lastMove = game.history.length > 0 ? game.history[game.history.length - 1].move : null;

  const commit = useCallback(
    (prev: ChessUiState, next: ChessUiState, memoryNext: ChessSignalMemory) => {
      memory.current = memoryNext;
      if (next === prev) return;
      latest.current = next;
      setUi(next);
    },
    [],
  );

  // Entrega las entradas al módulo de señales fuera de `setState`. Se ignora `ok: false`.
  const emitAll = useCallback(
    (inputs: readonly MoveSignalInput[]) => {
      for (const input of inputs) emit(input);
    },
    [emit],
  );

  const tapSquare = useCallback(
    (sq: Square) => {
      const prev = latest.current ?? initial;
      const next = tapReducer(prev, sq);
      if (next === prev) return;
      const mem = memory.current ?? createChessMemory();
      let memoryNext = mem;
      if (next.game.history.length > prev.game.history.length) {
        const last = next.game.history[next.game.history.length - 1].move;
        const analysis = analyzeChessMove(prev.game, last, next.game, mem);
        emitAll(analysis.signals);
        memoryNext = analysis.memory;
      } else {
        const attempt = illegalAttemptOf(prev.game, prev.selected, sq);
        if (attempt !== null) {
          const analysis = analyzeChessAttempt(prev.game, attempt, mem);
          emitAll(analysis.signals);
          memoryNext = analysis.memory;
        }
      }
      commit(prev, next, memoryNext);
    },
    [initial, emitAll, commit],
  );

  const choosePromotion = useCallback(
    (piece: PromotionPiece) => {
      const prev = latest.current ?? initial;
      const next = promoteReducer(prev, piece);
      if (next === prev) return;
      const mem = memory.current ?? createChessMemory();
      let memoryNext = mem;
      if (next.game.history.length > prev.game.history.length) {
        const last = next.game.history[next.game.history.length - 1].move;
        const analysis = analyzeChessMove(prev.game, last, next.game, mem);
        emitAll(analysis.signals);
        memoryNext = analysis.memory;
      }
      commit(prev, next, memoryNext);
    },
    [initial, emitAll, commit],
  );

  // Cancelar una promoción no emite señales.
  const cancelPromotion = useCallback(() => {
    const prev = latest.current ?? initial;
    commit(prev, cancelPromotionReducer(prev), memory.current ?? createChessMemory());
  }, [initial, commit]);

  const reset = useCallback(() => {
    startSession();
    commit(latest.current ?? initial, createChessUi(), createChessMemory());
  }, [initial, startSession, commit]);

  return {
    game,
    selected,
    pendingPromotion,
    status,
    ended: status.kind !== "playing",
    targets,
    checkSquare,
    lastMove,
    tapSquare,
    choosePromotion,
    cancelPromotion,
    reset,
    signals: signalsApi.signals,
  };
}
