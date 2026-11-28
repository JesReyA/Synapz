import type { MoveSignalInput } from "../../types/moveSignals.ts";
import type { Point, TanPlacement, TangramFigure, TangramVia } from "../../types/tangram.ts";
import { BOARD_AREA, matchPieces, polygonOf } from "./tangram.ts";

/** Cambios menores que esto en el error de ajuste no cuentan como mejora ni empeoramiento. */
export const IMPROVEMENT_EPSILON = 0.05;
/** Dos piezas se solapan cuando su área común supera este valor (unidades cuadradas). */
export const OVERLAP_EPSILON = 0.02;

/** Desborde mínimo que se informa; absorbe errores de redondeo del recorte al borde. */
const OUT_OF_BOUNDS_EPSILON = 0.01;
/** Tolerancia para decidir si una pieza cambió de posición, giro o volteo. */
const MOVE_EPSILON = 1e-9;

/** Redondea a 2 decimales. El `+ 0` evita el -0, que el módulo de señales no distingue de 0. */
function round2(value: number): number {
  return Math.round(value * 100) / 100 + 0;
}

/** `Infinity` no es válido en un payload: se informa como `null`. */
function reportable(value: number): number | null {
  return Number.isFinite(value) ? round2(value) : null;
}

/* ---------- Geometría ---------- */

/** Área con signo (fórmula del polígono). Positiva o negativa según el sentido de giro. */
function signedArea(points: readonly Point[]): number {
  let sum = 0;
  for (let i = 0; i < points.length; i++) {
    const p = points[i] as Point;
    const q = points[(i + 1) % points.length] as Point;
    sum += p.x * q.y - q.x * p.y;
  }
  return sum / 2;
}

/** Área (valor absoluto) de un polígono simple. */
export function polygonArea(points: readonly Point[]): number {
  if (points.length < 3) return 0;
  return Math.abs(signedArea(points));
}

/** Copia del polígono con sentido de giro positivo (el signo del área con signo). */
function withPositiveWinding(points: readonly Point[]): Point[] {
  return signedArea(points) < 0 ? [...points].reverse() : [...points];
}

/**
 * Área común de dos polígonos convexos, con recorte de Sutherland-Hodgman: se recorta `a` con cada
 * arista de `b`. Se normaliza el sentido de giro de ambos para que "dentro" signifique lo mismo en
 * todas las aristas, sin importar cómo vengan ordenados los vértices.
 */
export function intersectionArea(a: readonly Point[], b: readonly Point[]): number {
  if (a.length < 3 || b.length < 3) return 0;
  const clip = withPositiveWinding(b);
  let subject = withPositiveWinding(a);
  for (let i = 0; i < clip.length; i++) {
    if (subject.length < 3) return 0;
    const c1 = clip[i] as Point;
    const c2 = clip[(i + 1) % clip.length] as Point;
    const ex = c2.x - c1.x;
    const ey = c2.y - c1.y;
    // Con giro positivo, un punto está dentro si queda a la izquierda (o sobre) la arista.
    const side = (p: Point): number => ex * (p.y - c1.y) - ey * (p.x - c1.x);
    const output: Point[] = [];
    for (let j = 0; j < subject.length; j++) {
      const cur = subject[j] as Point;
      const prev = subject[(j + subject.length - 1) % subject.length] as Point;
      const sCur = side(cur);
      const sPrev = side(prev);
      const curIn = sCur >= 0;
      const prevIn = sPrev >= 0;
      if (curIn !== prevIn) {
        const t = sPrev / (sPrev - sCur);
        output.push({ x: prev.x + (cur.x - prev.x) * t, y: prev.y + (cur.y - prev.y) * t });
      }
      if (curIn) output.push(cur);
    }
    subject = output;
  }
  return polygonArea(subject);
}

/* ---------- Medición ---------- */

/** Mayor, entre los vértices de `from`, de la distancia al vértice más cercano de `to`. */
function directedDistance(from: readonly Point[], to: readonly Point[]): number {
  let worst = 0;
  for (const p of from) {
    let nearest = Infinity;
    // Math.hypot, igual que `matchPieces`, para que la equivalencia con su tolerancia sea exacta.
    for (const q of to) nearest = Math.min(nearest, Math.hypot(p.x - q.x, p.y - q.y));
    worst = Math.max(worst, nearest);
  }
  return worst;
}

/**
 * Distancia de la pieza al hueco compatible (mismo tipo) más cercano de la figura. Es el mayor
 * desvío entre vértices, medido en los dos sentidos, que es la misma comparación que hace
 * `matchPieces`: `fitError <= tolerancia` equivale a que la pieza coincida con ese hueco.
 * Sin huecos del tipo devuelve `Infinity`.
 */
export function fitError(piece: TanPlacement, figure: TangramFigure): number {
  const poly = polygonOf(piece);
  let best = Infinity;
  for (const slot of figure.solution) {
    if (slot.kind !== piece.kind) continue;
    const slotPoly = polygonOf(slot);
    const d = Math.max(directedDistance(poly, slotPoly), directedDistance(slotPoly, poly));
    if (d < best) best = d;
  }
  return best;
}

/** Lo máximo que el polígono de la pieza se pasa de cada lado de `BOARD_AREA` (0 si cabe). */
export function boardOverflow(piece: TanPlacement): number {
  const right = BOARD_AREA.x + BOARD_AREA.width;
  const bottom = BOARD_AREA.y + BOARD_AREA.height;
  let overflow = 0;
  for (const p of polygonOf(piece)) {
    overflow = Math.max(overflow, BOARD_AREA.x - p.x, p.x - right, BOARD_AREA.y - p.y, p.y - bottom);
  }
  return overflow;
}

/** Otras piezas que se solapan con `pieceId` (área común > `OVERLAP_EPSILON`), de mayor a menor área. */
export function overlapsOf(
  pieces: readonly TanPlacement[],
  pieceId: string,
): { id: string; area: number }[] {
  const target = pieces.find((p) => p.id === pieceId);
  if (!target) return [];
  const targetPoly = polygonOf(target);
  const found: { id: string; area: number }[] = [];
  for (const other of pieces) {
    if (other.id === pieceId) continue;
    const area = intersectionArea(targetPoly, polygonOf(other));
    if (area > OVERLAP_EPSILON) found.push({ id: other.id, area });
  }
  // Array.prototype.sort es estable: a igual área se conserva el orden de `pieces`.
  return found.sort((x, y) => y.area - x.area);
}

/* ---------- Detectores ---------- */

export function describeMove(piece: TanPlacement, via: TangramVia): MoveSignalInput {
  return {
    action: "piece_moved",
    outcome: "applied",
    payload: {
      piece: piece.id,
      kind: piece.kind,
      via,
      x: round2(piece.x),
      y: round2(piece.y),
      rotation: piece.rotation,
      flipped: piece.flipped,
    },
  };
}

/** Mejora o empeoramiento del ajuste de la pieza movida. Solo si el cambio supera `IMPROVEMENT_EPSILON`. */
export function detectAlignment(
  before: TanPlacement,
  after: TanPlacement,
  figure: TangramFigure,
): MoveSignalInput | null {
  const errorBefore = fitError(before, figure);
  const errorAfter = fitError(after, figure);
  // Si ambos son Infinity la resta da NaN y ninguna comparación se cumple: no hay señal.
  let action: string;
  if (errorBefore - errorAfter > IMPROVEMENT_EPSILON) action = "alignment_improved";
  else if (errorAfter - errorBefore > IMPROVEMENT_EPSILON) action = "alignment_worsened";
  else return null;
  return {
    action,
    outcome: "applied",
    payload: {
      piece: after.id,
      kind: after.kind,
      error_before: reportable(errorBefore),
      error_after: reportable(errorAfter),
    },
  };
}

/** Solapamiento NUEVO de la pieza con otra: uno que ya existía antes de la acción no se vuelve a señalar. */
export function detectNewOverlap(
  beforeAll: readonly TanPlacement[],
  afterAll: readonly TanPlacement[],
  pieceId: string,
): MoveSignalInput | null {
  const previous = new Set(overlapsOf(beforeAll, pieceId).map((o) => o.id));
  const now = overlapsOf(afterAll, pieceId);
  const largest = now[0];
  if (!largest || !now.some((o) => !previous.has(o.id))) return null;
  return {
    action: "piece_overlap",
    outcome: "applied",
    payload: { piece: pieceId, with: largest.id, area: round2(largest.area), count: now.length },
  };
}

/** `overflow` es el máximo medido en todo el gesto, antes de que el juego ajuste la pieza al tablero. */
export function detectOutOfBounds(
  piece: TanPlacement,
  via: TangramVia,
  overflow: number,
): MoveSignalInput | null {
  if (!(overflow > OUT_OF_BOUNDS_EPSILON)) return null;
  return {
    action: "out_of_bounds",
    outcome: "applied",
    payload: { piece: piece.id, via, overflow: round2(overflow) },
  };
}

/**
 * Una señal por cada pieza que pasa a estar bien colocada. Como las piezas del mismo tipo son
 * intercambiables, se compara por los ids que devuelve `matchPieces` en cada estado. Las señales
 * salen en el orden de `afterAll` para que el resultado sea determinista.
 */
export function detectFixed(
  beforeAll: readonly TanPlacement[],
  afterAll: readonly TanPlacement[],
  figure: TangramFigure,
): MoveSignalInput[] {
  const matchedBefore = matchPieces(beforeAll, figure);
  const matchedAfter = matchPieces(afterAll, figure);
  const complete = matchedAfter.size === figure.solution.length;
  return afterAll
    .filter((p) => matchedAfter.has(p.id) && !matchedBefore.has(p.id))
    .map((p) => ({
      action: "piece_fixed",
      outcome: "applied",
      payload: { piece: p.id, kind: p.kind, matched_count: matchedAfter.size, complete },
    }));
}

function hasChanged(before: TanPlacement, after: TanPlacement): boolean {
  return (
    Math.abs(before.x - after.x) > MOVE_EPSILON ||
    Math.abs(before.y - after.y) > MOVE_EPSILON ||
    Math.abs(before.rotation - after.rotation) > MOVE_EPSILON ||
    before.flipped !== after.flipped
  );
}

/**
 * Analiza una acción sobre una pieza. Orden de las señales: `piece_moved` (solo si la pieza
 * cambió), `alignment_improved` o `alignment_worsened`, `piece_overlap`, `out_of_bounds` y
 * `piece_fixed`. Si `after` no contiene la pieza, no hay señales.
 */
export function analyzeTangramAction(args: {
  figure: TangramFigure;
  beforePiece: TanPlacement;
  after: readonly TanPlacement[];
  via: TangramVia;
  overflow: number;
}): MoveSignalInput[] {
  const { figure, beforePiece, after, via, overflow } = args;
  const afterPiece = after.find((p) => p.id === beforePiece.id);
  if (!afterPiece) return [];
  const beforeAll = after.map((p) => (p.id === beforePiece.id ? beforePiece : p));

  const signals: MoveSignalInput[] = [];
  if (hasChanged(beforePiece, afterPiece)) signals.push(describeMove(afterPiece, via));
  const alignment = detectAlignment(beforePiece, afterPiece, figure);
  if (alignment) signals.push(alignment);
  const overlap = detectNewOverlap(beforeAll, after, afterPiece.id);
  if (overlap) signals.push(overlap);
  const outOfBounds = detectOutOfBounds(afterPiece, via, overflow);
  if (outOfBounds) signals.push(outOfBounds);
  signals.push(...detectFixed(beforeAll, after, figure));
  return signals;
}
