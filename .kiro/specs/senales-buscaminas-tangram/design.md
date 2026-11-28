# Design Document

## Overview

El diseño repite el patrón ya usado con Ajedrez y Juego del 15: **analizadores puros** en `lib/games/` y un cambio mínimo en cada hook para conectarlos con `useMoveSignals`.

1. **Analizadores puros** (`lib/games/minesweeperSignals.ts` y `lib/games/tangramSignals.ts`): reciben el estado antes y después de una acción y devuelven `MoveSignalInput[]`. Cada detector se exporta por separado y hay una función compuesta por juego.
2. **Sin memoria entre jugadas.** A diferencia del ajedrez (errores repetidos), estos analizadores no necesitan recordar jugadas anteriores: el Buscaminas deduce desde el tablero y el Tangram compara la pieza antes y después.
3. **Hooks como pegamento.** `useMinesweeper` y `useTangram` calculan el estado siguiente fuera de `setState`, llaman al analizador y emiten con `useMoveSignals`.
4. **Motores intactos.** No se cambia ninguna regla de `lib/games/minesweeper.ts` ni de `lib/games/tangram.ts`. Las utilidades que el analizador del Tangram necesita (geometría de polígonos) viven en el propio archivo del analizador.

Decisiones:

1. **Sin efectos secundarios en `setState`.** Igual que en el ajedrez, el estado siguiente se calcula con el último estado guardado en una referencia, se analiza, se emite y luego se llama a `setState(siguiente)`. La referencia solo se lee y escribe dentro de callbacks, como exige la regla `react-hooks/refs` del lint.
2. **Deducción lógica ligera (Buscaminas).** Se usan tres reglas sobre los números revelados, repetidas hasta que no haya cambios: casilla cumplida (todas las vecinas ocultas son seguras), casilla saturada (todas las vecinas ocultas son minas) y regla de subconjunto (si las vecinas ocultas de un número A están contenidas en las de otro número B, la diferencia queda determinada por la resta de sus números restantes). Es suficiente para clasificar las jugadas habituales y es rápida. No es un solucionador completo: una jugada que solo se deduce con razonamiento más profundo se marcará como adivinanza.
3. **Arrastre en el Tangram con registro mínimo.** Durante el arrastre el hook solo guarda, en una referencia, la pieza, su posición inicial y el desborde máximo. El análisis geométrico corre una vez, al soltar.
4. **Geometría propia y mínima.** Las piezas del Tangram son polígonos convexos, así que el área de solapamiento se calcula con recorte de Sutherland-Hodgman y la fórmula del polígono (sin librerías).
5. **Las señales no califican.** El error de ajuste, el área y el desborde son mediciones.

## Architecture

```mermaid
flowchart TD
  UI[MinesweeperGame / TangramGame / TangramBoard<br/>sin cambios] --> HM[useMinesweeper]
  UI --> HT[useTangram]
  HM --> EM[reveal / toggleFlag<br/>sin cambios]
  HM --> AM[analyzeMineAction<br/>lib/games/minesweeperSignals.ts]
  HT --> ET[snap / clampToBoard / matchPieces<br/>sin cambios]
  HT --> AT[analyzeTangramAction<br/>lib/games/tangramSignals.ts]
  HM --> MS[useMoveSignals]
  HT --> MS
  MS --> LIB[lib/moveSignals.ts]
```

Flujo de un clic en el Buscaminas:

1. `open(index)` o `flag(index)` lee el estado anterior de la referencia y calcula el siguiente con `reveal` o `toggleFlag`.
2. Si el estado cambió, `analyzeMineAction(prev, next, index, kind)` devuelve las entradas.
3. Cada entrada se pasa a `emit`; la referencia y el estado de React se actualizan.

Flujo de un arrastre en el Tangram:

1. En cada `movePiece` el hook actualiza la posición como hoy y, en la primera llamada del gesto, guarda en una referencia la pieza y su posición inicial. Con cada movimiento calcula el desborde bruto de la posición pedida (antes de ajustarla al tablero) y conserva el máximo.
2. En `dropPiece` se calcula la posición final como hoy, se llama a `analyzeTangramAction` con la posición inicial del gesto, las piezas finales y el desborde máximo, y se emiten las señales. Se limpia el registro del gesto.
3. Las acciones de teclado (`nudge`, `rotate`, `flip`) hacen lo mismo en un solo paso.

## Components and Interfaces

### Archivos (bajo `frontend/web/src/`)

| Archivo | Cambio |
|---|---|
| `types/minesweeper.ts` | Añadir `MineDeduction` y `MineActionKind`. |
| `types/tangram.ts` | Añadir `TangramVia`. |
| `lib/games/minesweeperSignals.ts` | Nuevo. Deducción lógica y analizadores del Buscaminas. |
| `lib/games/tangramSignals.ts` | Nuevo. Geometría auxiliar y analizadores del Tangram. |
| `hooks/useMinesweeper.ts` | Conectar con `useMoveSignals("buscaminas")`, devolver `signals`. |
| `hooks/useTangram.ts` | Conectar con `useMoveSignals("tangram")`, devolver `signals`. |
| `Synapz/ARCHITECTURE.md` | Documentar las señales de ambos juegos. |

No cambian `lib/games/minesweeper.ts`, `lib/games/tangram.ts`, los componentes de interfaz, `lib/moveSignals.ts`, `types/moveSignals.ts` ni `hooks/useMoveSignals.ts`.

### Buscaminas: `lib/games/minesweeperSignals.ts`

```ts
export const FLAG_SIGNAL_ACTIONS: readonly string[];            // opcional, solo documentación

/** Casillas deducibles con certeza a partir de los números revelados. Las banderas no cuentan. */
export function deduceCells(state: MineState): MineDeduction;   // { safe: ReadonlySet<number>; mines: ReadonlySet<number> }

export function positionOf(state: Pick<MineState, "cols">, index: number): { row: number; col: number }; // desde 1

/** Detectores individuales. Reciben el estado anterior y el siguiente. */
export function describeReveal(prev: MineState, next: MineState, index: number): MoveSignalInput;  // safe_reveal o mine_hit
export function detectZoneExpansion(prev: MineState, next: MineState, index: number): MoveSignalInput | null;
export function describeFlag(next: MineState, index: number): MoveSignalInput | null;               // flag_correct / flag_wrong
export function detectGuess(prev: MineState, next: MineState, index: number, kind: MineActionKind): MoveSignalInput | null;

/** Compuesto: lo que invoca el hook. Devuelve [] si el motor ignoró la acción o se quitó una bandera. */
export function analyzeMineAction(
  prev: MineState, next: MineState, index: number, kind: MineActionKind,
): MoveSignalInput[];
```

Reglas:

- **`positionOf`:** `row = floor(index / cols) + 1`, `col = index % cols + 1`.
- **`deduceCells(state)`:** parte de los números revelados con vecinas ocultas. Para cada casilla revelada con `adjacent > 0`, el conjunto `U` son sus vecinas no rereveladas, sin tener en cuenta las banderas. Mantiene `safe` y `mines` conocidos. Reglas repetidas hasta el punto fijo: (1) con `r = adjacent - |U ∩ mines|` y `U' = U - safe - mines`: si `r === 0`, todo `U'` es seguro; si `r === |U'|`, todo `U'` son minas. (2) Subconjunto: para dos restricciones `A ⊆ B` (sobre `U'`), con `rB - rA` minas en `B - A`: si es 0, `B - A` es seguro; si es `|B - A|`, todo `B - A` son minas. Para acotar el costo, solo se comparan restricciones cuyos centros estén a distancia de Chebyshev menor o igual que 2. Las casillas reveladas con `adjacent === 0` no aportan restricciones. Si hay una contradicción (r negativo o mayor que `|U'|`), la restricción se ignora.
- **`describeReveal`:** si `next.explodedIndex === index` devuelve `{ action: "mine_hit", payload: { row, col } }`. Si no, `{ action: "safe_reveal", payload: { row, col, adjacent: next.cells[index].adjacent, revealed: next.revealedCount - prev.revealedCount } }`.
- **`detectZoneExpansion`:** si `next.cells[index].adjacent === 0`, no hubo mina y `next.revealedCount - prev.revealedCount > 1`, devuelve `{ action: "zone_expanded", payload: { row, col, cells: delta } }`.
- **`describeFlag`:** con la casilla ahora marcada y `prev` en juego, `flag_correct` si `next.cells[index].mine`, `flag_wrong` si no. Devuelve `null` si `prev.status === "ready"` (minas aún sin colocar) o si la bandera se quitó.
- **`detectGuess`:** devuelve `null` si `prev.status === "ready"`. Para `reveal`: `deduceCells(prev).safe.has(index)` → no es adivinanza; si no, `{ action: "guess_move", payload: { kind: "reveal", row, col, lucky: !next.cells[index].mine } }`. Para `flag`: si `deduceCells(prev).mines.has(index)` no es adivinanza; si no, `lucky = next.cells[index].mine`. Una bandera quitada no es una jugada que evaluar.
- **`analyzeMineAction`:** si `prev === next` devuelve `[]`. Para `reveal`: `describeReveal`, `detectZoneExpansion`, `detectGuess`. Para `flag`: `describeFlag` y `detectGuess` (si `describeFlag` devuelve `null`, no hay señales). Todas con `outcome: "applied"`.

### Tangram: `lib/games/tangramSignals.ts`

```ts
export const IMPROVEMENT_EPSILON = 0.05;
export const OVERLAP_EPSILON = 0.02;

/** Geometría auxiliar (polígonos convexos). */
export function polygonArea(points: readonly Point[]): number;
export function intersectionArea(a: readonly Point[], b: readonly Point[]): number;   // Sutherland-Hodgman

/** Medición. */
export function fitError(piece: TanPlacement, figure: TangramFigure): number;        // distancia al hueco compatible más cercano
export function boardOverflow(piece: TanPlacement): number;                          // cuánto se sale de BOARD_AREA (0 si cabe)
export function overlapsOf(pieces: readonly TanPlacement[], pieceId: string): { id: string; area: number }[];

/** Detectores individuales. */
export function describeMove(piece: TanPlacement, via: TangramVia): MoveSignalInput;
export function detectAlignment(before: TanPlacement, after: TanPlacement, figure: TangramFigure): MoveSignalInput | null;
export function detectNewOverlap(beforeAll: readonly TanPlacement[], afterAll: readonly TanPlacement[], pieceId: string): MoveSignalInput | null;
export function detectOutOfBounds(piece: TanPlacement, via: TangramVia, overflow: number): MoveSignalInput | null;
export function detectFixed(beforeAll: readonly TanPlacement[], afterAll: readonly TanPlacement[], figure: TangramFigure): MoveSignalInput[];

/** Compuesto: lo que invoca el hook. */
export function analyzeTangramAction(args: {
  figure: TangramFigure;
  beforePiece: TanPlacement;                 // la pieza antes del gesto o de la acción
  after: readonly TanPlacement[];            // todas las piezas después
  via: TangramVia;
  overflow: number;                          // desborde bruto máximo del gesto (>= 0)
}): MoveSignalInput[];
```

Reglas:

- **`polygonArea`:** fórmula del polígono (valor absoluto).
- **`intersectionArea`:** recorta el polígono `a` con cada arista de `b` (convexos, mismo sentido tras normalizar el orden) y devuelve el área del resultado; 0 si no hay intersección.
- **`fitError(piece, figure)`:** para cada hueco de `figure.solution` del mismo tipo, mide `d = max(max over vértices de la pieza de la distancia mínima a un vértice del hueco, max over vértices del hueco de la distancia mínima a un vértice de la pieza)`, y devuelve el mínimo `d`. Coincide con la condición de `matchPieces`: una pieza está bien colocada si `fitError <= 0.2`. Sin huecos del tipo, devuelve `Infinity` (no ocurre con las figuras actuales).
- **`boardOverflow(piece)`:** el mayor valor entre lo que el polígono se pasa por cada lado de `BOARD_AREA`.
- **`overlapsOf`:** piezas con `intersectionArea > OVERLAP_EPSILON` con la pieza dada, de mayor a menor área.
- **`describeMove`:** `{ action: "piece_moved", payload: { piece: id, kind, via, x, y, rotation, flipped } }` con `x` e `y` a 2 decimales.
- **`detectAlignment`:** con `eb = fitError(before)` y `ea = fitError(after)`: si `eb - ea > IMPROVEMENT_EPSILON` devuelve `alignment_improved`; si `ea - eb > IMPROVEMENT_EPSILON`, `alignment_worsened`; si no, `null`. Payload `{ piece, kind, error_before, error_after }` a 2 decimales (`Infinity` se informa como `null`).
- **`detectNewOverlap`:** `prev = overlapsOf(beforeAll, id)` y `now = overlapsOf(afterAll, id)`. Si hay en `now` alguna pieza que no estaba en `prev`, devuelve `{ action: "piece_overlap", payload: { piece, with: <de mayor área en now>, area (2 decimales), count: now.length } }`.
- **`detectOutOfBounds`:** si `overflow > 0.01` devuelve `{ action: "out_of_bounds", payload: { piece, via, overflow (2 decimales) } }`. El valor 0.01 absorbe errores de redondeo.
- **`detectFixed`:** `matchPieces(beforeAll)` y `matchPieces(afterAll)`; por cada id en `after` que no está en `before`, `{ action: "piece_fixed", payload: { piece, kind, matched_count: after.size, complete: after.size === figure.solution.length } }`.
- **`analyzeTangramAction`:** arma `afterPiece` (la pieza de `after` con el id de `beforePiece`), `beforeAll` (como `after` pero con `beforePiece`), y emite en orden: `piece_moved` solo si la pieza cambió (posición, giro o volteo, con tolerancia 1e-9); `detectAlignment`, `detectNewOverlap`, `detectOutOfBounds` (con `overflow`) y `detectFixed`. Todas con `outcome: "applied"`.

### Hooks

**`useMinesweeper`** (conserva todos los campos y añade `signals: readonly MoveSignal[]`):

- `const signalsApi = useMoveSignals("buscaminas")`. Estado inicial con `useState(() => createMineState("facil"))`, referencia `latest` (`useRef<MineState | null>`) usada solo dentro de callbacks.
- `open(index)`: `prev = latest.current ?? initial`; `kind = flagMode ? "flag" : "reveal"`; `next = flagMode ? toggleFlag(prev, index) : reveal(prev, index)`. Si `next !== prev`, `analyzeMineAction(prev, next, index, kind)` y se emiten las entradas. Luego `latest.current = next; setState(next)`.
- `flag(index)`: igual con `toggleFlag` y `kind = "flag"`.
- `changeDifficulty` y `reset`: nuevo estado, `resetTimer()`, `signalsApi.startSession()` y se actualiza la referencia. `toggleFlagMode` no cambia.

**`useTangram`** (conserva todos los campos y añade `signals`):

- `const signalsApi = useMoveSignals("tangram")`. Piezas iniciales con `useState(initialLayout)`, referencia `latest` con el último arreglo de piezas y referencia `drag` con `{ id, start: TanPlacement, overflow: number } | null`, siempre dentro de callbacks.
- `movePiece(id, x, y)`: igual que hoy (si la figura está completa no hace nada), pero calcula antes el desborde bruto de la posición pedida con `boardOverflow` (sobre `{ ...p, x, y }` sin ajustar) y actualiza `drag` (si no hay gesto o es de otra pieza, lo crea con la pieza actual como `start`; si no, conserva el máximo). No emite señales.
- `dropPiece(id)`: con la figura ya completa el juego ignora la suelta y no cambia las piezas. Si hay un gesto de arrastre de esa pieza, el hook emite igualmente las señales del gesto (analizando las piezas actuales frente a `drag.start`, sin llamar a `setPieces`) y limpia el gesto: así la última pieza que completa la figura durante el arrastre sí emite `piece_fixed` con `complete: true`. Si no hay gesto, no hace nada. Con la figura sin completar, el resultado de piezas es el mismo que hoy. Se calcula `final = clampToBoard(snap(p))`, el desborde máximo entre `drag.overflow` y `boardOverflow(snap(p))`, y se llama a `analyzeTangramAction({ figure, beforePiece: drag?.start ?? p, after: piezasSiguientes, via: "drag", overflow })`. Se emiten las entradas y se limpia `drag`.
- `nudge`, `rotate`, `flip`: el resultado es el mismo que hoy. El desborde se calcula sobre el candidato antes de `clampToBoard` (`boardOverflow(snap({...}))` para `nudge`, `boardOverflow({...rotación})` para `rotate`, `boardOverflow({...volteo})` para `flip`). `flip` sobre una pieza que no es el paralelogramo no cambia nada y no emite. Se pasa `beforePiece` = la pieza antes de la acción y `via` = `"nudge"`, `"rotate"` o `"flip"`.
- Todas las acciones siguen marcando `started` como hoy, aunque no cambie la pieza (se conserva el comportamiento actual de `update`).
- `resetBoard` y `chooseFigure`: igual que hoy, más `signalsApi.startSession()` y `drag = null`.
- Con la figura completa, las acciones siguen ignorándose y no emiten.

## Data Models

```ts
// types/minesweeper.ts (añadidos)
export type MineActionKind = "reveal" | "flag";
export interface MineDeduction { safe: ReadonlySet<number>; mines: ReadonlySet<number> }

// types/tangram.ts (añadido)
export type TangramVia = "drag" | "nudge" | "rotate" | "flip";
```

Los payloads usan solo texto, número, booleano o nulo.

## Correctness Properties

Se verifican con scripts temporales de Node (sin añadir archivos ni dependencias al repo).

### Property 1: Deducción correcta

En tableros aleatorios en cualquier punto de una partida, toda casilla de `deduceCells(state).safe` no tiene mina y toda casilla de `deduceCells(state).mines` tiene mina. Las banderas del jugador no cambian el resultado.

**Validates: Requirements 1.5**

### Property 2: Señales de revelación

Para cada revelación aceptada: sin mina, la primera señal es `safe_reveal` con `row`, `col`, `adjacent` y `revealed` correctos; con mina, es `mine_hit` y no hay `safe_reveal`. `zone_expanded` aparece si y solo si la casilla tiene 0 minas vecinas y se revelaron más de una casilla, con `cells` igual a lo revelado.

**Validates: Requirements 1.1, 1.2, 1.3**

### Property 3: Banderas

Al colocar una bandera con la partida en curso, la señal es `flag_correct` si la casilla tiene mina y `flag_wrong` si no. Quitar una bandera no emite nada. Las banderas antes de la primera revelación no emiten nada.

**Validates: Requirements 1.4, 1.6, 1.8**

### Property 4: Adivinanza

`guess_move` se emite si y solo si la partida no está en su primera revelación y la casilla no está en `deduceCells(prev).safe` (al revelar) ni en `deduceCells(prev).mines` (al marcar). `lucky` coincide con la mina real. La primera revelación nunca emite `guess_move`.

**Validates: Requirements 1.5, 1.6**

### Property 5: Orden y herencia

Las señales del Buscaminas salen en el orden definido, todas con `outcome: "applied"`, y una acción ignorada por el motor no emite nada.

**Validates: Requirements 1.7, 1.8**

### Property 6: Geometría

`intersectionArea` coincide con una estimación independiente (muestreo en rejilla fina) en pares de piezas aleatorios con tolerancia 0.02, es simétrica, vale 0 para piezas separadas, y el área de una pieza consigo misma es su área. `fitError` es 0 para una pieza colocada exactamente en un hueco de su tipo, crece al desplazarla y `fitError <= 0.2` equivale a que `matchPieces` la considere bien colocada (si no hay otra pieza que ocupe ese hueco).

**Validates: Requirements 2.2, 2.3, 2.5**

### Property 7: Alineación

`alignment_improved` aparece si y solo si `fitError` baja más de 0.05, y `alignment_worsened` si sube más de 0.05. Un movimiento de menos de 0.05 no emite ninguna de las dos.

**Validates: Requirements 2.2**

### Property 8: Solapamiento y límites

`piece_overlap` aparece si y solo si la acción crea un solapamiento nuevo (área común mayor que 0.02) con la pieza movida. `out_of_bounds` aparece si y solo si el desborde máximo supera 0.01, con `overflow` igual al valor medido.

**Validates: Requirements 2.3, 2.4**

### Property 9: Pieza fijada

`piece_fixed` se emite por cada pieza que pasa de no estar a estar en `matchPieces`, con `matched_count` correcto y `complete` verdadero solo con las 7 colocadas. Colocar las 7 piezas de la solución de cada figura emite 7 `piece_fixed` en total (uno por pieza), el último con `complete: true`.

**Validates: Requirements 2.5, 2.7**

### Property 10: Orden, momentos y herencia

Las señales del Tangram salen en el orden definido, con `outcome: "applied"`. No hay señales durante el arrastre, al seleccionar, ni con la figura completa.

**Validates: Requirements 2.1, 2.6, 2.7**

### Property 11: Pureza

Los analizadores no modifican sus argumentos y devuelven el mismo resultado para las mismas entradas.

**Validates: Requirements 3.1, 3.3**

### Property 12: Sin regresiones

Para las mismas secuencias de acciones, `MineState` y las posiciones de las piezas del Tangram (y selección, `started` y `complete`) son idénticos a los de la versión anterior de los hooks. Las propiedades del motor del Buscaminas y de la geometría del Tangram verificadas antes siguen igual.

**Validates: Requirements 4.1, 4.2**

### Property 13: Sesiones y secuencias

Cada señal emitida por un hook tiene el `gameId` correcto y secuencias consecutivas desde 1 en la sesión, y el reinicio o el cambio de dificultad o de figura inicia una sesión nueva con secuencia 1.

**Validates: Requirements 1.9, 2.8, 3.4, 3.5**

## Error Handling

- **Rechazos del módulo de señales.** Si `emit` devuelve `{ ok: false }`, el hook lo ignora y la partida continúa.
- **Acciones ignoradas por el motor.** Si el motor devuelve la misma referencia, no hay análisis ni señales.
- **Deducción inconsistente.** Una restricción contradictoria (por ejemplo, producida por datos inconsistentes) se descarta sin lanzar.
- **Geometría degenerada.** Si un recorte da menos de 3 vértices, el área es 0. `fitError` sin huecos del tipo es `Infinity` y se informa como `null` en el payload.
- **Figura completa.** El hook sigue ignorando las acciones y no emite señales.
- **StrictMode.** Los analizadores son puros y las referencias se escriben solo dentro de callbacks.
- **Rendimiento.** La deducción del Buscaminas se ejecuta una vez por revelación o bandera aceptada, y los análisis del Tangram una vez por suelta o acción de teclado.

## Testing Strategy

El repo no tiene framework de pruebas. Verificación:

1. **Compilación y lint:** `pnpm exec tsc -b`, `pnpm lint` y `pnpm build` sin errores.
2. **Analizadores con scripts temporales** (Node 22 con `--experimental-strip-types`, en `/tmp`): propiedades 1 a 11 con miles de partidas aleatorias de Buscaminas (comprobando la corrección de la deducción contra las minas reales) y miles de acciones aleatorias de Tangram (comparando el área de solapamiento con muestreo independiente).
3. **Regresión:** comparación de los estados de los hooks con la versión anterior (`git show HEAD:...`) para secuencias aleatorias de acciones, y propiedades de los motores sin cambios.
4. **Hooks en un navegador real** (Firefox headless por WebDriver BiDi): un componente de prueba temporal que use `useMinesweeper` y `useTangram`, con y sin `React.StrictMode`, y jugadas reales con clic izquierdo y derecho y con arrastre de piezas (acciones de puntero reales sobre el SVG).
5. **Interfaz real:** el bundle de producción con los dos juegos abiertos desde Retos y jugados con clics y arrastres reales, sin errores en consola.
6. **Medición de costo** de los analizadores en el peor caso de cada juego.
7. **Búsqueda de restos:** sin `any`, `console.`, `localStorage`, `fetch(`, `useEffect`, `setInterval` ni `setTimeout` en los archivos nuevos o modificados, y `package.json` sin cambios.
