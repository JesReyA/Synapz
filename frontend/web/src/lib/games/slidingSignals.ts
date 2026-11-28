import type { MoveSignalInput } from "../../types/moveSignals.ts";
import type {
  SlideBoard,
  SlideDirection,
  SlideLine,
  SlideMoveInfo,
  SlideSignalMemory,
} from "../../types/slidingPuzzle.ts";

/** Lado del tablero. Se repite aquí para no depender del motor del juego. */
const SIDE = 4;
const SIZE = SIDE * SIDE;

/**
 * Orden clásico de resolución: fila 1, columna 1, fila 2, columna 2, etc.
 * (índices desde 0). Una línea es "clave" si ella y todas las anteriores
 * de esta lista están completas.
 */
const CLASSIC_ORDER: readonly SlideLine[] = [
  { kind: "row", index: 0 },
  { kind: "col", index: 0 },
  { kind: "row", index: 1 },
  { kind: "col", index: 1 },
  { kind: "row", index: 2 },
  { kind: "col", index: 2 },
  { kind: "row", index: 3 },
  { kind: "col", index: 3 },
];

export function createSlideMemory(): SlideSignalMemory {
  return { lastMove: null };
}

/** Índice meta de una ficha: la ficha N (1..15) va en el índice N - 1. */
export function goalIndexOf(tile: number): number {
  return tile - 1;
}

/**
 * Distancia Manhattan de una ficha en `index` a su casilla meta.
 * El hueco (0) no cuenta: su distancia es 0.
 */
export function manhattanDistance(index: number, tile: number): number {
  if (tile === 0) return 0;
  const goal = goalIndexOf(tile);
  return (
    Math.abs(Math.floor(index / SIDE) - Math.floor(goal / SIDE)) +
    Math.abs((index % SIDE) - (goal % SIDE))
  );
}

/** Suma de las distancias Manhattan de todas las fichas. */
export function boardDistance(board: SlideBoard): number {
  let total = 0;
  for (let i = 0; i < board.length; i++) {
    total += manhattanDistance(i, board[i] as number);
  }
  return total;
}

/**
 * Deduce el movimiento entre dos tableros. El hueco pasó de `h0` a `h1`, así
 * que la ficha movida es `before[h1]` y fue de `h1` a `h0`.
 * Devuelve null si los tableros no difieren exactamente por un movimiento
 * del hueco a una casilla vecina (iguales, tamaño distinto, saltos, etc.).
 */
export function diffMove(before: SlideBoard, after: SlideBoard): SlideMoveInfo | null {
  if (before.length !== SIZE || after.length !== SIZE) return null;
  const h0 = before.indexOf(0);
  const h1 = after.indexOf(0);
  if (h0 < 0 || h1 < 0 || h0 === h1) return null;

  // El hueco solo puede pasar a una casilla vecina; el módulo evita
  // confundir el final de una fila con el inicio de la siguiente.
  const delta = Math.abs(h1 - h0);
  const sameRow = Math.floor(h0 / SIDE) === Math.floor(h1 / SIDE);
  if (!((delta === 1 && sameRow) || delta === SIDE)) return null;

  const tile = before[h1] as number;
  for (let i = 0; i < SIZE; i++) {
    if (i === h0 || i === h1) continue;
    if (before[i] !== after[i]) return null;
  }
  if (after[h0] !== tile) return null;
  return { tile, from: h1, to: h0 };
}

/** Dirección en la que se movió la ficha, según `to - from`. */
export function directionOf(move: SlideMoveInfo): SlideDirection {
  const delta = move.to - move.from;
  if (delta === -SIDE) return "up";
  if (delta === SIDE) return "down";
  if (delta === -1) return "left";
  return "right";
}

/** Retroceso inmediato: la misma ficha vuelve a la casilla de la que salió. */
export function isBacktrack(
  previous: SlideMoveInfo | null,
  current: SlideMoveInfo,
): boolean {
  return (
    previous !== null &&
    previous.tile === current.tile &&
    previous.from === current.to &&
    previous.to === current.from
  );
}

/** Ficha que debe haber en la posición `i` en el tablero resuelto. */
function expectedAt(i: number): number {
  return i === SIZE - 1 ? 0 : i + 1;
}

/**
 * Filas y columnas completas, en el orden clásico de resolución.
 * La fila 3 y la columna 3 incluyen el hueco en la posición 15.
 */
export function completedLines(board: SlideBoard): readonly SlideLine[] {
  if (board.length !== SIZE) return [];
  const result: SlideLine[] = [];
  for (const line of CLASSIC_ORDER) {
    let complete = true;
    for (let k = 0; k < SIDE; k++) {
      const pos = line.kind === "row" ? line.index * SIDE + k : k * SIDE + line.index;
      if (board[pos] !== expectedAt(pos)) {
        complete = false;
        break;
      }
    }
    if (complete) result.push({ kind: line.kind, index: line.index });
  }
  return result;
}

function sameLine(a: SlideLine, b: SlideLine): boolean {
  return a.kind === b.kind && a.index === b.index;
}

/** Líneas completas en `after` que no lo estaban en `before`. */
export function newlyCompletedLines(
  before: SlideBoard,
  after: SlideBoard,
): readonly SlideLine[] {
  const previous = completedLines(before);
  return completedLines(after).filter(
    (line) => !previous.some((p) => sameLine(p, line)),
  );
}

/**
 * Una línea es clave si ella y todas las anteriores del orden clásico están
 * en `completed`. Una línea fuera del orden clásico nunca es clave.
 */
export function isKeyLine(line: SlideLine, completed: readonly SlideLine[]): boolean {
  const position = CLASSIC_ORDER.findIndex((candidate) => sameLine(candidate, line));
  if (position < 0) return false;
  for (let i = 0; i <= position; i++) {
    const needed = CLASSIC_ORDER[i] as SlideLine;
    if (!completed.some((c) => sameLine(c, needed))) return false;
  }
  return true;
}

/**
 * Analiza un movimiento válido. Orden de las señales: `tile_moved`,
 * `closer_to_goal` o `farther_from_goal`, `backtrack` y una `line_completed`
 * por línea nueva. Si los tableros no difieren por un movimiento, no hay
 * señales y la memoria queda igual.
 */
export function analyzeSlideMove(
  before: SlideBoard,
  after: SlideBoard,
  memory: SlideSignalMemory,
): { signals: MoveSignalInput[]; memory: SlideSignalMemory } {
  const info = diffMove(before, after);
  if (info === null) return { signals: [], memory };

  const totalAfter = boardDistance(after);
  const distanceBefore = manhattanDistance(info.from, info.tile);
  const distanceAfter = manhattanDistance(info.to, info.tile);

  const signals: MoveSignalInput[] = [
    {
      action: "tile_moved",
      outcome: "applied",
      payload: {
        tile: info.tile,
        from: info.from,
        to: info.to,
        direction: directionOf(info),
        board_distance: totalAfter,
      },
    },
    {
      // Una ficha que se mueve una casilla cambia su distancia en exactamente 1,
      // por eso siempre es una de las dos.
      action: distanceAfter < distanceBefore ? "closer_to_goal" : "farther_from_goal",
      outcome: "applied",
      payload: {
        tile: info.tile,
        distance_before: distanceBefore,
        distance_after: distanceAfter,
        board_distance: totalAfter,
      },
    },
  ];

  if (isBacktrack(memory.lastMove, info)) {
    signals.push({
      action: "backtrack",
      outcome: "applied",
      payload: { tile: info.tile },
    });
  }

  const completed = completedLines(after);
  for (const line of newlyCompletedLines(before, after)) {
    signals.push({
      action: "line_completed",
      outcome: "applied",
      payload: {
        line: line.kind,
        index: line.index + 1, // en la señal las líneas cuentan desde 1
        key: isKeyLine(line, completed),
      },
    });
  }

  return { signals, memory: { lastMove: info } };
}

/**
 * Toque o flecha que no mueve nada. El tablero no se usa hoy para decidir el
 * contenido, pero forma parte de la firma del diseño.
 */
export function analyzeSlideBlocked(
  board: SlideBoard,
  via: "tap" | "key",
  target: { tile: number } | { direction: SlideDirection },
): MoveSignalInput {
  void board;
  if ("tile" in target) {
    return {
      action: "move_blocked",
      outcome: "ignored",
      payload: { via, tile: target.tile },
    };
  }
  return {
    action: "move_blocked",
    outcome: "ignored",
    payload: { via, direction: target.direction },
  };
}
