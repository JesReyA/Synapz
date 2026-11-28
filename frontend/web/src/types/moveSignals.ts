import type { GameId } from "./games.ts";

export type SignalOutcome = "applied" | "ignored" | "invalid";
export type SignalPrimitive = string | number | boolean | null;
export type SignalPayload = Readonly<Record<string, SignalPrimitive>>;

export interface MoveSignalInput {
  action: string;
  outcome?: SignalOutcome | string; // por defecto "applied"
  payload?: Readonly<Record<string, unknown>>;
}

export interface SignalSession {
  id: string;
  gameId: GameId;
  startedAtMs: number;
}

export interface MoveSignal {
  id: string;
  gameId: GameId;
  sessionId: string;
  sequence: number; // >= 1, propia de la sesión
  action: string; // normalizada
  outcome: SignalOutcome;
  payload: SignalPayload;
  at: string; // ISO 8601 UTC
  elapsedMs: number; // >= 0
}

export type SignalRejection = "empty_action" | "invalid_outcome";
export type SignalResult<T> =
  | { ok: true; value: T }
  | { ok: false; reason: SignalRejection };

export interface NormalizedSignalInput {
  action: string;
  outcome: SignalOutcome;
  payload: SignalPayload;
}

export interface SignalContext {
  id: string;
  nowMs: number;
}

export interface MoveSignalLog {
  capacity: number;
  signals: readonly MoveSignal[];
  /** Última secuencia asignada por sesión. No depende de las señales que sigan en memoria. */
  counters: Readonly<Record<string, number>>;
}
