import type {
  ChessAttempt,
  ChessSignalMemory,
  ChessState,
  Color,
  IllegalReason,
  Move,
  Piece,
  PieceType,
  Square,
} from "../../types/chess.ts";
import type { MoveSignalInput } from "../../types/moveSignals.ts";
import {
  isAttacked,
  isInCheck,
  legalMoves,
  pseudoLegalMovesFrom,
  squareName,
  statusOf,
} from "./chess.ts";

/** Analizadores puros de señales del ajedrez. Solo describen qué pasó: no puntúan ni califican. */

/** Cuántos errores recientes se recuerdan para detectar repeticiones. */
export const ERROR_WINDOW = 12;

/** Importancia solo para elegir qué pieza informar: q > r > b = n > p. */
const PIECE_IMPORTANCE: Readonly<Record<PieceType, number>> = {
  q: 4, r: 3, b: 2, n: 2, p: 1, k: 0,
};

const opposite = (color: Color): Color => (color === "w" ? "b" : "w");
const colOf = (sq: Square): number => sq & 7;

export function createChessMemory(): ChessSignalMemory {
  return { recentErrors: [] };
}

/** Tipo de la pieza en la casilla, o null si está vacía o fuera del tablero. */
function typeAt(state: ChessState, sq: Square): PieceType | null {
  const piece: Piece | null | undefined = state.board[sq];
  return piece === null || piece === undefined ? null : piece.type;
}

/** Último registro del historial, o null si no hay jugadas. */
function lastRecord(state: ChessState): ChessState["history"][number] | null {
  return state.history.length > 0 ? state.history[state.history.length - 1] : null;
}

export function describeLegalMove(
  before: ChessState,
  move: Move,
  after: ChessState,
): MoveSignalInput {
  const record = lastRecord(after);
  return {
    action: "legal_move",
    outcome: "applied",
    payload: {
      piece: typeAt(before, move.from),
      from: squareName(move.from),
      to: squareName(move.to),
      san: record === null ? null : record.san,
      ply: after.history.length,
    },
  };
}

export function detectCapture(
  before: ChessState,
  move: Move,
  after: ChessState,
): MoveSignalInput | null {
  const record = lastRecord(after);
  if (record === null || record.captured === null) return null;
  const mover = typeAt(before, move.from);
  // Captura al paso: el peón va en diagonal a una casilla vacía que era la casilla `enPassant`.
  const enPassant =
    mover === "p" &&
    before.enPassant === move.to &&
    colOf(move.from) !== colOf(move.to) &&
    typeAt(before, move.to) === null;
  return {
    action: "capture",
    payload: {
      captured: record.captured,
      by: mover,
      square: squareName(move.to),
      en_passant: enPassant,
    },
  };
}

/**
 * Jaque dado. Usa solo `after`: el rival es quien tiene el turno. `piece` es la pieza que se
 * movió (un peón que promociona cuenta como "p", igual que en `legal_move`).
 */
export function detectCheckGiven(after: ChessState): MoveSignalInput | null {
  if (!isInCheck(after, after.turn)) return null;
  const record = lastRecord(after);
  let piece: PieceType | null = null;
  if (record !== null) {
    piece = record.move.promotion !== undefined ? "p" : typeAt(after, record.move.to);
  }
  return {
    action: "check_given",
    payload: { piece, mate: statusOf(after).kind === "checkmate" },
  };
}

/** Salir de un jaque. Todo movimiento legal desde un jaque lo supera. */
export function detectCheckEscaped(before: ChessState, move: Move): MoveSignalInput | null {
  if (!isInCheck(before, before.turn)) return null;
  const piece = typeAt(before, move.from);
  return {
    action: "check_escaped",
    payload: { piece, by_king_move: piece === "k" },
  };
}

/**
 * Piezas de `color` (sin el rey) atacadas por el rival y sin defensa, en orden de casilla.
 * `isAttacked` no mira lo que hay en la casilla consultada, así que preguntar por `color`
 * equivale a "alguna pieza propia la defiende" (ataque directo, sin considerar clavadas).
 */
export function undefendedPieces(state: ChessState, color: Color): readonly Square[] {
  const rival = opposite(color);
  const result: Square[] = [];
  for (let sq = 0; sq < 64; sq++) {
    const piece = state.board[sq];
    if (piece === null || piece === undefined || piece.color !== color || piece.type === "k") {
      continue;
    }
    if (isAttacked(state.board, sq, rival) && !isAttacked(state.board, sq, color)) {
      result.push(sq);
    }
  }
  return result;
}

export function detectUndefended(
  before: ChessState,
  move: Move,
  after: ChessState,
): MoveSignalInput | null {
  const mover = before.turn;
  const movedPiece = typeAt(before, move.from);

  // Casillas de `before` trasladadas a su sitio en `after`. En el enroque también se
  // traslada la torre: sigue siendo la misma pieza y no es una pieza nueva sin defensa.
  const shift = new Map<Square, Square>([[move.from, move.to]]);
  if (movedPiece === "k" && Math.abs(colOf(move.to) - colOf(move.from)) === 2) {
    const short = colOf(move.to) > colOf(move.from);
    shift.set(short ? move.from + 3 : move.from - 4, short ? move.from + 1 : move.from - 1);
  }
  const previous = new Set<Square>(
    undefendedPieces(before, mover).map((sq) => shift.get(sq) ?? sq),
  );

  const fresh = undefendedPieces(after, mover).filter((sq) => !previous.has(sq));
  if (fresh.length === 0) return null;

  // Se informa de la de mayor importancia; a igualdad, la primera por casilla (fresh ya va ordenada).
  let chosen = fresh[0];
  for (const sq of fresh) {
    const a = typeAt(after, sq);
    const b = typeAt(after, chosen);
    if (a !== null && b !== null && PIECE_IMPORTANCE[a] > PIECE_IMPORTANCE[b]) chosen = sq;
  }
  return {
    action: "piece_left_undefended",
    payload: {
      piece: typeAt(after, chosen),
      square: squareName(chosen),
      count: fresh.length,
      moved: chosen === move.to,
    },
  };
}

/**
 * Intento ilegal: hay una pieza propia seleccionada, la partida sigue y el toque no es un
 * destino legal, ni la misma casilla, ni otra pieza propia (eso solo cambia la selección).
 */
export function illegalAttemptOf(
  game: ChessState,
  selected: Square | null,
  sq: Square,
): ChessAttempt | null {
  if (selected === null || sq === selected) return null;
  const mine = game.board[selected];
  if (mine === null || mine === undefined || mine.color !== game.turn) return null;
  const target = game.board[sq];
  if (target !== null && target !== undefined && target.color === game.turn) return null;
  if (statusOf(game).kind !== "playing") return null;
  if (legalMoves(game, selected).some((m) => m.to === sq)) return null;
  return { from: selected, to: sq };
}

export function classifyIllegal(game: ChessState, attempt: ChessAttempt): IllegalReason {
  if (isInCheck(game, game.turn)) return "still_in_check";
  // Válido para la pieza pero ilegal: solo puede ser porque deja al rey propio en jaque.
  if (pseudoLegalMovesFrom(game, attempt.from).some((m) => m.to === attempt.to)) {
    return "king_exposed";
  }
  return "not_a_legal_move";
}

export function describeIllegalAttempt(game: ChessState, attempt: ChessAttempt): MoveSignalInput {
  return {
    action: "illegal_attempt",
    outcome: "invalid",
    payload: {
      piece: typeAt(game, attempt.from),
      from: squareName(attempt.from),
      to: squareName(attempt.to),
      reason: classifyIllegal(game, attempt),
    },
  };
}

/** Clave del error de una señal, o null si la señal no es un error. */
export function errorKeyOf(input: MoveSignalInput): string | null {
  const payload = input.payload;
  if (payload === undefined) return null;
  const piece = payload["piece"];
  if (typeof piece !== "string") return null;
  if (input.action === "illegal_attempt") {
    const reason = payload["reason"];
    return typeof reason === "string" ? `illegal:${reason}:${piece}` : null;
  }
  if (input.action === "piece_left_undefended") return `hanging:${piece}`;
  return null;
}

/** Repetición: la clave ya está en la ventana. `times` cuenta también el error actual. */
export function detectRepeatedError(
  memory: ChessSignalMemory,
  key: string,
): { times: number } | null {
  const seen = memory.recentErrors.slice(-ERROR_WINDOW).filter((k) => k === key).length;
  return seen >= 1 ? { times: seen + 1 } : null;
}

export function rememberError(memory: ChessSignalMemory, key: string): ChessSignalMemory {
  return { recentErrors: [...memory.recentErrors, key].slice(-ERROR_WINDOW) };
}

/** Añade `repeated_error` (si corresponde) tras la señal de error y recuerda la clave. */
function withRepetition(
  signals: MoveSignalInput[],
  errorSignal: MoveSignalInput | null,
  outcome: string,
  memory: ChessSignalMemory,
): { signals: MoveSignalInput[]; memory: ChessSignalMemory } {
  if (errorSignal === null) return { signals, memory };
  const key = errorKeyOf(errorSignal);
  if (key === null) return { signals, memory };
  const repeated = detectRepeatedError(memory, key);
  if (repeated !== null) {
    signals.push({
      action: "repeated_error",
      outcome,
      payload: { pattern: key, times: repeated.times },
    });
  }
  return { signals, memory: rememberError(memory, key) };
}

/**
 * Orden: legal_move, capture, check_given, check_escaped, piece_left_undefended, repeated_error.
 * Las derivadas heredan el `outcome` de la señal base.
 */
export function analyzeChessMove(
  before: ChessState,
  move: Move,
  after: ChessState,
  memory: ChessSignalMemory,
): { signals: MoveSignalInput[]; memory: ChessSignalMemory } {
  const base = describeLegalMove(before, move, after);
  const outcome = base.outcome ?? "applied";
  const undefended = detectUndefended(before, move, after);
  const derived = [
    detectCapture(before, move, after),
    detectCheckGiven(after),
    detectCheckEscaped(before, move),
    undefended,
  ];
  const signals: MoveSignalInput[] = [base];
  for (const signal of derived) {
    if (signal !== null) signals.push({ ...signal, outcome });
  }
  return withRepetition(signals, undefended, outcome, memory);
}

export function analyzeChessAttempt(
  game: ChessState,
  attempt: ChessAttempt,
  memory: ChessSignalMemory,
): { signals: MoveSignalInput[]; memory: ChessSignalMemory } {
  const base = describeIllegalAttempt(game, attempt);
  return withRepetition([base], base, base.outcome ?? "invalid", memory);
}
