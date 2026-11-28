import type {
  MineActionKind,
  MineCell,
  MineDeduction,
  MineState,
} from "../../types/minesweeper.ts";
import type { MoveSignalInput } from "../../types/moveSignals.ts";
import { neighbors } from "./minesweeper.ts";

/** Analizadores puros de señales del Buscaminas. Solo describen qué pasó: no puntúan ni califican. */

/** Solo se comparan restricciones cuyos centros están a esta distancia de Chebyshev o menos. */
const COMPARE_RADIUS = 2;

/** Restricción de un número revelado: `total` minas entre las casillas ocultas `cells`. */
interface Constraint {
  center: number;
  cells: readonly number[];
  total: number;
}

/** Restricción ya reducida con lo conocido: `mines` minas entre `cells` (todas desconocidas). */
interface Reduced {
  cells: readonly number[];
  set: ReadonlySet<number>;
  mines: number;
}

/**
 * Casillas que se pueden deducir con certeza a partir de los números ya
 * revelados. Reglas repetidas hasta el punto fijo: casilla cumplida (el resto
 * de sus vecinas ocultas son seguras), casilla saturada (todas son minas) y
 * subconjunto (si las ocultas de A están dentro de las de B, la diferencia
 * tiene `númeroB - númeroA` minas).
 *
 * Decisiones:
 * - Solo mira `revealed`, `adjacent` y `flagged`; nunca `mine`. Una bandera no
 *   es información (puede ser errónea): la casilla con bandera sigue oculta.
 * - Solo trabaja con la partida en curso. En "ready" `adjacent` vale 0 en todas
 *   las casillas (aún no hay minas) y en "lost" la mina revelada falsearía los
 *   conteos de sus vecinas; en "won" no queda nada por deducir.
 * - Una restricción contradictoria (no cabe en sus casillas ocultas) se ignora.
 */
export function deduceCells(state: MineState): MineDeduction {
  const safe = new Set<number>();
  const mines = new Set<number>();
  if (state.status !== "playing") return { safe, mines };

  const { cols, rows } = state;
  const constraints: Constraint[] = [];
  const byCenter = new Map<number, number>();
  for (let i = 0; i < state.cells.length; i++) {
    const cell = state.cells[i] as MineCell;
    // Una casilla revelada con 0 no aporta restricciones útiles: sus vecinas ya están reveladas.
    if (!cell.revealed || cell.adjacent <= 0) continue;
    const hidden = neighbors(state, i).filter((n) => !(state.cells[n] as MineCell).revealed);
    if (hidden.length === 0) continue;
    byCenter.set(i, constraints.length);
    constraints.push({ center: i, cells: hidden, total: cell.adjacent });
  }

  // Restricciones cercanas de cada una (centros a distancia de Chebyshev <= 2).
  const near: number[][] = constraints.map((c) => {
    const row = Math.floor(c.center / cols);
    const col = c.center % cols;
    const list: number[] = [];
    for (let dr = -COMPARE_RADIUS; dr <= COMPARE_RADIUS; dr++) {
      for (let dc = -COMPARE_RADIUS; dc <= COMPARE_RADIUS; dc++) {
        if (dr === 0 && dc === 0) continue;
        const r = row + dr;
        const cc = col + dc;
        if (r < 0 || r >= rows || cc < 0 || cc >= cols) continue;
        const found = byCenter.get(r * cols + cc);
        if (found !== undefined) list.push(found);
      }
    }
    return list;
  });

  const mark = (target: Set<number>, cells: Iterable<number>): boolean => {
    let added = false;
    for (const cell of cells) {
      if (!target.has(cell)) {
        target.add(cell);
        added = true;
      }
    }
    return added;
  };

  let changed = true;
  while (changed) {
    changed = false;

    // Reduce cada restricción con lo que ya se sabe y aplica cumplida/saturada.
    const reduced: (Reduced | null)[] = constraints.map((c) => {
      const unknown: number[] = [];
      let known = 0;
      for (const n of c.cells) {
        if (mines.has(n)) known++;
        else if (!safe.has(n)) unknown.push(n);
      }
      const left = c.total - known;
      if (unknown.length === 0 || left < 0 || left > unknown.length) return null;
      if (left === 0) {
        if (mark(safe, unknown)) changed = true;
        return null;
      }
      if (left === unknown.length) {
        if (mark(mines, unknown)) changed = true;
        return null;
      }
      return { cells: unknown, set: new Set(unknown), mines: left };
    });

    // Subconjunto: A dentro de B, la diferencia B - A tiene mines(B) - mines(A) minas.
    for (let i = 0; i < reduced.length; i++) {
      const a = reduced[i];
      if (a === null || a === undefined) continue;
      for (const j of near[i] as number[]) {
        const b = reduced[j];
        if (b === null || b === undefined || b.cells.length <= a.cells.length) continue;
        if (!a.cells.every((n) => b.set.has(n))) continue;
        const diff = b.cells.filter((n) => !a.set.has(n));
        const inDiff = b.mines - a.mines;
        if (inDiff < 0 || inDiff > diff.length) continue;
        if (inDiff === 0) {
          if (mark(safe, diff)) changed = true;
        } else if (inDiff === diff.length) {
          if (mark(mines, diff)) changed = true;
        }
      }
    }
  }

  return { safe, mines };
}

/** Fila y columna de una casilla, contadas desde 1. */
export function positionOf(
  state: Pick<MineState, "cols">,
  index: number,
): { row: number; col: number } {
  return { row: Math.floor(index / state.cols) + 1, col: (index % state.cols) + 1 };
}

/** Señal base de una revelación: `mine_hit` si la casilla explotó, si no `safe_reveal`. */
export function describeReveal(prev: MineState, next: MineState, index: number): MoveSignalInput {
  const { row, col } = positionOf(next, index);
  if (next.explodedIndex === index) {
    return { action: "mine_hit", outcome: "applied", payload: { row, col } };
  }
  return {
    action: "safe_reveal",
    outcome: "applied",
    payload: {
      row,
      col,
      adjacent: (next.cells[index] as MineCell).adjacent,
      revealed: next.revealedCount - prev.revealedCount,
    },
  };
}

/** `zone_expanded` si una casilla de 0 minas vecinas reveló más casillas que ella sola. */
export function detectZoneExpansion(
  prev: MineState,
  next: MineState,
  index: number,
): MoveSignalInput | null {
  const cell = next.cells[index] as MineCell;
  if (cell.mine || cell.adjacent !== 0 || next.explodedIndex === index) return null;
  const cells = next.revealedCount - prev.revealedCount;
  if (cells <= 1) return null;
  const { row, col } = positionOf(next, index);
  return { action: "zone_expanded", outcome: "applied", payload: { row, col, cells } };
}

/**
 * Bandera puesta: `flag_correct` o `flag_wrong` según la mina real. No toma
 * `prev`: un `toggleFlag` no cambia `status`, así que `next.status === "ready"`
 * equivale a que las minas aún no están colocadas. Devuelve null en ese caso
 * y cuando la bandera se quitó.
 */
export function describeFlag(next: MineState, index: number): MoveSignalInput | null {
  if (next.status === "ready") return null;
  const cell = next.cells[index] as MineCell;
  if (!cell.flagged) return null;
  const { row, col } = positionOf(next, index);
  return {
    action: cell.mine ? "flag_correct" : "flag_wrong",
    outcome: "applied",
    payload: { row, col },
  };
}

/**
 * `guess_move` si la jugada no se podía deducir con certeza de los números
 * revelados antes de ella. No es adivinanza: la primera revelación (sin
 * información previa), revelar una casilla deducida como segura, marcar una
 * deducida como mina, ni quitar una bandera.
 */
export function detectGuess(
  prev: MineState,
  next: MineState,
  index: number,
  kind: MineActionKind,
): MoveSignalInput | null {
  if (prev.status === "ready") return null;
  const cell = next.cells[index] as MineCell;
  const { row, col } = positionOf(next, index);
  if (kind === "flag") {
    if (!cell.flagged) return null;
    if (deduceCells(prev).mines.has(index)) return null;
    return {
      action: "guess_move",
      outcome: "applied",
      payload: { kind, row, col, lucky: cell.mine },
    };
  }
  if (deduceCells(prev).safe.has(index)) return null;
  return {
    action: "guess_move",
    outcome: "applied",
    payload: { kind, row, col, lucky: !cell.mine },
  };
}

/**
 * Compuesto que invoca el hook. Orden: señal base, `zone_expanded`, `guess_move`.
 * Devuelve [] si el motor ignoró la acción (misma referencia) o si se quitó
 * una bandera o se puso antes de la primera revelación.
 */
export function analyzeMineAction(
  prev: MineState,
  next: MineState,
  index: number,
  kind: MineActionKind,
): MoveSignalInput[] {
  if (prev === next) return [];
  const signals: MoveSignalInput[] = [];
  if (kind === "reveal") {
    signals.push(describeReveal(prev, next, index));
    const zone = detectZoneExpansion(prev, next, index);
    if (zone !== null) signals.push(zone);
  } else {
    const flag = describeFlag(next, index);
    if (flag === null) return [];
    signals.push(flag);
  }
  const guess = detectGuess(prev, next, index, kind);
  if (guess !== null) signals.push(guess);
  return signals;
}
