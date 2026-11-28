import type { MoveSignalInput } from "../../types/moveSignals.ts";
import type { TetrisState, TetrisVia } from "../../types/tetris.ts";
import { COLS, ROWS, ghostRow } from "./tetris.ts";

/** Altura del montón desde la cual hay riesgo (ROWS - 4 filas de aparición). */
export const RISK_HEIGHT = 16;

/**
 * Recibe el tablero (sin la pieza activa) y devuelve la altura de cada
 * columna: `ROWS - r`, con `r` la fila de la celda ocupada más alta, o 0 si la
 * columna está vacía. Se usa para medir el montón.
 */
export function columnHeights(board: TetrisState["board"]): number[] {
  const heights: number[] = [];
  for (let c = 0; c < COLS; c++) {
    let height = 0;
    for (let r = 0; r < ROWS; r++) {
      if (board[r * COLS + c] !== null) {
        height = ROWS - r;
        break;
      }
    }
    heights.push(height);
  }
  return heights;
}

/**
 * Recibe el tablero y devuelve la mayor altura de columna (0 si está vacío).
 * Se usa para detectar subidas y bajadas del montón y el riesgo.
 */
export function stackHeight(board: TetrisState["board"]): number {
  return Math.max(0, ...columnHeights(board));
}

/**
 * Recibe el tablero y devuelve cuántas celdas vacías quedan por debajo de la
 * primera celda ocupada de su columna (huecos cubiertos).
 */
export function countHoles(board: TetrisState["board"]): number {
  let holes = 0;
  for (let c = 0; c < COLS; c++) {
    let covered = false;
    for (let r = 0; r < ROWS; r++) {
      if (board[r * COLS + c] !== null) covered = true;
      else if (covered) holes++;
    }
  }
  return holes;
}

/**
 * Recibe el estado anterior y el siguiente y devuelve true si la acción fijó
 * una pieza (el tablero cambió de referencia). Se usa para no analizar
 * movimientos, rotaciones ni tics que solo bajan la pieza.
 */
export function didLock(prev: TetrisState, next: TetrisState): boolean {
  return prev !== next && prev.board !== next.board;
}

/**
 * Recibe el estado anterior y la vía del fijado; devuelve la señal
 * `hard_drop` con la pieza y las filas recorridas, o null si la vía no es
 * caída rápida. Se usa antes de `piece_locked`.
 */
export function detectHardDrop(prev: TetrisState, via: TetrisVia): MoveSignalInput | null {
  if (via !== "hard_drop") return null;
  return {
    action: "hard_drop",
    outcome: "applied",
    payload: {
      piece: prev.active.kind,
      rows: ghostRow(prev) - prev.active.row,
    },
  };
}

/**
 * Recibe el estado anterior, el siguiente y la vía; devuelve la señal
 * `piece_locked` con la pieza, vía, rotación, columna, fila final y si la
 * partida terminó. Se usa en cada pieza fijada.
 */
export function describeLock(
  prev: TetrisState,
  next: TetrisState,
  via: TetrisVia,
): MoveSignalInput {
  return {
    action: "piece_locked",
    outcome: "applied",
    payload: {
      piece: prev.active.kind,
      via,
      rotation: prev.active.rotation,
      col: prev.active.col,
      row: via === "hard_drop" ? ghostRow(prev) : prev.active.row,
      game_over: next.status === "over",
    },
  };
}

/**
 * Recibe el estado anterior y el siguiente; devuelve la señal `lines_cleared`
 * (cantidad, si fueron varias, total de líneas y nivel con que se puntuó) o
 * null si no se limpió ninguna línea.
 */
export function detectLinesCleared(
  prev: TetrisState,
  next: TetrisState,
): MoveSignalInput | null {
  const cleared = next.lines - prev.lines;
  if (cleared <= 0) return null;
  return {
    action: "lines_cleared",
    outcome: "applied",
    payload: {
      count: cleared,
      multiple: cleared > 1,
      lines_total: next.lines,
      level: prev.level,
    },
  };
}

/**
 * Recibe el estado anterior y el siguiente; devuelve la señal `holes_created`
 * (huecos añadidos y total) o null si los huecos no aumentaron.
 */
export function detectHolesCreated(
  prev: TetrisState,
  next: TetrisState,
): MoveSignalInput | null {
  const before = countHoles(prev.board);
  const after = countHoles(next.board);
  if (after <= before) return null;
  return {
    action: "holes_created",
    outcome: "applied",
    payload: { count: after - before, total: after },
  };
}

/**
 * Recibe el estado anterior y el siguiente; devuelve `height_increased` o
 * `height_decreased` con la altura antes, después y el riesgo (después >= 16),
 * o null si la altura del montón no cambió.
 */
export function detectHeightChange(
  prev: TetrisState,
  next: TetrisState,
): MoveSignalInput | null {
  const before = stackHeight(prev.board);
  const after = stackHeight(next.board);
  if (after === before) return null;
  return {
    action: after > before ? "height_increased" : "height_decreased",
    outcome: "applied",
    payload: { before, after, risk: after >= RISK_HEIGHT },
  };
}

/**
 * Recibe el estado anterior, el siguiente y la vía de la acción; devuelve las
 * señales de la jugada en orden (`hard_drop`, `piece_locked`, `lines_cleared`,
 * `holes_created`, `height_*`) o [] si no se fijó una pieza. Es lo que invoca
 * el hook tras cada acción.
 */
export function analyzeTetrisAction(
  prev: TetrisState,
  next: TetrisState,
  via: TetrisVia,
): MoveSignalInput[] {
  if (!didLock(prev, next)) return [];
  const candidates: (MoveSignalInput | null)[] = [
    detectHardDrop(prev, via),
    describeLock(prev, next, via),
    detectLinesCleared(prev, next),
    detectHolesCreated(prev, next),
    detectHeightChange(prev, next),
  ];
  return candidates.filter((signal): signal is MoveSignalInput => signal !== null);
}
