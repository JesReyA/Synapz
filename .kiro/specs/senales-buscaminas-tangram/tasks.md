# Implementation Plan: Señales del Buscaminas y el Tangram

## Overview

Rutas relativas a `Synapz/frontend/web/src/`, salvo que se indique otra cosa. Los comandos de `pnpm` se ejecutan en `Synapz/frontend/web`. Cada tarea termina con `pnpm exec tsc -b` y `pnpm lint` sin errores en sus archivos. No se añaden dependencias, no se ejecuta `pnpm dev` y los scripts de verificación van en `/tmp` (Node 22 con `--experimental-strip-types`), nunca dentro del repo. Los analizadores son funciones puras en `lib/games/` que devuelven `MoveSignalInput[]` (tipo de `types/moveSignals.ts`). Ver `design.md` para las firmas y reglas, y el spec `senales-ajedrez-quince` como referencia del patrón ya aplicado. No se cambian los componentes de interfaz de los juegos, `lib/games/minesweeper.ts`, `lib/games/tangram.ts` ni `lib/moveSignals.ts`, `types/moveSignals.ts` y `hooks/useMoveSignals.ts`.

## Tasks

- [x] 1. Analizadores puros
  - [x] 1.1 Analizadores del Buscaminas
    - Añadir `MineActionKind` y `MineDeduction` a `types/minesweeper.ts` y crear `lib/games/minesweeperSignals.ts` con `deduceCells`, `positionOf`, `describeReveal`, `detectZoneExpansion`, `describeFlag`, `detectGuess` y `analyzeMineAction` según el diseño.
    - Verificar con un script en `/tmp` las propiedades 1 a 5 y 11 sobre al menos 3000 partidas aleatorias en las tres dificultades (jugando con revelaciones aleatorias, con revelaciones guiadas por la deducción, con banderas correctas y erróneas): la deducción nunca marca como segura una mina ni como mina una casilla segura (con y sin banderas del jugador), las señales de cada acción coinciden con un cálculo independiente, la primera revelación no emite `guess_move`, `lucky` coincide con la mina real y el orden de las señales es el definido. Medir además el tiempo de `deduceCells` en un 12×12 a mitad de partida.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 3.1, 3.2, 3.3, 4.5, 5.2, 5.3_
  - [x] 1.2 Analizadores del Tangram
    - Añadir `TangramVia` a `types/tangram.ts` y crear `lib/games/tangramSignals.ts` con `polygonArea`, `intersectionArea`, `fitError`, `boardOverflow`, `overlapsOf`, `describeMove`, `detectAlignment`, `detectNewOverlap`, `detectOutOfBounds`, `detectFixed` y `analyzeTangramAction` según el diseño. No modificar `lib/games/tangram.ts`.
    - Verificar con un script en `/tmp` las propiedades 6 a 11: `intersectionArea` contra un muestreo independiente en rejilla fina en al menos 3000 pares de piezas con posiciones y giros aleatorios, simetría y casos fijos; `fitError` en la solución de las 4 figuras (0) y su equivalencia con `matchPieces` (`fitError <= 0.2`); alineación con desplazamientos mayores y menores que 0.05; solapamiento nuevo frente a ya existente; desborde; `piece_fixed` al colocar una a una las 7 piezas de cada figura (7 señales, la última con `complete: true`); orden de las señales; pureza.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 3.3, 4.5, 5.2, 5.3_

- [x] 2. Conexión con los hooks
  - [x] 2.1 Conectar `useMinesweeper`
    - Modificar `hooks/useMinesweeper.ts` según el diseño: `useMoveSignals("buscaminas")`, referencia al último estado, `open` y `flag` que calculan el siguiente estado fuera de `setState`, analizan y emiten, `changeDifficulty` y `reset` que inician una sesión nueva, y `signals` en el valor devuelto. Conservar todos los campos que ya devolvía y el comportamiento del cronómetro y del modo bandera.
    - Verificar con un script en `/tmp` que `MineState` es idéntico al de la versión anterior (`git show HEAD:Synapz/frontend/web/src/hooks/useMinesweeper.ts`) para al menos 300 partidas aleatorias con revelaciones, banderas, cambio de modo, cambio de dificultad y reinicio, y que el flujo de señales de una partida corta coincide con lo esperado.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.8, 1.9, 3.4, 3.5, 4.1, 4.2, 4.3, 4.6, 4.7_
  - [x] 2.2 Conectar `useTangram`
    - Modificar `hooks/useTangram.ts` según el diseño: `useMoveSignals("tangram")`, referencias a las últimas piezas y al gesto de arrastre, `movePiece` que solo registra el gesto, `dropPiece`, `nudge`, `rotate` y `flip` que calculan el siguiente estado fuera de `setState`, analizan y emiten, `resetBoard` y `chooseFigure` que inician sesión nueva y limpian el gesto, y `signals` en el valor devuelto. Conservar todos los campos y el comportamiento de `started`, el cronómetro y la figura completa.
    - Verificar con un script en `/tmp` que las posiciones de las piezas, la selección, `started` y `complete` son idénticos a los de la versión anterior (`git show HEAD:...`) para al menos 300 secuencias aleatorias de movimiento, suelta, empuje, giro, volteo, reinicio y cambio de figura, y que el flujo de señales de un arrastre completo (varios `movePiece` y un `dropPiece`) emite una sola vez, al soltar.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.7, 2.8, 3.4, 3.5, 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

- [x] 3. Documentación y verificación final
  - [x] 3.1 Documentar en ARCHITECTURE.md
    - En la subsección "Señales de jugada (solo frontend)" de `Synapz/ARCHITECTURE.md` añadir las tablas de señales del Buscaminas y del Tangram (acción, cuándo se emite, payload), el orden de emisión, el significado de adivinanza, error de ajuste, solapamiento y salida de límites, dónde viven los analizadores (`lib/games/minesweeperSignals.ts`, `lib/games/tangramSignals.ts`) y actualizar la frase de qué juegos están conectados. No modificar otras secciones.
    - _Requirements: 5.4_
  - [x] 3.2 Verificación final
    - Ejecutar `pnpm build` y `pnpm lint` sin errores. Búsqueda de restos en los archivos nuevos o modificados (sin `any`, `console.`, `localStorage`, `fetch(`, `useEffect`, `setInterval` ni `setTimeout`) y `package.json` sin cambios. Prueba en Firefox headless con el bundle de producción real (abrir Buscaminas y Tangram desde Retos, clic izquierdo y derecho, arrastre real de piezas) y con los hooks reales bajo `StrictMode`. Medir el costo de los analizadores. Revisar por código las propiedades 1 a 13.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 5.1, 5.2, 5.3_

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 1, "tasks": ["1.1", "1.2"] },
    { "id": 2, "tasks": ["2.1", "2.2"] },
    { "id": 3, "tasks": ["3.1"] },
    { "id": 4, "tasks": ["3.2"] }
  ]
}
```

## Notes

- Las tareas 1.1 y 1.2 no comparten archivos y se pueden hacer en paralelo, igual que 2.1 y 2.2.
- Las señales no incluyen calificaciones ni cálculo de mejora, y no hay vistas nuevas.
