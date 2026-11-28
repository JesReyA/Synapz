# Design Document

## Overview

El diseño repite el patrón ya usado con los otros cuatro juegos: **analizadores puros** en `lib/games/` y un cambio mínimo en cada hook para conectarlos con `useMoveSignals`.

1. **Analizadores puros** (`lib/games/tetrisSignals.ts` y `lib/games/memorySignals.ts`): reciben el estado antes y después y devuelven `MoveSignalInput[]`. Cada detector se exporta por separado y hay una función compuesta por juego. Cada función exportada lleva un comentario breve (qué recibe, qué devuelve, cuándo se usa).
2. **Tetris sin memoria; Memorama con memoria pequeña.** El Tetris se analiza comparando el tablero antes y después de fijar la pieza. El Memorama necesita recordar qué cartas se vieron, así que el analizador recibe y devuelve una `MemoryRecall` inmutable.
3. **Hooks como pegamento.** `useTetris` y `useMemoryGame` calculan el estado siguiente fuera de `setState`, llaman al analizador y emiten con `useMoveSignals`.
4. **Motores intactos.** No se cambia ninguna regla de `lib/games/tetris.ts` ni de `lib/games/memory.ts`.

Decisiones:

1. **Sin efectos secundarios en `setState`.** El estado siguiente se calcula con el último estado guardado en una referencia, se analiza, se emite y luego se llama a `setState(siguiente)`. La referencia solo se lee y escribe dentro de callbacks (regla `react-hooks/refs` del lint). Esto aplica también a los tics de la gravedad del Tetris, que hoy usan `setState(tick)`.
2. **Detectar el fijado comparando el tablero.** Las funciones del motor devuelven un `board` nuevo solo cuando se fija una pieza (mover, rotar o bajar sin fijar conservan la misma referencia del `board`). Por eso `next.board !== prev.board` identifica un fijado sin cambiar el motor, y evita analizar en cada tic.
3. **Memorama con el estado anterior en la referencia.** `flipCard` pasa a leer el estado de la referencia en lugar del `state` capturado por el cierre. Para una acción por evento es lo mismo; si llegaran dos en el mismo evento, la segunda ve la primera.
4. **Las señales no califican.** Las alturas, huecos y conteos son mediciones.

## Architecture

```mermaid
flowchart TD
  UI[TetrisGame / MemoryGame<br/>sin cambios] --> HT[useTetris]
  UI --> HM[useMemoryGame]
  HT --> ET[hardDrop / softDrop / tick<br/>sin cambios]
  HT --> AT[analyzeTetrisAction<br/>lib/games/tetrisSignals.ts]
  HM --> EM[flip / resolveMismatch<br/>sin cambios]
  HM --> AM[analyzeMemoryFlip<br/>lib/games/memorySignals.ts]
  HT --> MS[useMoveSignals]
  HM --> MS
  MS --> LIB[lib/moveSignals.ts]
```

Flujo de una pieza en el Tetris: la acción (`hard`, `soft` o el tic de gravedad) lee el estado de la referencia, calcula el siguiente con la función del motor y, si el `board` cambió, llama a `analyzeTetrisAction(prev, next, via)` y emite. Luego actualiza la referencia y `setState`.

Flujo de un turno en el Memorama: `flipCard(index)` lee el estado, calcula `flip`, y si cambió llama a `analyzeMemoryFlip(prev, next, index, memory)`, emite, guarda la memoria nueva y actualiza el estado.

## Components and Interfaces

### Archivos (bajo `frontend/web/src/`)

| Archivo | Cambio |
|---|---|
| `types/tetris.ts` | Añadir `TetrisVia`. |
| `types/memory.ts` | Añadir `MemoryRecall` y `MemoryTurn`. |
| `lib/games/tetrisSignals.ts` | Nuevo. Analizadores del Tetris. |
| `lib/games/memorySignals.ts` | Nuevo. Analizadores del Memorama. |
| `hooks/useTetris.ts` | Conectar con `useMoveSignals("tetris")`, devolver `signals`. |
| `hooks/useMemoryGame.ts` | Conectar con `useMoveSignals("memorama")`, devolver `signals`. |
| `Synapz/ARCHITECTURE.md` | Documentar las señales de ambos juegos. |

No cambian `lib/games/tetris.ts`, `lib/games/memory.ts`, los componentes de interfaz, `lib/moveSignals.ts`, `types/moveSignals.ts` ni `hooks/useMoveSignals.ts`.

### Tetris: `lib/games/tetrisSignals.ts`

```ts
export const RISK_HEIGHT = 16;                 // altura desde la cual hay riesgo (ROWS - 4)

/** Medición del tablero (sin la pieza activa). */
export function columnHeights(board: TetrisState["board"]): number[];   // altura de cada columna
export function stackHeight(board: TetrisState["board"]): number;        // la mayor altura
export function countHoles(board: TetrisState["board"]): number;         // celdas vacías cubiertas

/** ¿La acción fijó una pieza? Compara la referencia del tablero. */
export function didLock(prev: TetrisState, next: TetrisState): boolean;

/** Detectores individuales. */
export function detectHardDrop(prev: TetrisState, via: TetrisVia): MoveSignalInput | null;
export function describeLock(prev: TetrisState, next: TetrisState, via: TetrisVia): MoveSignalInput;
export function detectLinesCleared(prev: TetrisState, next: TetrisState): MoveSignalInput | null;
export function detectHolesCreated(prev: TetrisState, next: TetrisState): MoveSignalInput | null;
export function detectHeightChange(prev: TetrisState, next: TetrisState): MoveSignalInput | null;

/** Compuesto: lo que invoca el hook. Devuelve [] si la acción no fijó una pieza. */
export function analyzeTetrisAction(prev: TetrisState, next: TetrisState, via: TetrisVia): MoveSignalInput[];
```

Reglas:

- **`columnHeights`:** para cada columna, `ROWS - r` donde `r` es la fila de la celda ocupada más alta; 0 si la columna está vacía.
- **`stackHeight`:** el máximo de `columnHeights`.
- **`countHoles`:** por columna, las celdas vacías que están por debajo de la primera celda ocupada.
- **`didLock`:** `prev !== next && prev.board !== next.board`.
- **`detectHardDrop`:** si `via === "hard_drop"`, `{ action: "hard_drop", payload: { piece: prev.active.kind, rows: ghostRow(prev) - prev.active.row } }` (usa `ghostRow` del motor). Si no, `null`.
- **`describeLock`:** `{ action: "piece_locked", payload: { piece, via, rotation, col, row, game_over } }`. `piece`, `rotation` y `col` salen de `prev.active`; `row` es `ghostRow(prev)` si `via === "hard_drop"` y `prev.active.row` en los otros casos; `game_over` es `next.status === "over"`.
- **`detectLinesCleared`:** con `cleared = next.lines - prev.lines`, si es mayor que 0, `{ action: "lines_cleared", payload: { count: cleared, multiple: cleared > 1, lines_total: next.lines, level: prev.level } }`.
- **`detectHolesCreated`:** con `before = countHoles(prev.board)` y `after = countHoles(next.board)`, si `after > before`, `{ action: "holes_created", payload: { count: after - before, total: after } }`.
- **`detectHeightChange`:** con `before = stackHeight(prev.board)` y `after = stackHeight(next.board)`, si `after > before` devuelve `height_increased` y si `after < before`, `height_decreased`, con `{ before, after, risk: after >= RISK_HEIGHT }`.
- **`analyzeTetrisAction`:** si `!didLock`, `[]`. Si no: `detectHardDrop`, `describeLock`, `detectLinesCleared`, `detectHolesCreated`, `detectHeightChange`, filtrando los `null`. Todas con `outcome: "applied"`.

### Memorama: `lib/games/memorySignals.ts`

```ts
export function createRecall(): MemoryRecall;                      // { seen: [], pendingFirst: null }
export function wasSeen(recall: MemoryRecall, index: number): boolean;
export function twinOf(cards: readonly MemoryCard[], index: number): number;   // índice de la gemela

/** Describe el turno al voltear la carta `index`. Devuelve null si es el primer volteo o el motor lo ignoró. */
export function describeTurn(prev: MemoryState, next: MemoryState, index: number, recall: MemoryRecall): MemoryTurn | null;

/** Detectores individuales sobre la descripción del turno. */
export function detectPairFound(turn: MemoryTurn, next: MemoryState): MoveSignalInput | null;
export function detectPairRecalled(turn: MemoryTurn): MoveSignalInput | null;
export function detectMiss(turn: MemoryTurn, next: MemoryState): MoveSignalInput | null;   // miss_new_cards o miss_repeated_card

/** Compuesto: lo que invoca el hook. */
export function analyzeMemoryFlip(
  prev: MemoryState, next: MemoryState, index: number, recall: MemoryRecall,
): { signals: MoveSignalInput[]; recall: MemoryRecall };
```

Reglas:

- **Primer volteo (`prev.firstPick === null` y `next !== prev`):** no hay turno completo. La memoria nueva guarda `pendingFirst = { index, seenBefore: wasSeen(recall, index) }` y añade `index` a `seen`. No hay señales.
- **Segundo volteo (`prev.firstPick !== null` y `next !== prev`):** `firstIndex = prev.firstPick`, `firstSeenBefore = recall.pendingFirst?.seenBefore ?? false`, `secondSeenBefore = wasSeen(recall, index)` (antes de añadir `index`), `knownPair = wasSeen(recall, twinOf(prev.cards, firstIndex))` (la gemela de la primera carta, vista antes de este volteo), `matched = next.cards[index].matched`. La memoria nueva añade `index` a `seen` y pone `pendingFirst = null`. Si hubo pareja, esas cartas ya no se usarán.
- **`describeTurn`:** devuelve `{ firstIndex, secondIndex, symbol, matched, firstSeenBefore, secondSeenBefore, knownPair }` en el segundo volteo y `null` en el primero o si `prev === next`.
- **`detectPairFound`:** si `turn.matched`, `{ action: "pair_found", payload: { symbol: turn.symbol, attempts: next.attempts, pairs: next.pairsFound } }`.
- **`detectPairRecalled`:** si `turn.matched && turn.secondSeenBefore`, `{ action: "pair_recalled", payload: { symbol, first_seen_before: turn.firstSeenBefore } }`.
- **`detectMiss`:** si `!turn.matched`: si ni la primera ni la segunda carta se habían visto, `{ action: "miss_new_cards", payload: { attempts: next.attempts } }`; si no, `{ action: "miss_repeated_card", payload: { seen: (firstSeenBefore ? 1 : 0) + (secondSeenBefore ? 1 : 0), known_pair: turn.knownPair, attempts: next.attempts } }`.
- **`analyzeMemoryFlip`:** si `prev === next`, `{ signals: [], recall }`. Actualiza la memoria como se describió. Las señales del segundo volteo, en orden: `detectPairFound`, `detectPairRecalled` y `detectMiss`, filtrando los `null`. Todas con `outcome: "applied"`.
- `seen` guarda índices sin repetir. El motor deja las parejas encontradas fuera de juego, así que no hace falta limpiarlos.

### Hooks

**`useTetris`** (conserva todos los campos y añade `signals: readonly MoveSignal[]`):

- `const signalsApi = useMoveSignals("tetris")`. Estado inicial con `useState(createTetris)` (guarda `initial`) y una referencia `latest` (`useRef<TetrisState | null>`) leída solo en callbacks.
- Un helper `play(next: (s: TetrisState) => TetrisState, via?: TetrisVia)`: `prev = latest.current ?? initial`; `result = next(prev)`; si `result === prev` no hace nada; si `via` está definido y `didLock(prev, result)`, emite `analyzeTetrisAction(prev, result, via)`; luego actualiza la referencia y `setState(result)`.
- `left`, `right`, `rotateCw`, `rotateCcw` y `togglePause` usan `play` sin `via`. `soft` usa `via: "soft_drop"` y `hard` usa `via: "hard_drop"`.
- El tic de la gravedad (el `setInterval` del efecto que ya existe) llama a `play(tick, "gravity")` en lugar de `setState(tick)`. El efecto y sus dependencias no cambian de forma salvo por incluir `play` (estable).
- `reset`: nuevo estado, `setSession(n => n + 1)` como hoy, actualiza la referencia y `signalsApi.startSession()`.

**`useMemoryGame`** (conserva todos los campos y añade `signals`):

- `const signalsApi = useMoveSignals("memorama")`. Estado inicial con `useState(() => createMemory("facil"))` y referencias `latest` (estado) y `recall` (`MemoryRecall`), solo en callbacks.
- `flipCard(index)`: `prev = latest.current ?? initial`; `next = flip(prev, index)`; si `next === prev`, nada; si no, `analyzeMemoryFlip(prev, next, index, recall)`, emite, guarda la memoria nueva, actualiza la referencia, `setStarted(true)` y `setState(next)`.
- El efecto de la espera del par fallido: el temporizador llama a `resolveMismatch` sobre la referencia y actualiza el estado y la referencia (sin señales).
- `start(level)` (usado por `changeDifficulty` y `reset`): nuevo estado, `setStarted(false)`, `resetTimer()`, memoria vacía y `signalsApi.startSession()`.

## Data Models

```ts
// types/tetris.ts (añadido)
export type TetrisVia = "hard_drop" | "soft_drop" | "gravity";

// types/memory.ts (añadidos)
export interface MemoryRecall {
  /** Índices de las cartas que ya se voltearon en turnos anteriores o en el primer volteo del turno actual. */
  seen: readonly number[];
  /** Primer volteo del turno en curso. */
  pendingFirst: { index: number; seenBefore: boolean } | null;
}
export interface MemoryTurn {
  firstIndex: number;
  secondIndex: number;
  symbol: number;
  matched: boolean;
  firstSeenBefore: boolean;
  secondSeenBefore: boolean;
  knownPair: boolean;
}
```

Los payloads usan solo texto, número, booleano o nulo.

## Correctness Properties

Se verifican con scripts temporales de Node (sin añadir archivos ni dependencias al repo).

### Property 1: Mediciones del tablero

`columnHeights`, `stackHeight` y `countHoles` coinciden con un cálculo independiente (por columnas y por filas) en tableros aleatorios y en casos fijos (tablero vacío: 0; una celda en el fondo: altura 1 y 0 huecos; una celda suelta con otra debajo vacía: 1 hueco).

**Validates: Requirements 1.4, 1.5**

### Property 2: Fijado y orden de señales

`analyzeTetrisAction` solo devuelve señales si la acción fijó una pieza (`next.board !== prev.board`). Mover, rotar, pausar y bajar sin fijar no emiten. Las señales salen en el orden definido, todas con `outcome: "applied"`.

**Validates: Requirements 1.1, 1.6, 1.7**

### Property 3: Caída rápida

`hard_drop` aparece si y solo si `via === "hard_drop"`, con `rows` igual a la distancia real recorrida, y va antes de `piece_locked`.

**Validates: Requirements 1.2, 1.7**

### Property 4: Líneas

`lines_cleared` aparece si y solo si `next.lines > prev.lines`, con `count` igual a la diferencia (de 1 a 4), `multiple` coherente, `lines_total` y `level` iguales a los del estado.

**Validates: Requirements 1.3**

### Property 5: Huecos y altura

`holes_created` aparece si y solo si hay más huecos después que antes, con `count` y `total` correctos. `height_increased` o `height_decreased` aparece si y solo si cambia la altura del montón, con `risk` igual a `after >= 16`. Una limpieza de líneas con huecos debajo puede reducir los huecos y no emite `holes_created`.

**Validates: Requirements 1.4, 1.5**

### Property 6: Pieza fijada

`piece_locked` lleva la pieza, la rotación y la columna de la pieza activa anterior, `row` igual a `ghostRow` en la caída rápida, `via` correcto y `game_over` verdadero solo si el estado siguiente es `over`.

**Validates: Requirements 1.1**

### Property 7: Aciertos del Memorama

En una partida completa simulada, `pair_found` se emite exactamente una vez por pareja con `pairs` creciente de 1 al total y `attempts` igual al estado. `pair_recalled` aparece si y solo si la segunda carta ya se había visto en un turno anterior, y `first_seen_before` es correcto.

**Validates: Requirements 2.1, 2.2**

### Property 8: Fallos del Memorama

Un fallo emite exactamente una señal: `miss_new_cards` si ninguna de las dos cartas se había visto, `miss_repeated_card` si alguna sí, con `seen` entre 1 y 2 y `known_pair` correcto según un cálculo independiente.

**Validates: Requirements 2.3, 2.4**

### Property 9: Primer volteo y acciones ignoradas

El primer volteo de cada turno, los volteos ignorados por el motor y ocultar el par fallido no emiten. La memoria registra cada carta como vista una sola vez.

**Validates: Requirements 2.5, 2.6**

### Property 10: Pureza

Los analizadores no modifican sus argumentos y devuelven el mismo resultado para las mismas entradas.

**Validates: Requirements 3.1, 3.3**

### Property 11: Sin regresiones

Para las mismas secuencias de acciones, `TetrisState` y `MemoryState` (con `started` y `locked`) son idénticos a los de la versión anterior de los hooks, y las propiedades de los motores (líneas, puntuación, bolsa de 7, rotación; baraja, pares y bloqueo) siguen iguales.

**Validates: Requirements 4.1, 4.2, 4.4**

### Property 12: Sesiones y secuencias

Cada señal emitida por un hook tiene el `gameId` correcto y secuencias consecutivas desde 1 en la sesión, y el reinicio (y el cambio de nivel en el Memorama) inicia una sesión nueva con secuencia 1 y memoria vacía.

**Validates: Requirements 1.8, 2.7, 3.5, 3.6**

## Error Handling

- **Rechazos del módulo de señales.** Si `emit` devuelve `{ ok: false }`, el hook lo ignora y la partida continúa.
- **Acciones ignoradas por el motor.** Si el motor devuelve la misma referencia, no hay análisis ni señales.
- **Estados terminales.** Con el Tetris en `over` o `paused` y el Memorama ganado, el motor ignora las acciones y no hay señales.
- **Tic de gravedad sobre un estado ya cambiado.** El tic lee la referencia más reciente, así que nunca analiza un estado obsoleto.
- **StrictMode.** Los analizadores son puros y las referencias se escriben solo dentro de callbacks.
- **Rendimiento.** El Tetris analiza una vez por pieza fijada (tres recorridos del tablero de 200 celdas) y el Memorama una vez por segundo volteo.

## Testing Strategy

El repo no tiene framework de pruebas. Verificación:

1. **Compilación y lint:** `pnpm exec tsc -b`, `pnpm lint` y `pnpm build` sin errores.
2. **Analizadores con scripts temporales** (Node 22 con `--experimental-strip-types`, en `/tmp`): propiedades 1 a 10 con miles de partidas aleatorias de Tetris (jugadores aleatorios y "con tendencia a limpiar líneas") y partidas completas de Memorama con jugadores con y sin memoria, comparando con cálculos independientes.
3. **Regresión:** comparación de los estados de los hooks con la versión anterior (`git show HEAD:...`) para secuencias aleatorias de acciones (para el Tetris, incluyendo tics de gravedad), y propiedades de los motores sin cambios.
4. **Hooks en un navegador real** (Firefox headless por WebDriver BiDi): un componente de prueba temporal que use `useTetris` y `useMemoryGame`, con y sin `React.StrictMode`, con la gravedad real del Tetris (el intervalo corre solo) y turnos reales de Memorama con la espera de 900 ms.
5. **Interfaz real:** el bundle de producción con ambos juegos abiertos desde Retos y jugados con teclado y clics reales, sin errores en consola.
6. **Medición de costo** de los analizadores en el peor caso de cada juego.
7. **Búsqueda de restos:** sin `any`, `console.`, `localStorage`, `fetch(` ni efectos, temporizadores o listeners nuevos (el efecto de la gravedad y el de la espera ya existen), y `package.json` sin cambios.
