export type MemoryDifficulty = "facil" | "medio" | "dificil";

export interface MemoryCard {
  /** Posición original de la carta en la baraja mezclada (única). */
  id: number;
  /** Símbolo de 0 a SYMBOL_COUNT - 1. Cada símbolo aparece dos veces. */
  symbol: number;
  faceUp: boolean;
  /** Pareja encontrada. Estas cartas se quedan boca arriba. */
  matched: boolean;
}

export type MemoryStatus = "playing" | "won";

export interface MemoryState {
  /** Cartas en orden de filas: índice = fila * cols + columna. */
  cards: readonly MemoryCard[];
  /** Índice de la primera carta volteada del intento actual. */
  firstPick: number | null;
  /** No es nulo mientras se espera para ocultar el par fallido. */
  secondPick: number | null;
  attempts: number;
  pairsFound: number;
  totalPairs: number;
  status: MemoryStatus;
}

/** Memoria inmutable de las señales del Memorama: qué cartas se vieron y el primer volteo en curso. */
export interface MemoryRecall {
  /** Índices (sin repetir) de las cartas ya volteadas en turnos anteriores o en el primer volteo del turno actual. */
  seen: readonly number[];
  /** Primer volteo del turno en curso. Es nulo entre turnos. */
  pendingFirst: { index: number; seenBefore: boolean } | null;
}

/** Descripción de un turno completo (dos volteos) del Memorama. */
export interface MemoryTurn {
  firstIndex: number;
  secondIndex: number;
  symbol: number;
  matched: boolean;
  /** La primera carta ya se había visto en un turno anterior. */
  firstSeenBefore: boolean;
  /** La segunda carta ya se había visto en un turno anterior. */
  secondSeenBefore: boolean;
  /** La gemela de la primera carta ya se había visto antes del segundo volteo. */
  knownPair: boolean;
}
