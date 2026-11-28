import { useCallback, useReducer, useRef, useState } from "react";
import {
  appendSignal,
  buildSignal,
  clearLog,
  createLog,
  createSession,
  lastSignal,
  nextSequence,
  normalizeInput,
} from "../lib/moveSignals.ts";
import { newId } from "../lib/random.ts";
import type { GameId } from "../types/games.ts";
import type {
  MoveSignal,
  MoveSignalInput,
  MoveSignalLog,
  SignalResult,
  SignalSession,
} from "../types/moveSignals.ts";

export interface UseMoveSignalsOptions {
  capacity?: number;
}

export interface UseMoveSignals {
  session: SignalSession;
  signals: readonly MoveSignal[];
  emit: (input: MoveSignalInput) => SignalResult<MoveSignal>;
  startSession: () => SignalSession;
  clear: () => void;
}

export interface SignalsState {
  session: SignalSession;
  log: MoveSignalLog;
}

export type SignalsAction =
  | { type: "emit"; input: MoveSignalInput; id: string; nowMs: number }
  | { type: "session"; session: SignalSession }
  | { type: "clear" };

export function initSignalsState(
  gameId: GameId,
  capacity: number | undefined,
  id: string,
  nowMs: number,
): SignalsState {
  return {
    session: createSession(gameId, id, nowMs),
    log: createLog(capacity),
  };
}

export function signalsReducer(
  state: SignalsState,
  action: SignalsAction,
): SignalsState {
  switch (action.type) {
    case "emit": {
      const built = buildSignal(
        state.session,
        nextSequence(state.log, state.session.id),
        action.input,
        { id: action.id, nowMs: action.nowMs },
      );
      // Entrada rechazada: misma referencia, React no vuelve a renderizar.
      if (!built.ok) return state;
      return { ...state, log: appendSignal(state.log, built.value) };
    }
    case "session":
      // El registro y sus contadores se conservan; la sesión nueva empieza en 1
      // porque su id aún no tiene contador.
      return { ...state, session: action.session };
    case "clear":
      return { ...state, log: clearLog(state.log) };
    default: {
      const unreachable: never = action;
      return unreachable;
    }
  }
}

export function useMoveSignals(
  gameId: GameId,
  options?: UseMoveSignalsOptions,
): UseMoveSignals {
  // Estado inicial guardado en un useState: React lo fija una sola vez, aun
  // cuando StrictMode invoca dos veces el inicializador. Tanto el reducer como
  // la referencia parten de este mismo valor, así que nunca divergen en la
  // sesión inicial y no hace falta leer la referencia durante el render.
  const [initial] = useState(() =>
    initSignalsState(gameId, options?.capacity, newId(), Date.now()),
  );
  const [state, dispatch] = useReducer(signalsReducer, initial);

  // Último estado calculado por el hook. Permite devolver la señal de forma
  // síncrona y dar secuencias consecutivas a varios emit del mismo evento,
  // antes de que React renderice. Solo se lee y escribe dentro de callbacks.
  const latest = useRef<SignalsState | null>(null);

  const apply = useCallback(
    (action: SignalsAction): SignalsState => {
      const next = signalsReducer(latest.current ?? initial, action);
      latest.current = next;
      dispatch(action);
      return next;
    },
    [initial],
  );

  const emit = useCallback(
    (input: MoveSignalInput): SignalResult<MoveSignal> => {
      const normalized = normalizeInput(input);
      if (!normalized.ok) return normalized;
      const next = apply({
        type: "emit",
        input,
        id: newId(),
        nowMs: Date.now(),
      });
      const signal = lastSignal(next.log);
      // Defensivo: la entrada ya se validó, el reducer siempre registra la señal.
      if (signal === null) return { ok: false, reason: "empty_action" };
      return { ok: true, value: signal };
    },
    [apply],
  );

  const startSession = useCallback((): SignalSession => {
    const session = createSession(gameId, newId(), Date.now());
    apply({ type: "session", session });
    return session;
  }, [apply, gameId]);

  const clear = useCallback((): void => {
    apply({ type: "clear" });
  }, [apply]);

  return {
    session: state.session,
    signals: state.log.signals,
    emit,
    startSession,
    clear,
  };
}
