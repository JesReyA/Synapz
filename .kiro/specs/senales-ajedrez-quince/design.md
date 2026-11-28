# Design Document

## Overview

El diseño conecta el módulo de señales existente a Ajedrez y Juego del 15 con una capa de **analizadores puros** y un cambio mínimo en cada hook.

1. **Analizadores puros** (`lib/games/chessSignals.ts` y `lib/games/slidingSignals.ts`): reciben el estado antes y después de una acción y devuelven `MoveSignalInput[]`. Cada detector se exporta por separado y hay una función compuesta por juego.
2. **Memoria de señales explícita e inmutable:** los analizadores reciben y devuelven un objeto pequeño (errores recientes del ajedrez, último movimiento del 15). No guardan nada dentro del módulo.
3. **Hooks como pegamento:** `useChess` y `useSlidingPuzzle` llaman al analizador y entregan las entradas a `emit` de `useMoveSignals`. No contienen lógica de análisis.
4. **Motores intactos en comportamiento.** Solo se exportan dos utilidades que ya existen como internas del ajedrez (ataques), sin tocar sus reglas. Los resultados de perft deben seguir igual.

Decisiones:

1. **Sin efectos secundarios en `setState`.** Hoy los hooks usan `setState(prev => ...)`. Emitir señales dentro de un actualizador sería un efecto secundario (React puede invocarlo dos veces en `StrictMode`). Por eso cada hook guarda el último estado en una referencia (el mismo patrón de `useMoveSignals`), calcula el estado siguiente fuera del actualizador, analiza y luego hace `setState(siguiente)`. La referencia solo se lee y escribe dentro de callbacks.
2. **Se conservan los reductores existentes** (`tapReducer`, `promoteReducer`, `cancelPromotionReducer`, `createChessUi`) y las funciones del motor del 15, porque se verificaron antes. Los hooks los siguen usando.
3. **El análisis solo corre cuando hay jugada o intento.** No corre al seleccionar, deseleccionar ni en el render.
4. **Costo acotado.** El análisis del ajedrez calcula ataques directos con la utilidad existente `isAttacked` y reutiliza `legalMoves` y `statusOf`. No hay búsqueda en profundidad.
5. **Las señales no califican.** Describen qué pasó. El orden de importancia de piezas se usa solo para elegir qué pieza informar cuando hay varias sin defensa, no para puntuar.

## Architecture

```mermaid
flowchart TD
  UI[ChessGame / SlidingPuzzleGame<br/>sin cambios] --> HC[useChess]
  UI --> HS[useSlidingPuzzle]
  HC --> TR[tapReducer / promoteReducer<br/>sin cambios]
  HC --> AC[analyzeChessMove / analyzeChessAttempt<br/>lib/games/chessSignals.ts]
  HS --> EN[moveTile / moveByDirection<br/>sin cambios]
  HS --> AS[analyzeSlideMove / analyzeSlideBlocked<br/>lib/games/slidingSignals.ts]
  HC --> MS[useMoveSignals]
  HS --> MS
  AC --> ENC[lib/games/chess.ts<br/>legalMoves, statusOf, isInCheck, isAttacked]
  AS --> ENS[lib/games/slidingPuzzle.ts]
  MS --> LIB[lib/moveSignals.ts]
```

Flujo de un toque en el ajedrez:

1. `tapSquare(sq)` lee `prev` de la referencia, calcula `next = tapReducer(prev, sq)`.
2. Si `next` añadió un movimiento al historial: `analyzeChessMove(prev.game, move, next.game, memory)`.
3. Si no, `illegalAttemptOf(prev.game, prev.selected, sq)` decide si hubo intento ilegal y, en ese caso, `analyzeChessAttempt(...)`.
4. Cada entrada devuelta se pasa a `emit`. La referencia y el estado de React se actualizan con `next` y la memoria nueva.

Flujo de un movimiento en el 15: igual, con `moveTile` o `moveByDirection` y `analyzeSlideMove`. Si el movimiento no cambia el tablero y la partida no está ganada, `analyzeSlideBlocked`.

## Components and Interfaces

### Archivos (bajo `frontend/web/src/`)

| Archivo | Cambio |
|---|---|
| `types/chess.ts` | Añadir `ChessSignalMemory`, `IllegalReason` y `ChessAttempt`. |
| `types/slidingPuzzle.ts` | Añadir `SlideMoveInfo`, `SlideLine` y `SlideSignalMemory`. |
| `lib/games/chess.ts` | Solo exportar `isAttacked` y añadir `pseudoLegalMovesFrom` si el motor ya tiene la lógica interna (sin cambiar reglas). |
| `lib/games/chessSignals.ts` | Nuevo. Analizadores del ajedrez. |
| `lib/games/slidingSignals.ts` | Nuevo. Analizadores del Juego del 15. |
| `hooks/useChess.ts` | Conectar con `useMoveSignals("ajedrez")`, devolver `signals`. |
| `hooks/useSlidingPuzzle.ts` | Conectar con `useMoveSignals("quince")`, devolver `signals`. |
| `Synapz/ARCHITECTURE.md` | Documentar las señales de ambos juegos. |

No cambian los componentes de interfaz de los juegos, `lib/moveSignals.ts`, `types/moveSignals.ts` ni `hooks/useMoveSignals.ts`.

### Ajedrez: `lib/games/chessSignals.ts`

```ts
export const ERROR_WINDOW = 12;

export function createChessMemory(): ChessSignalMemory;            // { recentErrors: readonly string[] }

/** Detectores individuales. Todos puros, devuelven una entrada o null. */
export function describeLegalMove(before: ChessState, move: Move, after: ChessState): MoveSignalInput;
export function detectCapture(before: ChessState, move: Move, after: ChessState): MoveSignalInput | null;
export function detectCheckGiven(after: ChessState): MoveSignalInput | null;       // usa `movedPiece` del historial de `after`
export function detectCheckEscaped(before: ChessState, move: Move): MoveSignalInput | null;
export function undefendedPieces(state: ChessState, color: Color): readonly Square[];  // atacadas y sin defensa, sin rey
export function detectUndefended(before: ChessState, move: Move, after: ChessState): MoveSignalInput | null;

/** Intento ilegal. */
export function illegalAttemptOf(game: ChessState, selected: Square | null, sq: Square): ChessAttempt | null;
export function classifyIllegal(game: ChessState, attempt: ChessAttempt): IllegalReason;
export function describeIllegalAttempt(game: ChessState, attempt: ChessAttempt): MoveSignalInput;

/** Patrones. */
export function errorKeyOf(input: MoveSignalInput): string | null;   // null si la señal no es un error
export function detectRepeatedError(memory: ChessSignalMemory, key: string): { times: number } | null;
export function rememberError(memory: ChessSignalMemory, key: string): ChessSignalMemory;

/** Compuestos: lo que invocan los hooks. */
export function analyzeChessMove(
  before: ChessState, move: Move, after: ChessState, memory: ChessSignalMemory,
): { signals: MoveSignalInput[]; memory: ChessSignalMemory };
export function analyzeChessAttempt(
  game: ChessState, attempt: ChessAttempt, memory: ChessSignalMemory,
): { signals: MoveSignalInput[]; memory: ChessSignalMemory };
```

Reglas:

- **`describeLegalMove`:** `{ action: "legal_move", outcome: "applied", payload: { piece, from, to, san, ply } }`. `piece` es el tipo de pieza (`p`, `n`, `b`, `r`, `q`, `k`), `from` y `to` en notación (`e2`), `san` el del historial de `after` y `ply` el largo del historial de `after`.
- **`detectCapture`:** usa el registro `captured` del último elemento del historial de `after`. Payload `{ captured, by, square: to, en_passant }`. `en_passant` es verdadero si `before.enPassant === move.to` y el peón se movió en diagonal a una casilla vacía.
- **`detectCheckGiven`:** si el rival (el jugador en turno en `after`) está en jaque (`isInCheck`), `{ action: "check_given", payload: { piece, mate } }` donde `mate` es `statusOf(after).kind === "checkmate"`.
- **`detectCheckEscaped`:** si `isInCheck(before, before.turn)`, `{ action: "check_escaped", payload: { piece, by_king_move } }`. Todo movimiento legal desde un jaque sale del jaque.
- **`undefendedPieces(state, color)`:** recorre las piezas de `color` que no son rey; una pieza entra si `isAttacked(board, sq, rival)` y no `isAttacked(board, sq, color)` (nadie del mismo color la defiende). Para que `isAttacked(board, sq, color)` refleje defensa de una casilla ocupada por una pieza propia, `isAttacked` solo debe mirar el movimiento de ataque de las piezas de ese color hacia `sq`, sin importar lo que haya en `sq`. Si el motor actual no lo garantiza, `chessSignals.ts` usa una copia del tablero en la que la pieza de `sq` se sustituye por una pieza rival ficticia del mismo `sq` antes de preguntar por la defensa.
- **`detectUndefended`:** `now = undefendedPieces(after, mover)`, `prev = undefendedPieces(before, mover)` (con las casillas de `before` trasladadas: la pieza movida cambia de casilla). Nuevas = las de `now` que no estaban en `prev` (comparando por casilla tras trasladar). Si hay alguna, emite `{ action: "piece_left_undefended", payload: { piece, square, count, moved } }` informando de la pieza de mayor importancia (`q > r > b = n > p`, y a igualdad la primera por casilla). `count` es el número de piezas nuevas sin defensa.
- **`illegalAttemptOf`:** devuelve `{ from: selected, to: sq }` si hay selección, `sq !== selected`, la casilla destino no tiene una pieza del jugador en turno, la partida sigue en juego y `legalMoves(game, selected)` no tiene ningún movimiento a `sq`. En otro caso `null`.
- **`classifyIllegal`:** `still_in_check` si `isInCheck(game, game.turn)`. Si no, `king_exposed` cuando el movimiento sería válido para la pieza ignorando el jaque propio (se comprueba con el generador pseudo-legal del motor). En otro caso `not_a_legal_move`.
- **`describeIllegalAttempt`:** `{ action: "illegal_attempt", outcome: "invalid", payload: { piece, from, to, reason } }`.
- **`errorKeyOf`:** para `illegal_attempt` devuelve `illegal:{reason}:{piece}`. Para `piece_left_undefended` devuelve `hanging:{piece}`. Para el resto, `null`.
- **`detectRepeatedError`:** cuenta cuántas veces aparece `key` en `memory.recentErrors`. Si es 1 o más devuelve `{ times: apariciones + 1 }`; si no, `null`.
- **`rememberError`:** agrega `key` al final y deja las últimas `ERROR_WINDOW`.
- **`analyzeChessMove`:** arma, en orden, `describeLegalMove`, `detectCapture`, `detectCheckGiven`, `detectCheckEscaped`, `detectUndefended`. Si la señal `piece_left_undefended` existe, calcula su `errorKeyOf` y, si `detectRepeatedError` da resultado, añade `{ action: "repeated_error", payload: { pattern: key, times } }`. Recuerda la clave en la memoria. Todas las señales derivadas heredan `outcome: "applied"`.
- **`analyzeChessAttempt`:** `describeIllegalAttempt` y el mismo tratamiento de repetición. Las derivadas heredan `outcome: "invalid"`.

### Juego del 15: `lib/games/slidingSignals.ts`

```ts
export function createSlideMemory(): SlideSignalMemory;            // { lastMove: SlideMoveInfo | null }

export function goalIndexOf(tile: number): number;                 // ficha N -> N - 1
export function manhattanDistance(index: number, tile: number): number;   // 0 para el hueco
export function boardDistance(board: SlideBoard): number;
export function diffMove(before: SlideBoard, after: SlideBoard): SlideMoveInfo | null;   // { tile, from, to }
export function directionOf(move: SlideMoveInfo): SlideDirection;       // dirección en que se movió la ficha
export function isBacktrack(previous: SlideMoveInfo | null, current: SlideMoveInfo): boolean;
export function completedLines(board: SlideBoard): readonly SlideLine[];            // filas y columnas completas
export function newlyCompletedLines(before: SlideBoard, after: SlideBoard): readonly SlideLine[];
export function isKeyLine(line: SlideLine, completed: readonly SlideLine[]): boolean;

export function analyzeSlideMove(
  before: SlideBoard, after: SlideBoard, memory: SlideSignalMemory,
): { signals: MoveSignalInput[]; memory: SlideSignalMemory };
export function analyzeSlideBlocked(
  board: SlideBoard, via: "tap" | "key", target: { tile: number } | { direction: SlideDirection },
): MoveSignalInput;
```

Reglas:

- **Posiciones:** índice 0..15, `fila = floor(i / 4)`, `col = i % 4`. La meta de la ficha N (1 a 15) es el índice N - 1. El hueco (0) tiene meta 15 y no cuenta en la distancia.
- **`manhattanDistance(index, tile)`:** `|fila - filaMeta| + |col - colMeta|` para fichas 1 a 15; 0 para el hueco.
- **`boardDistance`:** suma sobre el tablero.
- **`diffMove(before, after)`:** el hueco pasó de `h0` a `h1`; la ficha movida es `before[h1]`, de `h1` a `h0`. Devuelve `null` si los tableros son iguales o difieren en más de dos posiciones.
- **`directionOf`:** según `to - from`: `-4` arriba, `4` abajo, `-1` izquierda, `1` derecha.
- **`isBacktrack(previous, current)`:** verdadero si `previous` existe, `previous.tile === current.tile`, `previous.from === current.to` y `previous.to === current.from`.
- **`completedLines(board)`:** una fila `r` está completa si cada posición `r*4 + c` contiene su ficha meta (la posición 15 contiene 0); una columna `c` igual. Devuelve objetos `{ kind: "row" | "col", index }` con `index` desde 0.
- **`newlyCompletedLines`:** las de `after` que no estaban en `before`.
- **`isKeyLine(line, completed)`:** el orden clásico es `row0, col0, row1, col1, row2, col2, row3, col3`. La línea es clave si todas las que van antes en ese orden están en `completed` (que incluye a `line`).
- **`analyzeSlideMove`:** `info = diffMove`. Si es `null`, no hay señales. Si no, en orden: `tile_moved` con `{ tile, from, to, direction, board_distance }`; `closer_to_goal` o `farther_from_goal` con `{ tile, distance_before, distance_after, board_distance }` (una ficha que se mueve una casilla cambia su distancia en exactamente 1); `backtrack` con `{ tile }` si `isBacktrack(memory.lastMove, info)`; y una `line_completed` por cada línea nueva con `{ line, index (desde 1), key }`. La memoria nueva es `{ lastMove: info }`. Todas con `outcome: "applied"`.
- **`analyzeSlideBlocked`:** `{ action: "move_blocked", outcome: "ignored", payload: { via, tile? | direction? } }`.

### Hooks

**`useChess`** (conserva todos los campos que devuelve y añade `signals: readonly MoveSignal[]`):

- `const signalsApi = useMoveSignals("ajedrez")`.
- Una referencia `latest` con el último `ChessUiState` calculado y otra `memory` con la `ChessSignalMemory`. Las dos se leen y escriben solo dentro de callbacks. El estado inicial se obtiene con `useState(createChessUi)` y la referencia arranca en `null`, tomando `latest.current ?? initial`.
- `tapSquare(sq)`: `prev = latest.current ?? initial`; `next = tapReducer(prev, sq)`. Si `next` es igual a `prev`, no hace nada. Si el historial creció, `analyzeChessMove`. Si no y `illegalAttemptOf(prev.game, prev.selected, sq)` da un intento, `analyzeChessAttempt`. Emite cada entrada con `signalsApi.emit` ignorando los rechazos, actualiza `memory`, la referencia y `setUi(next)`.
- `choosePromotion(piece)`: igual con `promoteReducer`.
- `cancelPromotion()`: `cancelPromotionReducer`, sin señales.
- `reset()`: `createChessUi()`, `signalsApi.startSession()` y memoria vacía.

**`useSlidingPuzzle`** (conserva todos los campos y añade `signals`):

- `const signalsApi = useMoveSignals("quince")`.
- Una referencia `latest` con `PuzzleState` y otra `memory` con `SlideSignalMemory`, con la misma disciplina.
- `tapTile(index)`: `prev`; si `isSolved(prev.board)`, no hace nada (sin señales). `next = applyMove(prev, board => moveTile(board, index))`. Si cambió, `analyzeSlideMove`; si no, y la ficha existe (índice válido y no es el hueco), `analyzeSlideBlocked(prev.board, "tap", { tile })`. Un toque sobre el hueco no emite señal.
- `move(dir)`: igual con `moveByDirection`; si no cambió, `analyzeSlideBlocked(prev.board, "key", { direction: dir })`.
- `reset()`: nuevo tablero, `resetTimer()`, `startSession()` y memoria vacía.

## Data Models

```ts
// types/chess.ts (añadidos)
export type IllegalReason = "still_in_check" | "king_exposed" | "not_a_legal_move";
export interface ChessAttempt { from: Square; to: Square }
export interface ChessSignalMemory { recentErrors: readonly string[] }

// types/slidingPuzzle.ts (añadidos)
export interface SlideMoveInfo { tile: number; from: number; to: number }
export interface SlideLine { kind: "row" | "col"; index: number }   // index desde 0
export interface SlideSignalMemory { lastMove: SlideMoveInfo | null }
```

Los payloads usan solo texto, número, booleano o nulo. No llevan datos personales.

## Correctness Properties

Se verifican con scripts temporales de Node (sin añadir archivos ni dependencias al repo).

### Property 1: Señal base del movimiento legal

Para cualquier movimiento legal de partidas aleatorias, `analyzeChessMove` devuelve primero `legal_move` con la pieza, `from`, `to`, `san` y `ply` correctos, y `outcome: "applied"`.

**Validates: Requirements 1.1, 1.8, 1.9**

### Property 2: Intentos ilegales

Para cualquier posición y selección, `illegalAttemptOf` devuelve un intento si y solo si la casilla tocada no es destino legal, no es pieza propia y no es la seleccionada. `classifyIllegal` devuelve `still_in_check` si el rey está en jaque, `king_exposed` si el movimiento sería válido sin el jaque propio y `not_a_legal_move` en el resto. El juego no cambia por el análisis.

**Validates: Requirements 1.2, 1.8**

### Property 3: Captura

Hay señal `capture` si y solo si el registro del historial tiene `captured !== null`. `en_passant` es verdadero solo en capturas al paso.

**Validates: Requirements 1.3**

### Property 4: Jaque dado y jaque superado

`check_given` aparece si y solo si el rival queda en jaque, con `mate` igual a `statusOf(after).kind === "checkmate"`. `check_escaped` aparece si y solo si el jugador estaba en jaque antes del movimiento.

**Validates: Requirements 1.5, 1.6**

### Property 5: Piezas sin defensa

`undefendedPieces` coincide con un cálculo independiente (recorriendo todas las piezas rivales y propias) en posiciones aleatorias. `piece_left_undefended` se emite si y solo si hay al menos una pieza nueva sin defensa tras el movimiento, y `count` es su cantidad.

**Validates: Requirements 1.4**

### Property 6: Errores repetidos

Dada una serie de claves de error, `repeated_error` se emite si y solo si la clave aparece al menos una vez en las últimas 12, con `times` igual a las apariciones más una. La memoria nunca supera 12 entradas.

**Validates: Requirements 1.7**

### Property 7: Orden y herencia del resultado

Las señales de una acción salen en el orden definido y las derivadas heredan el `outcome` de la base. Elegir o cancelar una promoción no emite señales.

**Validates: Requirements 1.8, 1.9**

### Property 8: Distancia Manhattan y cercanía

`manhattanDistance` coincide con el cálculo directo para las 15 fichas y las 16 posiciones. Tras un movimiento válido, `board_distance` cambia exactamente en 1 y coincide con el cambio de distancia de la ficha movida. `closer_to_goal` aparece si y solo si esa distancia baja, y `farther_from_goal` si sube.

**Validates: Requirements 2.1, 2.2**

### Property 9: Retroceso inmediato

`backtrack` aparece si y solo si la ficha movida es la misma que en el movimiento anterior y vuelve a la casilla de la que salió. Mover la ficha A, luego la B y luego A de vuelta no es retroceso inmediato.

**Validates: Requirements 2.3**

### Property 10: Líneas completas y clave

`newlyCompletedLines` coincide con la diferencia entre las líneas completas antes y después, calculada por fuerza bruta en tableros aleatorios. `key` es verdadero solo cuando todas las líneas anteriores del orden clásico están completas.

**Validates: Requirements 2.4**

### Property 11: Movimientos bloqueados y partida ganada

Tocar una ficha no movible o pulsar una flecha sin ficha emite `move_blocked` con `outcome: "ignored"`. Con la partida ganada, los toques y las flechas no emiten nada. Tocar el hueco no emite nada.

**Validates: Requirements 2.5, 2.6**

### Property 12: Pureza

Los analizadores no modifican sus argumentos y devuelven el mismo resultado para las mismas entradas.

**Validates: Requirements 3.1, 3.3**

### Property 13: Sin regresiones del motor

Tras los cambios, el perft del ajedrez da 20, 400, 8902 y 197281 desde la posición inicial y 48, 2039 y 97862 en Kiwipete, las posiciones 3 y 4 conservan sus resultados, y el motor del 15 conserva sus propiedades. Los reductores del ajedrez devuelven los mismos estados que antes para las mismas secuencias de toques.

**Validates: Requirements 4.1, 4.2**

### Property 14: Sesiones y secuencias

Cada señal emitida por un hook tiene `gameId` correcto, secuencias consecutivas desde 1 en la sesión, y `reset` inicia una sesión nueva con secuencia 1 y memoria vacía.

**Validates: Requirements 1.10, 2.7, 3.4, 3.5**

## Error Handling

- **Rechazos del módulo de señales.** Si `emit` devuelve `{ ok: false }`, el hook lo ignora y la partida continúa. Los analizadores solo entregan entradas válidas, así que no se espera.
- **Entradas inesperadas.** `diffMove` devuelve `null` si los tableros no difieren por un solo movimiento y entonces no se emiten señales. `illegalAttemptOf` devuelve `null` si no hay selección o la partida terminó.
- **Partida terminada.** Los reductores ya ignoran los toques y los analizadores no se invocan.
- **StrictMode.** Los analizadores y los reductores son puros. Las referencias se escriben solo dentro de callbacks.
- **Rendimiento.** El análisis ocurre una vez por jugada o intento y recorre el tablero un número fijo de veces.

## Testing Strategy

El repo no tiene framework de pruebas. Verificación:

1. **Compilación y lint:** `pnpm exec tsc -b`, `pnpm lint` y `pnpm build` sin errores.
2. **Analizadores con scripts temporales** (Node 22 con `--experimental-strip-types`, en `/tmp`, sin archivos nuevos en el repo): propiedades 1 a 12 con partidas aleatorias de ajedrez (miles de posiciones) y tableros aleatorios del 15, con comparación contra cálculos independientes por fuerza bruta.
3. **Regresión:** perft del ajedrez y propiedades del motor del 15, y comparación de los reductores de `useChess` con una copia de referencia del código anterior (obtenida con `git show HEAD:...` o `git stash`) para las mismas secuencias de toques.
4. **Hooks en un navegador real** (Firefox headless, como en tareas anteriores): un componente de prueba temporal en `/tmp` que use `useChess` y `useSlidingPuzzle` y los fuerce con toques reales: jugadas legales, captura, jaque, intento ilegal repetido, pieza sin defensa, movimiento y retroceso en el 15, línea completada y reinicio. También con `React.StrictMode`.
5. **Renderizado de los componentes reales** `ChessGame` y `SlidingPuzzleGame` con `react-dom/server` para confirmar que la interfaz sigue igual.
6. **Búsqueda de restos:** sin `any`, `console.`, `localStorage`, `fetch(`, `useEffect`, `setInterval` ni `setTimeout` en los archivos nuevos o modificados, y `package.json` sin cambios.
