# ARCHITECTURE.md — Synapz + Feyn

Synapz es una plataforma educativa adaptativa. Feyn es su asistente de IA (Técnica Feynman y coach de lectura).
Este documento fija la estructura del monorepo y las reglas de modularidad. Los requisitos están en `requirements.md` y los contratos de datos y API en `API_CONTRACT.md`.

## 1. Monorepo

Estado real del repositorio y destino:

```
Synapz/
├── frontend/
│   └── web/                  # App React
│       ├── DESIGN.md         # Fuente única de verdad visual
│       ├── public/           # synapz.png, feyn.png
│       └── src/
├── backend/                  # FastAPI
│   ├── app/
│   └── tests/                # pytest (motor adaptativo)
├── supabase/
│   ├── migrations/           # SQL versionado (0001 base, 0002 motor adaptativo). Se aplica a Foundathyon PostgreSQL
│   └── local/                # auth_stub.sql: solo para pruebas en Postgres local
├── docs/                     # ADAPTIVE_ENGINE.md
├── ARCHITECTURE.md
├── requirements.md
├── API_CONTRACT.md
└── .kiro/steering/synapz-rules.md
```

Las rutas `src/...`, `public/...` y `DESIGN.md` de este documento son relativas a `frontend/web/`.

Despliegue: frontend en **Vercel** (raíz del proyecto `frontend/web`), backend en **Render**, autenticación y base de datos en **Foundathyon** (Auth y PostgreSQL) y archivos privados en **Supabase Storage**. Ver la sección 4.

## 2. Frontend (`frontend/web/`)

### Stack
- React 19, Vite, **TypeScript estricto**, Tailwind CSS v4, `recharts`, `lucide-react`.
- Gestor de paquetes: `pnpm`.
- Prohibido: archivos `.jsx`/`.js` en `src/`, el tipo `any` (usar `unknown` y acotar), `@ts-ignore` sin comentario que lo justifique.
- Requiere `"strict": true` en `tsconfig.app.json`. **Hoy no está activado** y debe activarse antes de añadir pantallas nuevas.

### Diseño
- `frontend/web/DESIGN.md` es la fuente única de verdad visual: tokens de color, tipografía, geometría y layout.
- Logos: `public/synapz.png` (solo isotipo, sidebar) y `public/feyn.png` (FAB y cabecera del chat). Se referencian siempre como `/synapz.png` y `/feyn.png`.
- Tema oscuro manual con la clase `.dark` (`@custom-variant dark (&:where(.dark, .dark *));` en `src/index.css`). Estado del tema en `App.tsx`, persistido en `localStorage`.
- **Acento de Feyn: ámbar `#FBBF24`** (`amber-400`) para el FAB y la cabecera del chat. El código (`FeynChatFab.tsx`) ya lo usa. `DESIGN.md` debe reflejarlo (ver sección 7).

### Organización de `src/`

| Carpeta | Contenido | Reglas |
|---|---|---|
| `components/` | Componentes de UI reutilizables (`Sidebar`, `ProgressCard`, …) | Un componente por archivo, PascalCase, export nombrado, props tipadas. Sin llamadas a la red. |
| `pages/` | Una pantalla por archivo (`StudentHome`, `TeacherDashboard`, `Diagnostic`, `Reading`, `QuickGame`, …) | Compone componentes y hooks. Una página no supera ~150 líneas: se divide en componentes. |
| `services/` | Acceso a datos: cliente de Foundathyon Auth (`auth.ts`) y cliente del backend (`api.ts` + un archivo por dominio) | Único lugar que llama a `fetch`. Funciones tipadas con los tipos de `types/`. El frontend no usa `supabase-js` ni se conecta a ninguna base de datos. |
| `hooks/` | Hooks (`useTheme`, `useAuth`, `useAntiCheat`, `useAudioRecorder`, `useLeaderboard`, `useGameTelemetry`) | Encapsulan estado y efectos. Usan `services/`. |
| `types/` | Tipos e interfaces compartidos (`api.ts`, `db.ts`, …) | Reflejan `API_CONTRACT.md` campo por campo. |

Reglas:
1. Los componentes de `components/` reciben datos por props. Los datos los obtienen las páginas o los hooks.
2. Nada de URLs, claves ni textos de configuración en el código: variables `VITE_*` en `.env` (con `.env.example` actualizado).
3. Cada respuesta del backend se tipa con el tipo del contrato. Si el contrato cambia, se cambian primero `API_CONTRACT.md` y `types/`.
4. Estilos solo con utilidades de Tailwind y los tokens de `DESIGN.md`. Sin `style={{}}` para color.
5. Accesibilidad: landmarks, `aria-label` en botones solo-icono, foco visible, contraste AA en ambos temas.
6. Iconos solo de `lucide-react`. Gráficas solo de `recharts`, dentro de `ResponsiveContainer` con un padre de altura explícita.
7. Rutas con `react-router` cuando se añada la segunda pantalla. Rutas protegidas por rol (`teacher`/`student`).

Variables de entorno del frontend: `VITE_API_URL` (URL del backend en Render), `VITE_FOUNDATHYON_PUBLISHABLE_KEY` (llave publicable `pk_live_...`, pública por diseño; `index.html` la pasa al script `accounts.js` del componente `<accounts-sign-in>`) y `VITE_DEMO_MODE`. Nunca se exponen `DATABASE_URL`, `SUPABASE_URL` ni `SUPABASE_SERVICE_ROLE_KEY`: viven solo en `backend/`.

### Señales de jugada (solo frontend)

Una **señal** es el registro tipado de una acción del jugador y su resultado. Vive solo en memoria, dentro del hook. No se envía a ningún sitio: ni al backend ni a Supabase, y no hay endpoints ni tablas para ellas.

| Pieza | Archivo | Contenido |
|---|---|---|
| Tipos | `types/moveSignals.ts` | `MoveSignal`, `MoveSignalInput`, `MoveSignalLog` y tipos auxiliares. |
| Funciones puras | `lib/moveSignals.ts` | Normalizar acciones y payload, construir la señal y operar el registro con capacidad. |
| Estado local | `hooks/useMoveSignals.ts` | `useMoveSignals(gameId, options?)`, con el registro en un `useReducer`. |

Forma de `MoveSignal`:

| Campo | Tipo | Nota |
|---|---|---|
| `id` | `string` | Se inyecta desde el borde (`newId()` en el hook). |
| `gameId` | `GameId` | De `types/games.ts`. |
| `sessionId` | `string` | Sesión a la que pertenece la señal. |
| `sequence` | `number` | Entero >= 1, contado por sesión. No se repite aunque se descarten señales antiguas. |
| `action` | `string` | Normalizada a `a-z0-9_` (sin acentos, minúsculas, `_` como separador), máximo 40 caracteres. |
| `outcome` | `"applied"` \| `"ignored"` \| `"invalid"` | Por defecto `applied`. |
| `payload` | `Record<string, string \| number \| boolean \| null>` | Texto de hasta 64 caracteres, número, booleano o `null`. Máximo 12 claves, normalizadas como `action`. Se descartan arreglos, objetos anidados, funciones y `undefined`. |
| `at` | `string` | ISO 8601 UTC. |
| `elapsedMs` | `number` | Milisegundos desde el inicio de la sesión, >= 0. |

Reglas:
1. Las funciones de `lib/moveSignals.ts` son puras. El `id` y la hora (`Date.now()`) se inyectan en el borde, en el hook, nunca dentro de `lib/`.
2. El registro tiene capacidad (500 por defecto) y al superarla descarta las señales más antiguas.
3. El `payload` **no debe llevar nombres ni datos personales**: los alumnos son menores de edad (ver `requirements.md`, sección F). Usar códigos o valores del juego (`"e2"`, `true`, `3`).
4. Las señales solo describen qué pasó. No incluyen calificaciones ni cálculo de mejora, y este módulo no tiene vistas de estadísticas para el profesor.
5. Una entrada rechazada (acción vacía o `outcome` desconocido) devuelve `{ ok: false, reason }` y no cambia el estado. Nada lanza.
6. Hoy están conectadas a **Ajedrez** (`useChess`), **Juego del 15** (`useSlidingPuzzle`), **Buscaminas** (`useMinesweeper`), **Tangram** (`useTangram`), **Tetris** (`useTetris`) y **Memorama** (`useMemoryGame`): los seis juegos de Retos con tablero propio. Los tres juegos que ya existían antes (Batalla rápida, Cálculo mental y Sudoku) todavía no emiten señales; cada uno decidirá cuáles.

Ejemplo de uso:

```ts
const { emit, signals } = useMoveSignals("ajedrez");

const result = emit({ action: "mover pieza", payload: { from: "e2", to: "e4" } });
if (result.ok) {
  // result.value.action === "mover_pieza"; signals se actualiza en el siguiente render
}
```

#### Analizadores y conexión con los juegos

| Juego | Analizador (funciones puras) | Hook | `gameId` |
|---|---|---|---|
| Ajedrez | `lib/games/chessSignals.ts`: `analyzeChessMove`, `analyzeChessAttempt` y un detector exportado por cada señal | `hooks/useChess.ts` | `"ajedrez"` |
| Juego del 15 | `lib/games/slidingSignals.ts`: `analyzeSlideMove`, `analyzeSlideBlocked` y los cálculos auxiliares (distancia, líneas) | `hooks/useSlidingPuzzle.ts` | `"quince"` |
| Buscaminas | `lib/games/minesweeperSignals.ts`: `analyzeMineAction`, `deduceCells` y un detector exportado por cada señal | `hooks/useMinesweeper.ts` | `"buscaminas"` |
| Tangram | `lib/games/tangramSignals.ts`: `analyzeTangramAction`, la geometría (`polygonArea`, `intersectionArea`), las mediciones (`fitError`, `boardOverflow`, `overlapsOf`) y un detector exportado por cada señal | `hooks/useTangram.ts` | `"tangram"` |
| Tetris | `lib/games/tetrisSignals.ts`: `analyzeTetrisAction`, las mediciones (`columnHeights`, `stackHeight`, `countHoles`), `didLock`, `RISK_HEIGHT` y un detector exportado por cada señal | `hooks/useTetris.ts` | `"tetris"` |
| Memorama | `lib/games/memorySignals.ts`: `analyzeMemoryFlip`, `describeTurn`, la memoria (`createRecall`, `wasSeen`, `twinOf`) y un detector exportado por cada señal | `hooks/useMemoryGame.ts` | `"memorama"` |

- Los analizadores son funciones puras que devuelven `MoveSignalInput[]`. En Ajedrez y Juego del 15 reciben una **memoria pequeña** e inmutable y devuelven la nueva: en el ajedrez los últimos errores (`recentErrors`), en el 15 el último movimiento (`lastMove`). No guardan nada dentro del módulo. Los tipos de la memoria están en `types/chess.ts` y `types/slidingPuzzle.ts`. Los analizadores del Buscaminas, del Tangram y del Tetris no tienen memoria entre jugadas: el primero deduce desde el tablero, el segundo compara la pieza antes y después de la acción y el tercero compara el tablero antes y después de fijar la pieza (`TetrisVia` está en `types/tetris.ts`). El analizador del Memorama sí tiene memoria, `MemoryRecall` (`types/memory.ts`): las cartas ya vistas y el primer volteo pendiente del turno. Se pasa como argumento y se devuelve actualizada.
- Cada hook calcula el estado siguiente, llama al analizador **fuera del actualizador de `setState`** (React puede invocar un actualizador dos veces en `StrictMode`, y emitir dentro de él duplicaría señales) y entrega cada entrada a `emit` de `useMoveSignals`. Si `emit` rechaza una entrada, el hook la ignora y la partida sigue. El hook guarda el último estado y la memoria en referencias que solo se leen y escriben dentro de callbacks.
- Los seis hooks exponen `signals: readonly MoveSignal[]`. La interfaz de los juegos no cambia.
- Al reiniciar (`reset`) el hook llama a `startSession()` y vacía la memoria. En el Buscaminas y en el Memorama lo hacen también `changeDifficulty` (el cambio de nivel, que en el Memorama olvida las cartas vistas) y en el Tangram `chooseFigure`, que además olvida el gesto de arrastre en curso. En el Tetris, `reset` es "Nueva partida". `signals` **conserva las señales de las sesiones anteriores**: la secuencia de la sesión nueva vuelve a 1 con un `sessionId` nuevo, así que para ver solo la partida actual se filtra por `sessionId` (por ejemplo, el de la última señal).
- El análisis solo corre cuando hay una jugada o un intento. Seleccionar, deseleccionar, cancelar una promoción y el toque que deja una promoción pendiente no emiten nada. Un peón que corona emite sus señales al elegir la pieza (`choosePromotion`).
- Todas las señales de una acción comparten el `outcome` de la señal base. Salvo que se indique otro, el `payload` solo contiene texto, números, booleanos o `null`.

#### Señales del Ajedrez

Una jugada legal emite, en este orden y solo las que apliquen: `legal_move`, `capture`, `check_given`, `check_escaped`, `piece_left_undefended` y, si procede, `repeated_error`. Un intento ilegal emite `illegal_attempt` y, si procede, `repeated_error`. Las casillas van en notación algebraica (`e2`) y `piece` es el tipo de pieza (`p`, `n`, `b`, `r`, `q`, `k`).

| Acción | Cuándo se emite | Payload | Resultado |
|---|---|---|---|
| `legal_move` | En cada jugada legal aplicada. Siempre es la primera. | `piece`, `from`, `to`, `san`, `ply` (largo del historial tras la jugada) | `applied` |
| `illegal_attempt` | Hay una pieza propia seleccionada, la partida sigue y se toca una casilla que no es destino legal, ni la misma casilla, ni otra pieza propia (esto último solo cambia la selección). | `piece`, `from`, `to`, `reason` | `invalid` |
| `capture` | La jugada captura una pieza, incluida la captura al paso. | `captured`, `by`, `square`, `en_passant` | `applied` |
| `check_given` | Tras la jugada, el rival queda en jaque. | `piece` (un peón que corona cuenta como `p`), `mate` (`true` si es jaque mate) | `applied` |
| `check_escaped` | El jugador estaba en jaque antes de la jugada. Toda jugada legal desde un jaque lo supera. | `piece`, `by_king_move` | `applied` |
| `piece_left_undefended` | Tras la jugada hay al menos una pieza propia (no el rey) atacada y sin defensa que antes no lo estaba. Cuenta ataque directo, sin considerar clavadas. En el enroque la torre no cuenta como pieza nueva. | `piece`, `square`, `count` (piezas nuevas sin defensa), `moved` (`true` si es la pieza que se movió) | `applied` |
| `repeated_error` | Se emitió `illegal_attempt` o `piece_left_undefended` y su clave ya estaba en la memoria. | `pattern` (la clave), `times` (apariciones anteriores más la actual) | El de la señal base |

Motivos de `illegal_attempt` (`reason`):

| `reason` | Significado |
|---|---|
| `still_in_check` | El jugador está en jaque y la jugada no lo resuelve. Tiene prioridad sobre los otros dos. |
| `king_exposed` | La jugada sería válida para la pieza, pero deja al propio rey en jaque. |
| `not_a_legal_move` | La pieza no puede moverse así. |

Reglas de `piece_left_undefended` y `repeated_error`:

- Si hay varias piezas nuevas sin defensa, se informa de una sola: la de mayor importancia (`q`, luego `r`, luego `b` y `n`, luego `p`) y, a igualdad, la primera por casilla. La importancia solo elige qué pieza informar; no puntúa.
- **Clave del patrón:** `illegal:{reason}:{piece}` para un intento ilegal (por ejemplo `illegal:king_exposed:n`) y `hanging:{piece}` para una pieza sin defensa (por ejemplo `hanging:q`). Las demás señales no son errores y no tienen clave.
- **Ventana:** la memoria recuerda las últimas 12 claves (`ERROR_WINDOW`). Si la clave actual aparece al menos una vez entre ellas, se emite `repeated_error`. La clave actual se recuerda siempre, haya repetición o no.

#### Señales del Juego del 15

Un movimiento válido emite, en este orden: `tile_moved`, `closer_to_goal` o `farther_from_goal` (exactamente una de las dos), `backtrack` si procede y una `line_completed` por cada línea que acaba de quedar completa. Las posiciones son índices de 0 a 15 (fila = `floor(i / 4)`, columna = `i % 4`) y la meta de la ficha N es el índice N - 1.

| Acción | Cuándo se emite | Payload | Resultado |
|---|---|---|---|
| `tile_moved` | En cada movimiento que cambia el tablero. Siempre es la primera. | `tile`, `from`, `to`, `direction` (`up`, `down`, `left` o `right`, la de la ficha), `board_distance` (suma de distancias Manhattan tras el movimiento) | `applied` |
| `closer_to_goal` | La ficha movida queda más cerca de su casilla meta. | `tile`, `distance_before`, `distance_after`, `board_distance` | `applied` |
| `farther_from_goal` | La ficha movida queda más lejos de su casilla meta. | `tile`, `distance_before`, `distance_after`, `board_distance` | `applied` |
| `backtrack` | La misma ficha del movimiento anterior vuelve a la casilla de la que salió. No se emite en el primer movimiento de la sesión. | `tile` | `applied` |
| `line_completed` | Una fila o columna pasa a estar completa. Una señal por línea nueva, en el orden clásico. | `line` (`"row"` o `"col"`), `index` (desde 1), `key` | `applied` |
| `move_blocked` | Se toca una ficha que no puede moverse, o se pulsa una flecha sin ficha que mover. | `via` (`"tap"` o `"key"`) y `tile` (si fue un toque) o `direction` (si fue una flecha) | `ignored` |

Reglas:

- La distancia Manhattan de una ficha es la suma de las diferencias de fila y de columna con su casilla meta. El hueco no cuenta.
- **Orden clásico de resolución:** fila 1, columna 1, fila 2, columna 2, fila 3, columna 3, fila 4, columna 4. `key` es `true` cuando la línea y todas las que la preceden en ese orden están completas. Una línea completa cuyas anteriores no lo están (por ejemplo la columna 1 sin la fila 1) emite `line_completed` con `key: false`. La fila 4 y la columna 4 cuentan con el hueco en el índice 15.
- Tocar el hueco no emite nada. Con la partida ganada, los toques y las flechas tampoco emiten nada.

#### Señales del Buscaminas

Una acción aceptada por el motor emite, en este orden y solo las que apliquen: la señal base (`safe_reveal`, `mine_hit`, `flag_correct` o `flag_wrong`), `zone_expanded` y `guess_move`. Todas con resultado `applied`. `row` y `col` empiezan en 1.

| Acción | Cuándo se emite | Payload | Resultado |
|---|---|---|---|
| `safe_reveal` | Se revela una casilla sin mina. Es la señal base de la revelación. | `row`, `col`, `adjacent` (minas vecinas de la casilla), `revealed` (casillas que quedaron reveladas con esa acción) | `applied` |
| `zone_expanded` | La casilla revelada tiene 0 minas vecinas y la acción reveló más de una casilla. | `row`, `col`, `cells` (total revelado por la expansión) | `applied` |
| `mine_hit` | Se revela una mina. Sustituye a `safe_reveal`. | `row`, `col` | `applied` |
| `flag_correct` | Se pone una bandera sobre una mina. Es la señal base de la bandera. | `row`, `col` | `applied` |
| `flag_wrong` | Se pone una bandera sobre una casilla sin mina. Es la señal base de la bandera. | `row`, `col` | `applied` |
| `guess_move` | La jugada (revelar o marcar) no se podía deducir con certeza de los números ya revelados. Es siempre la última. | `kind` (`"reveal"` o `"flag"`), `row`, `col`, `lucky` | `applied` |

Reglas:

- **Adivinanza:** `deduceCells` aplica tres reglas sobre los números revelados, repetidas hasta que no hay cambios: casilla cumplida (las vecinas ocultas restantes son seguras), casilla saturada (todas las vecinas ocultas son minas) y regla de subconjunto (si las ocultas de un número A están dentro de las de otro número B, la diferencia tiene `númeroB - númeroA` minas). Solo compara números cuyos centros están a distancia de Chebyshev 2 o menos y trabaja solo con la partida en curso.
- Al revelar, `guess_move` se emite si la casilla no está entre las deducidas como seguras. Al marcar, si no está entre las deducidas como minas. `lucky` es `true` si la casilla resultó segura al revelarla o minada al marcarla. Una mina revelada que no se podía deducir emite `mine_hit` y `guess_move` con `lucky: false`.
- Las banderas del jugador no cuentan como información, porque pueden ser erróneas: la casilla con bandera sigue siendo una casilla oculta. La deducción nunca lee la mina real. No es un solucionador completo: una jugada que solo se deduce con razonamiento más profundo se marca como adivinanza.
- La **primera revelación** no emite `guess_move`, porque no hay información previa, y las **banderas puestas antes de ella** no se evalúan ni emiten nada, porque las minas aún no están colocadas.
- Quitar una bandera no emite. Una acción que el motor ignora (casilla ya revelada o con bandera, partida terminada, índice inválido) tampoco.
- El modo bandera cuenta como una acción de bandera: con él activo, un toque sobre una casilla oculta pone o quita la bandera y se analiza igual.

#### Señales del Tangram

Una acción sobre una pieza emite, en este orden y solo las que apliquen: `piece_moved`, `alignment_improved` o `alignment_worsened`, `piece_overlap`, `out_of_bounds` y una `piece_fixed` por cada pieza que pasa a estar bien colocada. Todas con resultado `applied`. Las unidades son las del tangram. `piece` es el id de la pieza, `kind` su tipo y `via` el origen de la acción: `drag`, `nudge`, `rotate` o `flip`. Los valores medidos van redondeados a 2 decimales.

| Acción | Cuándo se emite | Payload | Resultado |
|---|---|---|---|
| `piece_moved` | La pieza cambia de posición, giro o volteo (tolerancia 1e-9). Es la primera. | `piece`, `kind`, `via`, `x`, `y`, `rotation`, `flipped` | `applied` |
| `alignment_improved` | El error de ajuste baja más de 0.05. | `piece`, `kind`, `error_before`, `error_after` | `applied` |
| `alignment_worsened` | El error de ajuste sube más de 0.05. | `piece`, `kind`, `error_before`, `error_after` | `applied` |
| `piece_overlap` | La acción crea un solapamiento nuevo de la pieza con otra: el área común supera 0.02 y esa pieza no estaba solapada antes. | `piece`, `with` (la pieza de mayor área común), `area`, `count` (piezas solapadas ahora) | `applied` |
| `out_of_bounds` | Durante el gesto o la acción, la pieza se pasó del tablero más de 0.01. | `piece`, `via`, `overflow` (el máximo que se pasó) | `applied` |
| `piece_fixed` | Una pieza pasa a estar bien colocada. Una señal por pieza nueva, en el orden de la lista de piezas. | `piece`, `kind`, `matched_count`, `complete` | `applied` |

Reglas:

- **Error de ajuste (`fitError`):** distancia de la pieza al hueco de su mismo tipo más cercano en la figura. Es el mayor desvío entre vértices, medido en los dos sentidos (de la pieza al hueco y del hueco a la pieza). Es la misma comparación que hace `matchPieces`, por lo que una pieza está bien colocada cuando el error es **0.2 o menos** (la tolerancia del juego). Si no hay hueco de ese tipo, el error no es finito y en el payload se informa como `null`.
- **Umbrales:** 0.05 de cambio del error de ajuste (`IMPROVEMENT_EPSILON`), 0.02 de área de solapamiento (`OVERLAP_EPSILON`) y 0.01 de desborde, que absorbe el redondeo del recorte al borde. Un cambio de ajuste de 0.05 o menos no emite ninguna de las dos señales de alineación. El área común se calcula con recorte de Sutherland-Hodgman, sin librerías.
- **Desborde:** el juego siempre desplaza la pieza para que quepa en el tablero. `overflow` es lo máximo que se pasó del borde medido **antes** de ese ajuste, en cualquier momento del arrastre o en la acción de teclado.
- **El arrastre emite una sola vez, al soltar.** Mientras se arrastra (`movePiece`) el hook solo anota la pieza, su posición inicial y el mayor desborde, sin análisis geométrico. Al soltar (`dropPiece`) se compara contra la posición inicial del gesto. Mover, girar y voltear con el teclado (`nudge`, `rotate`, `flip`) emiten al ejecutarse. **Seleccionar una pieza no emite.** Voltear una pieza que no es el paralelogramo no cambia nada y no emite.
- **`piece_fixed`:** compara las piezas bien colocadas (`matchPieces`) antes y después. Como las piezas del mismo tipo son intercambiables, se comparan por los ids de cada estado. `matched_count` es el total de piezas bien colocadas y `complete` es `true` solo con las 7 colocadas.
- **Figura completa:** el juego ignora las acciones y no se emite nada, con una excepción. Si el arrastre deja la figura completa antes de soltar, `dropPiece` emite igualmente las señales del gesto, incluida `piece_fixed` con `complete: true`, sin cambiar el estado del juego. Sin gesto de esa pieza, no emite.
- Elegir otra figura o reiniciar inicia una sesión nueva y olvida el gesto de arrastre.

#### Señales del Tetris

Una pieza fijada emite, en este orden y solo las que apliquen: `hard_drop`, `piece_locked`, `lines_cleared`, `holes_created` y `height_increased` o `height_decreased` (como mucho una de las dos). Todas con resultado `applied`. `piece` es el tipo de pieza (`prev.active.kind`) y `via` la causa del fijado: `hard_drop`, `soft_drop` o `gravity`.

| Acción | Cuándo se emite | Payload | Resultado |
|---|---|---|---|
| `hard_drop` | El jugador usa la caída rápida. Va antes de `piece_locked`. | `piece`, `rows` (filas que descendió la pieza) | `applied` |
| `piece_locked` | Una pieza se fija, por caída rápida, caída suave o gravedad. | `piece`, `via`, `rotation`, `col`, `row` (fila donde queda; en la caída rápida es la de aterrizaje), `game_over` (`true` si la partida termina) | `applied` |
| `lines_cleared` | Al fijar la pieza se completan una o más líneas. | `count` (1 a 4), `multiple` (`true` si `count` es mayor que 1), `lines_total`, `level` (el nivel con que se puntuó la jugada, es decir, el de antes de subir) | `applied` |
| `holes_created` | Tras fijar y limpiar líneas, el tablero tiene más huecos que antes. | `count` (huecos añadidos), `total` (huecos del tablero) | `applied` |
| `height_increased` | Tras fijar y limpiar líneas, la altura del montón sube. | `before`, `after`, `risk` (`true` si `after` es 16 o más) | `applied` |
| `height_decreased` | Tras fijar y limpiar líneas, la altura del montón baja. | `before`, `after`, `risk` (`true` si `after` es 16 o más) | `applied` |

Reglas:

- **Jugada:** una pieza fijada, sea por caída rápida, caída suave que toca el fondo o gravedad. `didLock` la detecta porque el motor solo cambia la referencia de `board` al fijar. Mover, rotar, pausar y los tics que solo bajan la pieza no emiten, y tampoco una acción que el juego ignora (partida pausada o terminada).
- **Hueco:** celda vacía con al menos una celda ocupada por encima en su columna (`countHoles`). Se compara el número de huecos antes y después de fijar y limpiar líneas. Limpiar líneas puede reducir los huecos y entonces no se emite `holes_created`.
- **Altura:** distancia del fondo a la celda ocupada más alta (`stackHeight`, el máximo de `columnHeights`), medida sobre el tablero sin la pieza activa. Un tablero vacío mide 0.
- **Riesgo:** altura de 16 o más de las 20 filas (`RISK_HEIGHT`), porque las piezas aparecen en las 4 filas de arriba. `risk` se calcula con la altura de después.
- Los tics de gravedad pasan por el mismo camino que el resto de acciones, de modo que la pieza fijada por gravedad se analiza con `via: "gravity"`.

#### Señales del Memorama

Un turno son dos volteos. Las señales salen al voltear la segunda carta y son, en este orden y solo las que apliquen: `pair_found` y `pair_recalled`, o una sola señal de fallo (`miss_new_cards` o `miss_repeated_card`). Todas con resultado `applied`. `symbol` es el símbolo de la pareja.

| Acción | Cuándo se emite | Payload | Resultado |
|---|---|---|---|
| `pair_found` | La segunda carta del turno forma pareja con la primera. | `symbol`, `attempts` (turnos jugados tras este), `pairs` (parejas encontradas tras este) | `applied` |
| `pair_recalled` | Se forma una pareja y la segunda carta ya se había visto en un turno anterior (acierto recordando). Va después de `pair_found`. | `symbol`, `first_seen_before` (`true` si la primera carta del turno también se había visto antes) | `applied` |
| `miss_new_cards` | El turno falla y ninguna de las dos cartas se había visto antes. | `attempts` | `applied` |
| `miss_repeated_card` | El turno falla y al menos una de las dos cartas ya se había visto (fallo al repetir carta). | `seen` (1 o 2: cuántas de las dos ya se habían visto), `known_pair` (`true` si la gemela de la primera carta ya se había visto antes del segundo volteo), `attempts` | `applied` |

Reglas:

- **Primer volteo:** no emite. Solo anota la carta como vista y guarda en la memoria que el turno tiene un primer volteo pendiente.
- **Carta vista:** carta que ya se volteó boca arriba en un turno anterior. Las cartas encontradas dejan de contar.
- **Memoria (`MemoryRecall`):** `seen` (índices vistos, sin repetir) y `pendingFirst` (el primer volteo del turno en curso y si ya se había visto). Los hooks la guardan en una referencia y la pasan a `analyzeMemoryFlip`, que devuelve las señales y la memoria nueva. Se olvida al pulsar "Nueva partida" y al cambiar de nivel, junto con la sesión de señales.
- No emiten: el par fallido que se oculta tras la espera y los volteos que el juego ignora (carta ya volteada o encontrada, par fallido a la vista, partida ganada).

#### Alcance

Estas señales describen qué pasó. No son calificaciones ni cálculo de mejora, no hay vistas de estadísticas y no se envían fuera del navegador. El `payload` solo lleva códigos y valores del juego, nunca nombres ni datos personales: las distancias, áreas y desbordes del Tangram, y las alturas, huecos y conteos del Tetris y del Memorama, son mediciones, no puntajes.

Ejemplo de lectura (solo lectura, sin emitir) desde un componente del ajedrez:

```ts
const { signals } = useChess();

const current = signals.length > 0 ? signals[signals.length - 1].sessionId : null;
const thisGame = signals.filter((s) => s.sessionId === current);
const illegal = thisGame.filter((s) => s.action === "illegal_attempt");
```

Lo mismo con el Buscaminas (`useTangram()` devuelve `signals` igual):

```ts
const { signals } = useMinesweeper();

const current = signals.length > 0 ? signals[signals.length - 1].sessionId : null;
const guesses = signals.filter((s) => s.sessionId === current && s.action === "guess_move");
const unlucky = guesses.filter((s) => s.payload.lucky === false);
```

Con el Tetris y el Memorama (solo lectura, la API real de `useTetris()` y `useMemoryGame()`):

```ts
const { signals } = useTetris();
const current = signals.length > 0 ? signals[signals.length - 1].sessionId : null;
const risky = signals.filter((s) => s.sessionId === current && s.payload.risk === true);

const { signals: memorySignals } = useMemoryGame();
const repeated = memorySignals.filter((s) => s.action === "miss_repeated_card");
```

**Cómo integrarlo después.** Los analizadores no dependen de React y se pueden invocar directamente: `analyzeTetrisAction(prev, next, via)` devuelve `MoveSignalInput[]` y `analyzeMemoryFlip(prev, next, index, recall)` devuelve `{ signals, recall }`. Cada función exportada de `lib/games/tetrisSignals.ts` y `lib/games/memorySignals.ts` lleva un comentario con lo que recibe, lo que devuelve y cuándo se usa.

## 3. Backend (`backend/`)

### Stack
- Python 3.11+, FastAPI, Pydantic v2 (todas las respuestas son modelos con esquema JSON explícito).
- `pypdf` para PDF y `python-pptx` para PPTX: extracción de texto del material del docente.
- SDK oficial `google-genai`, modelo `gemini-2.5-flash` (texto y audio).
- Acceso a PostgreSQL de Foundathyon con `DATABASE_URL`, solo desde el servidor y con consultas parametrizadas.
- Cliente de Supabase en Python (`supabase`) **únicamente para Storage**, con `SUPABASE_URL` y `SUPABASE_SERVICE_ROLE_KEY`.

### Organización de `app/`

```
app/
├── main.py            # Crea la app, CORS, registra routers
├── core/              # config, auth.py (validación de la sesión contra Foundathyon, rol y alta del perfil), db.py (conexión a PostgreSQL con `DATABASE_URL`), supabase_client.py (solo Storage). Falta el cliente Gemini (hoy en services/gemini_service.py)
├── routers/           # Un archivo por dominio: materials, lessons, reading, feyn, math, reports
├── services/          # Lógica de negocio y llamadas a PostgreSQL, Gemini y Supabase Storage. Sin objetos Request/Response de FastAPI
└── schemas/           # Modelos Pydantic de entrada y salida (espejo de API_CONTRACT.md)
```

Reglas:
1. Los routers solo validan, llaman a un servicio y devuelven un schema. La lógica va en `services/`.
2. Todo endpoint declara `response_model` y un `Request` Pydantic. No se devuelven `dict` sueltos.
3. Todo endpoint (salvo `/health`) exige `Authorization: Bearer <token de sesión de Foundathyon>`. El backend lo valida, obtiene el UUID del usuario y lee su rol de `public.profiles.role` (nunca del token ni del cliente). El rol se comprueba en cada ruta (por ejemplo, subir material solo con `teacher`) junto con la pertenencia al aula.
4. Salidas de Gemini en JSON estructurado (`response_mime_type="application/json"` con `response_schema`) y validadas con Pydantic antes de responder. Si no validan, se reintenta una vez y se devuelve `502`.
5. Secretos solo en variables de entorno, en `backend/` y en el panel de Render: `DATABASE_URL`, `FOUNDATHYON_AUTH_URL` y `FOUNDATHYON_PUBLISHABLE_KEY` (validación de la sesión con `GET /jwt/info`), `GEMINI_API_KEY`, `GEMINI_MODEL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (solo Storage) y `CORS_ORIGINS`. Con `.env.example` actualizado. `backend/.env` no se versiona.
6. Límites: tamaño máximo de archivos (PDF/PPTX 20 MB, audio 10 MB), tipos MIME permitidos, y tope de caracteres enviados a Gemini.
7. `backend/requirements.txt` hoy es un volcado de un entorno con paquetes ajenos (keras, tensorboard, customtkinter, …). Se reemplaza por solo las dependencias del proyecto (`fastapi`, `uvicorn`, `pydantic-settings`, `python-multipart`, `pypdf`, `python-pptx`, `google-genai`, `supabase` solo para Storage, un controlador de PostgreSQL como `psycopg`, `pyjwt` y `httpx`).

### Motor adaptativo (PISA)

Mide las partidas de Retos y adapta dificultad e interfaz. Diseño, mapa de juegos y reglas en `docs/ADAPTIVE_ENGINE.md`; contrato en `API_CONTRACT.md` §2.17.

- Backend: `routers/adaptive.py` → `services/adaptive_service.py` → funciones puras (`irt`, `pisa_scale`, `scoring`, `telemetry_validator`, `socioemotional`, `difficulty_planner`, `pisa_catalog`) y `adaptive_repository.py` (único acceso a PostgreSQL de este módulo). No usa IA.
- Frontend: `AdaptiveGameBoundary` envuelve cada juego (`withAdaptiveGame` en `gameRegistry.ts`). Los hooks de cada juego entregan su resultado con `useReportOutcome`.

## 4. Autenticación, base de datos y almacenamiento (arquitectura híbrida)

| Servicio | Proveedor | Uso |
|---|---|---|
| **Autenticación** | Foundathyon Auth (`api.foundathyon.com`) | Registro e inicio de sesión con Google OAuth2 o correo y contraseña. Entrega el token de sesión que el frontend envía al backend. |
| **Base de datos** | Foundathyon PostgreSQL (`DATABASE_URL`) | Perfiles, aulas, temas, diagnósticos, progreso, rankings y motor adaptativo (tablas en `API_CONTRACT.md` §1). |
| **Backend** | Render | FastAPI en Python (`backend/`). Es el único componente con credenciales de la base de datos y de Storage. |
| **Almacenamiento** | Supabase Storage | Solo archivos privados: bucket `materials` (PDF y PPTX, máx. 20 MB) y bucket `reading-audio` (audio webm, ogg, mp4 y wav, máx. 10 MB). Supabase no guarda datos de la aplicación ni autentica. |

Reglas:
1. **Todo acceso a PostgreSQL pasa exclusivamente por el backend.** El navegador nunca recibe `DATABASE_URL` ni se conecta a la base. No hay Row Level Security, roles `anon`/`authenticated`, PostgREST ni suscripciones de base de datos: la autorización vive en el código del backend.
2. En cada petición el backend valida el token de sesión de Foundathyon, resuelve el usuario, verifica el rol (`teacher` o `student`) y la pertenencia al aula: el docente con `classrooms.teacher_id` y el alumno con `classroom_members.student_id`. Omite `syllabus_topics.material_text` en las respuestas dirigidas a alumnos.
3. **Alta del perfil:** la primera vez que el backend valida la sesión de un usuario, ejecuta `INSERT INTO public.profiles (id, role, full_name) ... ON CONFLICT (id) DO NOTHING`, con rol `student`. No existen triggers automáticos sobre tablas de autenticación. Un docente se asciende con `UPDATE public.profiles SET role = 'teacher' WHERE id = '<uuid>'` ejecutado por un administrador.
4. **Funciones SQL:** reciben el UUID del usuario desde el backend: `public.regenerate_invite_code(p_classroom_id uuid, p_teacher_id uuid)` y `public.join_classroom(p_code text, p_student_id uuid)`. El cliente nunca las llama.
5. **Archivos:** el frontend no sube ni descarga nada directo de Supabase. El backend sube los binarios y genera URLs firmadas con `SUPABASE_URL` y `SUPABASE_SERVICE_ROLE_KEY`. Los buckets son privados y sin políticas para clientes.
6. **Ranking en vivo:** el frontend consulta `GET /api/math/leaderboard` cada pocos segundos mientras la pantalla está abierta. No usa Realtime.
7. Cambios de esquema como migraciones SQL versionadas en `supabase/migrations/`. Existen `0001_core_schema.sql` (perfiles, aulas, temas, datos del alumno, funciones SQL y buckets) y `0002_adaptive_engine.sql` (motor adaptativo). Se aplican a Foundathyon PostgreSQL. El bloque de buckets del final de `0001` solo existe en Supabase y se ejecuta allí (ver `supabase/README.md`). `supabase/local/auth_stub.sql` ayuda a probarlas en un Postgres local.

Variables de entorno (detalle en `API_CONTRACT.md` y en cada `.env.example`):

| Dónde | Variables |
|---|---|
| `backend/` (Render) | `DATABASE_URL`, `FOUNDATHYON_AUTH_URL`, `FOUNDATHYON_PUBLISHABLE_KEY`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `CORS_ORIGINS` |
| `frontend/web/` (Vercel) | `VITE_API_URL`, `VITE_FOUNDATHYON_PUBLISHABLE_KEY`, `VITE_DEMO_MODE` |
## 5. Regla de Oro de IA

**Feyn nunca inventa el rumbo del curso.** Todo contenido, explicación, lectura temática y evaluación se ancla estrictamente al temario y al material que subió el profesor.

Implementación obligatoria:
1. Cada llamada a Gemini que genere contenido académico recibe como contexto el `topic` y el texto extraído de sus materiales (`syllabus_topics` y su material asociado). Si el tema no tiene material, el backend responde `422` con `code: "NO_TEACHER_MATERIAL"` y no genera nada.
2. El prompt de sistema prohíbe usar conocimiento externo para afirmar contenido del curso. Los gustos del alumno solo cambian los **ejemplos y la forma**, nunca el **contenido**.
3. Las respuestas de Feyn incluyen `grounding`: fragmentos del material usados (`source_id` y cita corta). Una respuesta sin `grounding` válido no se muestra al alumno.
4. En el chat Feynman, si el alumno pregunta algo fuera del temario, Feyn lo dice y lo redirige al tema activo.
5. Las evaluaciones y los diagnósticos usan solo temas del ciclo y los temas previos declarados por el docente.

## 6. Flujos principales

1. **Material:** el docente sube PDF/PPTX → `POST /api/materials/upload` → el backend guarda el archivo en Supabase Storage (bucket `materials`), extrae el texto y lo guarda ligado al tema en PostgreSQL.
2. **Lección adaptada:** `POST /api/lessons/adapt` con tema, intereses y modalidad. Gemini recibe el texto del docente y devuelve la explicación en el formato pedido.
3. **Lectura:** `POST /api/reading/generate` → el alumno lee en voz alta (MediaRecorder) → `POST /api/reading/evaluate-audio`.
4. **Feyn:** `POST /api/feyn/chat` por turnos. El estado de la sesión se guarda en `feyn_sessions`.
5. **Juego rápido:** el frontend envía las respuestas al backend, que calcula el puntaje y lo escribe en `math_game_scores`. Los clientes del aula ven el ranking al consultar `GET /api/math/leaderboard` de forma periódica.
6. **Anti-trampa:** el frontend detecta `visibilitychange`, pérdida de foco y atajos de captura durante el diagnóstico y manda los eventos con la entrega. El backend los guarda y los marca en el reporte. El navegador no puede impedir una captura de pantalla: la regla es detectar, avisar, invalidar el intento y registrarlo.

## 7. Pendientes abiertos

1. **`frontend/web/DESIGN.md`:** todavía describe el FAB de Feyn en azul (`bg-blue-500`, secciones 1.2, 3.3 y 5.2). Actualizarlo al ámbar `#FBBF24`. En `FeynChatFab.tsx` quedan clases azules sueltas (`hover:bg-blue-600`, `shadow-blue-500/30`) que deben pasar a ámbar.
2. **TypeScript estricto:** `strict` no está activo en `tsconfig.app.json`.
3. **`backend/requirements.txt`** contiene dependencias ajenas al proyecto.
4. **Validación del token de Foundathyon:** `core/security.py` asume un JWT firmado con `FOUNDATHYON_JWT_SECRET` (algoritmo `FOUNDATHYON_JWT_ALGORITHM`, HS256 por defecto) cuyo `sub` es el UUID del usuario. Hay que confirmar con la documentación de Foundathyon el mecanismo real (firma, claims y, si aplica, consulta a `api.foundathyon.com`). El backend ya usa `DATABASE_URL`, crea el perfil en el primer acceso y deja `supabase` solo para Storage (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`).
5. **Frontend:** `services/auth.ts` es una simulación. Falta el cliente real de Foundathyon Auth y los endpoints de datos de `API_CONTRACT.md` §3.

Resueltos: ruta del frontend fijada en `frontend/web/`, carpetas `pages/`, `services/`, `hooks/` y `types/` creadas, `.env` fuera de git.

