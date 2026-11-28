# Design Document

## Overview

El diseño añade un módulo base de señales de jugada, solo en el frontend. Una señal es un registro tipado de una acción del jugador y su resultado. El módulo tiene tres capas:

1. **Tipos** (`types/moveSignals.ts`): la forma de la señal, la entrada y el registro.
2. **Funciones puras** (`lib/moveSignals.ts`): crear sesiones, normalizar, construir señales y operar el registro en memoria. No usan React, ni `Date`, ni `Math.random`: el `id` y la hora llegan como parámetros.
3. **Hook de estado local** (`hooks/useMoveSignals.ts`): guarda el registro en un `useReducer` y pone el `id` y la hora en el borde, antes de llamar a las funciones puras.

Decisiones:

1. **Puro por dentro, impuro en el borde.** Así las funciones se verifican con scripts de Node, como los motores de los juegos, y el reducer es seguro en React `StrictMode`.
2. **Sin conectar a juegos.** Es una base reutilizable. Los juegos la usarán cuando se decida qué señales emitir.
3. **Solo el modelo.** Las señales describen qué pasó. No calculan puntajes ni mejora.
4. **Registro inmutable con capacidad.** Cada operación devuelve un registro nuevo. Al llegar a 500 señales se descartan las más antiguas.
5. **Un contador de secuencia por sesión** que vive en el registro y no depende de las señales que sigan en memoria, para que la secuencia nunca se repita.
6. **Sin dependencias, sin almacenamiento y sin red.** Todo en memoria.

## Architecture

```mermaid
flowchart LR
  Game[Hook de un juego<br/>futuro] -->|emit| Hook[useMoveSignals]
  Hook -->|id + hora| Reducer[signalsReducer]
  Hook -->|normalizeInput| Lib[lib/moveSignals.ts]
  Reducer --> Lib
  Lib --> Types[types/moveSignals.ts]
  Hook --> Games[types/games.ts<br/>GameId]
```

Flujo de `emit(input)`:

1. El hook llama a `normalizeInput(input)`. Si se rechaza, devuelve el rechazo y no cambia nada.
2. Si es válida, genera un `id` con `newId()` y toma `Date.now()`, y despacha `{ type: "emit", input, id, now }`.
3. El reducer calcula la secuencia con el contador de la sesión, llama a `buildSignal` y agrega la señal con `appendSignal`.
4. El hook devuelve la señal construida. Para devolverla sin esperar al render, la construye también con las mismas entradas puras (`buildSignal` con la misma secuencia leída del estado actual de una referencia). Ver "Secuencia con varios emit seguidos".

## Components and Interfaces

### Archivos (bajo `frontend/web/src/`)

| Archivo | Contenido |
|---|---|
| `types/moveSignals.ts` | Tipos del módulo. |
| `lib/moveSignals.ts` | Funciones puras. |
| `hooks/useMoveSignals.ts` | Hook y reducer. |
| `Synapz/ARCHITECTURE.md` | Sección nueva que documenta el módulo. |

No cambian los juegos, `types/games.ts`, `lib/random.ts` ni ninguna pantalla. Se reutiliza `GameId` de `types/games.ts` y `newId` de `lib/random.ts`.

### `types/moveSignals.ts`

```ts
import type { GameId } from "./games.ts";

export type SignalOutcome = "applied" | "ignored" | "invalid";
export type SignalPrimitive = string | number | boolean | null;
export type SignalPayload = Readonly<Record<string, SignalPrimitive>>;

export interface MoveSignalInput {
  action: string;
  outcome?: SignalOutcome | string;           // por defecto "applied"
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
  sequence: number;        // >= 1, propia de la sesión
  action: string;          // normalizada
  outcome: SignalOutcome;
  payload: SignalPayload;
  at: string;              // ISO 8601 UTC
  elapsedMs: number;       // >= 0
}

export type SignalRejection = "empty_action" | "invalid_outcome";
export type SignalResult<T> = { ok: true; value: T } | { ok: false; reason: SignalRejection };

export interface NormalizedSignalInput {
  action: string;
  outcome: SignalOutcome;
  payload: SignalPayload;
}

export interface SignalContext { id: string; nowMs: number }

export interface MoveSignalLog {
  capacity: number;
  signals: readonly MoveSignal[];
  /** Última secuencia asignada por sesión. No depende de las señales que sigan en memoria. */
  counters: Readonly<Record<string, number>>;
}
```

### `lib/moveSignals.ts`

```ts
export const DEFAULT_CAPACITY = 500;
export const MAX_ACTION_LENGTH = 40;
export const MAX_PAYLOAD_KEYS = 12;
export const MAX_TEXT_LENGTH = 64;

export function createSession(gameId: GameId, id: string, startedAtMs: number): SignalSession;

export function normalizeName(raw: string): string;          // acciones y claves
export function normalizePayload(raw: Readonly<Record<string, unknown>> | undefined): SignalPayload;
export function normalizeInput(input: MoveSignalInput): SignalResult<NormalizedSignalInput>;

export function buildSignal(
  session: SignalSession,
  sequence: number,
  input: MoveSignalInput,
  context: SignalContext,
): SignalResult<MoveSignal>;

export function createLog(capacity?: number): MoveSignalLog;
export function resolveCapacity(capacity: number | undefined): number;
export function nextSequence(log: MoveSignalLog, sessionId: string): number;
export function appendSignal(log: MoveSignalLog, signal: MoveSignal): MoveSignalLog;
export function clearLog(log: MoveSignalLog): MoveSignalLog;
export function signalsOfSession(log: MoveSignalLog, sessionId: string): readonly MoveSignal[];
export function lastSignal(log: MoveSignalLog): MoveSignal | null;
```

Reglas:

- **`normalizeName`:** descompone con `normalize("NFD")` y quita las marcas de acento, pasa a minúsculas, sustituye cualquier secuencia de caracteres que no sean `a-z` ni `0-9` por un solo `_`, quita los `_` del inicio y del final y recorta a 40 caracteres (y vuelve a quitar un `_` final si el corte lo deja). Es idempotente.
- **`normalizePayload`:** recorre las claves en orden, normaliza cada clave con `normalizeName`, descarta las que quedan vacías, conserva solo texto (recortado a 64), números (los no finitos pasan a `null`), booleanos y `null`, descarta `undefined`, funciones, símbolos, `bigint`, arreglos y objetos, y conserva como máximo 12 claves (las primeras en orden de inserción). Si dos claves colapsan al mismo nombre, gana la primera. El resultado se construye en un objeto sin prototipo heredable (`Object.create(null)` o literal) para evitar claves como `__proto__`.
- **`normalizeInput`:** normaliza la acción (si queda vacía, `empty_action`), valida el `outcome` (por defecto `applied`; si no es uno de los tres, `invalid_outcome`) y normaliza el payload.
- **`buildSignal`:** llama a `normalizeInput`, y si va bien arma la señal con `id` y `nowMs` del contexto. `at = new Date(nowMs).toISOString()`; `elapsedMs = Math.max(0, Math.round(nowMs - session.startedAtMs))`. Si `nowMs` no es un número finito, usa `session.startedAtMs`. `sequence` se fuerza a un entero mayor o igual que 1.
- **`resolveCapacity`:** devuelve la capacidad si es entero y mayor o igual que 1; si no, `DEFAULT_CAPACITY`.
- **`nextSequence`:** `(log.counters[sessionId] ?? 0) + 1`.
- **`appendSignal`:** devuelve un registro nuevo con la señal al final, `counters[signal.sessionId] = max(contador actual, signal.sequence)` y, si hay más señales que `capacity`, descarta las más antiguas con `slice`. No muta el registro de entrada.
- **`clearLog`:** señales vacías y contadores vacíos, misma capacidad.
- **`signalsOfSession`:** filtra por `sessionId`, conservando el orden.
- **`lastSignal`:** la última señal o `null`.

### `hooks/useMoveSignals.ts`

```ts
export interface UseMoveSignalsOptions { capacity?: number }

export interface UseMoveSignals {
  session: SignalSession;
  signals: readonly MoveSignal[];
  emit: (input: MoveSignalInput) => SignalResult<MoveSignal>;
  startSession: () => SignalSession;
  clear: () => void;
}

export function useMoveSignals(gameId: GameId, options?: UseMoveSignalsOptions): UseMoveSignals;

// Exportados para poder verificar el reducer sin React.
export interface SignalsState { session: SignalSession; log: MoveSignalLog }
export type SignalsAction =
  | { type: "emit"; input: MoveSignalInput; id: string; nowMs: number }
  | { type: "session"; session: SignalSession }
  | { type: "clear" };
export function signalsReducer(state: SignalsState, action: SignalsAction): SignalsState;
export function initSignalsState(gameId: GameId, capacity: number | undefined, id: string, nowMs: number): SignalsState;
```

**Reducer.**

- `emit`: llama a `buildSignal(state.session, nextSequence(state.log, state.session.id), action.input, { id: action.id, nowMs: action.nowMs })`. Si el resultado es un rechazo, devuelve `state` sin cambios. Si es válido, devuelve `{ ...state, log: appendSignal(state.log, signal) }`.
- `session`: devuelve `{ ...state, session: action.session }`. El registro y sus contadores se conservan.
- `clear`: devuelve `{ ...state, log: clearLog(state.log) }`. La sesión actual se mantiene y su secuencia vuelve a empezar en 1.

**Secuencia con varios `emit` seguidos.** `useReducer` procesa las acciones en orden, así que dos `emit` en el mismo evento reciben secuencias consecutivas porque cada una lee el estado resultante de la anterior. Para devolver la señal creada de forma síncrona, el hook guarda una referencia (`useRef`) al estado más reciente que él mismo calculó con el reducer: en cada `emit` aplica `signalsReducer` a esa referencia para obtener la señal y el estado siguiente, actualiza la referencia y despacha la misma acción. Así la señal devuelta coincide con la que registra el reducer. La referencia se reinicia con `startSession` y `clear` de la misma forma.

**Inicialización.** `useReducer(signalsReducer, undefined, () => initSignalsState(gameId, options?.capacity, newId(), Date.now()))`. Se genera una sesión nueva al montar. Si `gameId` cambia, el hook no crea una sesión nueva por sí solo: el juego debe llamar a `startSession` (cada juego se monta de forma independiente, así que no se espera ese caso).

**`startSession`.** Crea `createSession(gameId, newId(), Date.now())`, la despacha y la devuelve.

**Sin efectos.** El hook no usa `useEffect`, temporizadores ni listeners, así que no hay nada que limpiar. Tampoco usa `localStorage` ni red.

## Data Models

Los tipos están arriba. Todo el estado vive en memoria dentro del hook. Una `MoveSignal` es JSON-serializable por construcción: texto, números, booleanos y `null`, sin `undefined`, fechas ni referencias.

Ejemplo de señal (tras normalizar):

```json
{
  "id": "6f0c…", "gameId": "ajedrez", "sessionId": "a41b…", "sequence": 3,
  "action": "move_piece", "outcome": "applied",
  "payload": { "from": "e2", "to": "e4", "capture": false },
  "at": "2026-01-15T18:30:12.451Z", "elapsedMs": 8421
}
```

## Correctness Properties

Propiedades que debe cumplir la implementación. Se verifican con scripts temporales de Node (sin añadir archivos ni dependencias al repo).

### Property 1: Forma de la señal

Para cualquier entrada válida, `buildSignal` devuelve una señal con todos los campos del modelo, `sequence >= 1`, `elapsedMs >= 0`, `at` en formato ISO y `JSON.parse(JSON.stringify(signal))` igual a la señal.

**Validates: Requirements 1.1, 1.3, 2.3**

### Property 2: Construcción pura

`buildSignal` con los mismos argumentos devuelve resultados iguales y no modifica la sesión, la entrada ni el contexto. El `id` de la señal es el del contexto.

**Validates: Requirements 2.2, 2.4**

### Property 3: Rechazos sin errores

Una acción vacía o solo de símbolos devuelve `{ ok: false, reason: "empty_action" }`. Un `outcome` fuera de los tres valores devuelve `{ ok: false, reason: "invalid_outcome" }`. Ninguna entrada lanza.

**Validates: Requirements 2.5, 3.2, 3.3**

### Property 4: Nombres normalizados

`normalizeName(x)` cumple `/^[a-z0-9_]{0,40}$/`, no empieza ni termina con `_` y no contiene `__`. Además `normalizeName(normalizeName(x)) === normalizeName(x)`.

**Validates: Requirements 3.1, 3.5**

### Property 5: Payload seguro

`normalizePayload(p)` solo contiene valores de texto (≤ 64), número finito, booleano o `null`, tiene como máximo 12 claves, todas normalizadas, y es idempotente. Los números no finitos pasan a `null`. Las entradas con arreglos, objetos anidados, funciones o `undefined` no producen claves.

**Validates: Requirements 3.4, 3.5**

### Property 6: Resultado por defecto

Sin `outcome`, la señal tiene `outcome === "applied"`.

**Validates: Requirements 3.3**

### Property 7: Registro inmutable y acotado

`appendSignal` no modifica el registro anterior, conserva el orden y nunca deja más de `capacity` señales; al superarlo descarta las más antiguas. `resolveCapacity` devuelve el valor por defecto para capacidades no enteras o menores que 1.

**Validates: Requirements 4.1, 4.2, 4.3**

### Property 8: Secuencia por sesión

Para cualquier serie de emisiones, las secuencias de una sesión son 1, 2, 3, … sin repetirse ni saltar, incluso tras descartar señales antiguas, y son independientes entre sesiones.

**Validates: Requirements 4.4, 5.3, 5.6**

### Property 9: Consultas

`signalsOfSession` devuelve solo señales de esa sesión y en orden de registro. `lastSignal` devuelve la última o `null` si el registro está vacío.

**Validates: Requirements 4.1, 4.6**

### Property 10: Vaciar

`clearLog` deja el registro sin señales y con las secuencias reiniciadas, y conserva la capacidad.

**Validates: Requirements 4.5**

### Property 11: Reducer

`signalsReducer` es puro (mismo estado y acción dan el mismo resultado). Un `emit` inválido devuelve el mismo estado (misma referencia). `session` conserva las señales anteriores y reinicia la secuencia en 1 para la sesión nueva. `clear` vacía el registro.

**Validates: Requirements 5.2, 5.3, 5.4, 5.5**

## Error Handling

- **Entradas inválidas.** Nunca se lanza. Las funciones devuelven `{ ok: false, reason }`. El hook devuelve ese rechazo y no cambia el estado.
- **Valores raros en el payload.** Se descartan o se convierten a `null` (números no finitos). Los textos se recortan. No se lanza por tipos inesperados (`unknown`).
- **Hora inválida.** Si `nowMs` no es finito, se usa el inicio de la sesión para no producir `Invalid Date`.
- **Capacidad inválida.** Se usa la capacidad por defecto.
- **Claves peligrosas.** Las claves como `__proto__` o `constructor` se normalizan a texto plano (`proto`, `constructor`) y el objeto resultado no hereda de nada que se pueda contaminar.
- **Memoria.** El registro tiene tope. Los contadores por sesión son enteros pequeños y solo crecen con las sesiones iniciadas.
- **Privacidad.** El módulo no lee datos del usuario. El texto del payload se recorta a 64 caracteres. Quien emite no debe poner nombres ni datos personales en el payload (se documenta en `ARCHITECTURE.md`).

## Testing Strategy

El repo no tiene framework de pruebas y añadir uno queda fuera del alcance. Verificación:

1. **Compilación y lint:** `pnpm exec tsc -b`, `pnpm lint` y `pnpm build` sin errores.
2. **Funciones puras y reducer con scripts temporales** (Node 22 con `--experimental-strip-types`, en `/tmp`, sin archivos nuevos en el repo): propiedades 1 a 11, con entradas aleatorias (acciones con acentos, vacías, muy largas, payloads con anidados, `NaN`, `Infinity`, `undefined`, claves repetidas o `__proto__`) y series largas de emisiones para la secuencia y la capacidad.
3. **Hook:** render con `react-dom/server` para comprobar que expone `session`, `signals` vacío, `emit`, `startSession` y `clear`, y simulación del reducer encadenado para el comportamiento de `emit` seguidos.
4. **Búsqueda de restos:** sin `any`, `console.`, `localStorage`, `fetch(`, `useEffect` ni `setInterval` en los archivos nuevos, y `package.json` sin cambios.
5. **Alcance:** `git status` solo muestra los tres archivos nuevos y `ARCHITECTURE.md`. Ningún juego ni pantalla cambia.
