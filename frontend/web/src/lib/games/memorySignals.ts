import type { MemoryCard, MemoryRecall, MemoryState, MemoryTurn } from "../../types/memory.ts";
import type { MoveSignalInput } from "../../types/moveSignals.ts";

/** Analizadores puros de señales del Memorama. Solo describen qué pasó: no puntúan ni califican. */

/**
 * No recibe nada. Devuelve una memoria vacía (sin cartas vistas ni primer volteo pendiente).
 * Se usa al empezar una partida o cambiar de nivel.
 */
export function createRecall(): MemoryRecall {
  return { seen: [], pendingFirst: null };
}

/**
 * Recibe la memoria y el índice de una carta. Devuelve true si esa carta ya se volteó antes.
 * Se usa para saber si un volteo repite una ubicación conocida.
 */
export function wasSeen(recall: MemoryRecall, index: number): boolean {
  return recall.seen.includes(index);
}

/**
 * Recibe las cartas y el índice de una carta. Devuelve el índice de la otra carta con el mismo
 * símbolo, o -1 si el índice no es válido o no hay gemela. Se usa para saber si el sitio de la
 * pareja ya era conocido.
 */
export function twinOf(cards: readonly MemoryCard[], index: number): number {
  const card = cards[index];
  if (card === undefined) return -1;
  for (let i = 0; i < cards.length; i++) {
    const other = cards[i] as MemoryCard;
    if (i !== index && other.symbol === card.symbol) return i;
  }
  return -1;
}

/** Devuelve una memoria nueva con `index` añadido a `seen` (sin repetirlo). */
function withSeen(seen: readonly number[], index: number): readonly number[] {
  return seen.includes(index) ? seen : [...seen, index];
}

/**
 * Recibe el estado antes y después de voltear la carta `index` y la memoria anterior. Devuelve
 * la descripción del turno, o null si el motor ignoró el volteo (`prev === next`) o fue el
 * primer volteo del turno. Se usa al voltear la segunda carta, antes de actualizar la memoria.
 */
export function describeTurn(
  prev: MemoryState,
  next: MemoryState,
  index: number,
  recall: MemoryRecall,
): MemoryTurn | null {
  if (prev === next || prev.firstPick === null) return null;
  const second = next.cards[index];
  if (second === undefined) return null;
  const firstIndex = prev.firstPick;
  return {
    firstIndex,
    secondIndex: index,
    symbol: second.symbol,
    matched: second.matched,
    firstSeenBefore: recall.pendingFirst?.seenBefore ?? false,
    secondSeenBefore: wasSeen(recall, index),
    knownPair: wasSeen(recall, twinOf(prev.cards, firstIndex)),
  };
}

/**
 * Recibe la descripción del turno y el estado siguiente. Devuelve `pair_found` si el turno formó
 * una pareja, o null. Se usa al voltear la segunda carta.
 */
export function detectPairFound(turn: MemoryTurn, next: MemoryState): MoveSignalInput | null {
  if (!turn.matched) return null;
  return {
    action: "pair_found",
    outcome: "applied",
    payload: { symbol: turn.symbol, attempts: next.attempts, pairs: next.pairsFound },
  };
}

/**
 * Recibe la descripción del turno. Devuelve `pair_recalled` si se formó una pareja con una
 * segunda carta que ya se había visto, o null. Se usa al voltear la segunda carta.
 */
export function detectPairRecalled(turn: MemoryTurn): MoveSignalInput | null {
  if (!turn.matched || !turn.secondSeenBefore) return null;
  return {
    action: "pair_recalled",
    outcome: "applied",
    payload: { symbol: turn.symbol, first_seen_before: turn.firstSeenBefore },
  };
}

/**
 * Recibe la descripción del turno y el estado siguiente. Si el turno falló, devuelve
 * `miss_new_cards` (ninguna carta se había visto) o `miss_repeated_card` (alguna sí); si fue
 * pareja, devuelve null. Se usa al voltear la segunda carta.
 */
export function detectMiss(turn: MemoryTurn, next: MemoryState): MoveSignalInput | null {
  if (turn.matched) return null;
  if (!turn.firstSeenBefore && !turn.secondSeenBefore) {
    return {
      action: "miss_new_cards",
      outcome: "applied",
      payload: { attempts: next.attempts },
    };
  }
  return {
    action: "miss_repeated_card",
    outcome: "applied",
    payload: {
      seen: (turn.firstSeenBefore ? 1 : 0) + (turn.secondSeenBefore ? 1 : 0),
      known_pair: turn.knownPair,
      attempts: next.attempts,
    },
  };
}

/**
 * Recibe el estado antes y después de voltear la carta `index` y la memoria anterior. Devuelve
 * las señales del turno y la memoria nueva. Primer volteo: sin señales, anota la carta. Segundo
 * volteo: `pair_found` y `pair_recalled`, o una sola señal de fallo. Si el motor ignoró el
 * volteo (`prev === next`) devuelve `[]` y la misma memoria. Es lo que invoca el hook.
 */
export function analyzeMemoryFlip(
  prev: MemoryState,
  next: MemoryState,
  index: number,
  recall: MemoryRecall,
): { signals: MoveSignalInput[]; recall: MemoryRecall } {
  if (prev === next) return { signals: [], recall };

  if (prev.firstPick === null) {
    return {
      signals: [],
      recall: {
        seen: withSeen(recall.seen, index),
        pendingFirst: { index, seenBefore: wasSeen(recall, index) },
      },
    };
  }

  const turn = describeTurn(prev, next, index, recall);
  const nextRecall: MemoryRecall = { seen: withSeen(recall.seen, index), pendingFirst: null };
  if (turn === null) return { signals: [], recall: nextRecall };

  const signals: MoveSignalInput[] = [];
  for (const signal of [
    detectPairFound(turn, next),
    detectPairRecalled(turn),
    detectMiss(turn, next),
  ]) {
    if (signal !== null) signals.push(signal);
  }
  return { signals, recall: nextRecall };
}
