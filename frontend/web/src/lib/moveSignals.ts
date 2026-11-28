import type { GameId } from "../types/games.ts";
import type {
  MoveSignal,
  MoveSignalInput,
  MoveSignalLog,
  NormalizedSignalInput,
  SignalContext,
  SignalOutcome,
  SignalPayload,
  SignalPrimitive,
  SignalResult,
  SignalSession,
} from "../types/moveSignals.ts";

export const DEFAULT_CAPACITY = 500;
export const MAX_ACTION_LENGTH = 40;
export const MAX_PAYLOAD_KEYS = 12;
export const MAX_TEXT_LENGTH = 64;

const OUTCOMES: readonly string[] = ["applied", "ignored", "invalid"];

// Límites de Date: fuera de este rango toISOString() lanzaría RangeError.
const MAX_DATE_MS = 8.64e15;

/**
 * Objeto sin prototipo: claves como `__proto__` o `constructor` quedan como
 * datos normales y no pueden contaminar ni leer de `Object.prototype`.
 */
function emptyRecord<T>(): Record<string, T> {
  return Object.create(null) as Record<string, T>;
}

export function createSession(
  gameId: GameId,
  id: string,
  startedAtMs: number,
): SignalSession {
  return { id, gameId, startedAtMs };
}

/** Normaliza acciones y claves de payload. Idempotente. */
export function normalizeName(raw: string): string {
  // Defensa en tiempo de ejecución: un valor que no sea texto cuenta como vacío.
  if (typeof raw !== "string") return "";
  const base = raw
    .normalize("NFD")
    .replace(/\p{M}+/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  // Tras recortar puede quedar un "_" final; se quita para mantener la idempotencia.
  return base.slice(0, MAX_ACTION_LENGTH).replace(/_+$/g, "");
}

function normalizeValue(value: unknown): SignalPrimitive | undefined {
  if (value === null) return null;
  switch (typeof value) {
    case "string":
      // Se recorta por code points (Array.from) para no partir un par sustituto
      // (emojis, etc.) y dejar un carácter roto en el texto.
      return Array.from(value).slice(0, MAX_TEXT_LENGTH).join("");
    case "number":
      if (!Number.isFinite(value)) return null;
      // -0 se vuelve 0: JSON.stringify(-0) da "0" y la ida y vuelta debe ser exacta.
      return value === 0 ? 0 : value;
    case "boolean":
      return value;
    default:
      // undefined, function, symbol, bigint, arreglos y objetos se descartan.
      return undefined;
  }
}

export function normalizePayload(
  raw: Readonly<Record<string, unknown>> | undefined,
): SignalPayload {
  const result = emptyRecord<SignalPrimitive>();
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
    return result;
  }
  let rawKeys: string[];
  try {
    rawKeys = Object.keys(raw);
  } catch {
    return result; // proxy que lanza al listar claves
  }
  let count = 0;
  for (const rawKey of rawKeys) {
    if (count >= MAX_PAYLOAD_KEYS) break;
    const key = normalizeName(rawKey);
    // Si dos claves colapsan al mismo nombre gana la primera con valor válido.
    if (key === "" || key in result) continue;
    let value: SignalPrimitive | undefined;
    try {
      value = normalizeValue(raw[rawKey]);
    } catch {
      continue; // getter que lanza: se descarta solo esa clave
    }
    if (value === undefined) continue;
    result[key] = value;
    count++;
  }
  return result;
}

export function normalizeInput(
  input: MoveSignalInput,
): SignalResult<NormalizedSignalInput> {
  // Nunca lanza: cualquier entrada inesperada (null, getters que fallan) se
  // trata como una acción vacía.
  try {
    if (typeof input !== "object" || input === null) {
      return { ok: false, reason: "empty_action" };
    }
    const action = normalizeName(input.action);
    if (action === "") return { ok: false, reason: "empty_action" };

    const rawOutcome: unknown = input.outcome;
    const outcome =
      rawOutcome === undefined ? "applied" : rawOutcome;
    if (typeof outcome !== "string" || !OUTCOMES.includes(outcome)) {
      return { ok: false, reason: "invalid_outcome" };
    }
    return {
      ok: true,
      value: {
        action,
        outcome: outcome as SignalOutcome,
        payload: normalizePayload(input.payload),
      },
    };
  } catch {
    return { ok: false, reason: "empty_action" };
  }
}

function isValidDateMs(ms: number): boolean {
  return Number.isFinite(ms) && Math.abs(ms) <= MAX_DATE_MS;
}

export function buildSignal(
  session: SignalSession,
  sequence: number,
  input: MoveSignalInput,
  context: SignalContext,
): SignalResult<MoveSignal> {
  const normalized = normalizeInput(input);
  if (!normalized.ok) return normalized;

  // Si la hora no es válida se usa el inicio de la sesión; si tampoco lo es,
  // la época. Así toISOString() nunca lanza.
  const startMs = isValidDateMs(session.startedAtMs) ? session.startedAtMs : 0;
  const nowMs = isValidDateMs(context.nowMs) ? context.nowMs : startMs;
  const safeSequence = Number.isFinite(sequence)
    ? Math.max(1, Math.floor(sequence))
    : 1;

  return {
    ok: true,
    value: {
      id: context.id,
      gameId: session.gameId,
      sessionId: session.id,
      sequence: safeSequence,
      action: normalized.value.action,
      outcome: normalized.value.outcome,
      payload: normalized.value.payload,
      at: new Date(nowMs).toISOString(),
      elapsedMs: Math.max(0, Math.round(nowMs - startMs)),
    },
  };
}

export function resolveCapacity(capacity: number | undefined): number {
  return typeof capacity === "number" &&
    Number.isInteger(capacity) &&
    capacity >= 1
    ? capacity
    : DEFAULT_CAPACITY;
}

export function createLog(capacity?: number): MoveSignalLog {
  return {
    capacity: resolveCapacity(capacity),
    signals: [],
    counters: emptyRecord<number>(),
  };
}

function readCounter(log: MoveSignalLog, sessionId: string): number {
  // hasOwn evita leer propiedades heredadas si el registro trae un objeto normal.
  if (!Object.hasOwn(log.counters, sessionId)) return 0;
  const value = log.counters[sessionId];
  return typeof value === "number" ? value : 0;
}

export function nextSequence(log: MoveSignalLog, sessionId: string): number {
  return readCounter(log, sessionId) + 1;
}

export function appendSignal(
  log: MoveSignalLog,
  signal: MoveSignal,
): MoveSignalLog {
  const capacity = resolveCapacity(log.capacity);
  const all = [...log.signals, signal];
  const signals = all.length > capacity ? all.slice(all.length - capacity) : all;

  // Los contadores viven aparte de las señales: al descartar señales antiguas
  // el contador no baja, así la secuencia de una sesión nunca se repite.
  const counters = emptyRecord<number>();
  for (const key of Object.keys(log.counters)) {
    counters[key] = log.counters[key] as number;
  }
  counters[signal.sessionId] = Math.max(
    readCounter(log, signal.sessionId),
    signal.sequence,
  );

  return { capacity: log.capacity, signals, counters };
}

export function clearLog(log: MoveSignalLog): MoveSignalLog {
  return {
    capacity: log.capacity,
    signals: [],
    counters: emptyRecord<number>(),
  };
}

export function signalsOfSession(
  log: MoveSignalLog,
  sessionId: string,
): readonly MoveSignal[] {
  return log.signals.filter((signal) => signal.sessionId === sessionId);
}

export function lastSignal(log: MoveSignalLog): MoveSignal | null {
  return log.signals.at(-1) ?? null;
}
