/** Tablero del Juego del 15: 16 valores en orden de filas; 0 es el hueco. */
export type SlideBoard = readonly number[];

/** Dirección en la que se desplaza la ficha al moverse hacia el hueco. */
export type SlideDirection = "up" | "down" | "left" | "right";

/** Movimiento de una ficha. `from` y `to` son índices 0..15 del tablero. */
export interface SlideMoveInfo {
  tile: number;
  from: number;
  to: number;
}

/** Fila o columna del tablero. `index` cuenta desde 0. */
export interface SlideLine {
  kind: "row" | "col";
  index: number;
}

/** Memoria mínima entre jugadas para detectar el retroceso inmediato. */
export interface SlideSignalMemory {
  lastMove: SlideMoveInfo | null;
}
