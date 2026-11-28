# Implementation Plan: Señales del Tetris y el Memorama

## Overview

Rutas relativas a `Synapz/frontend/web/src/`, salvo que se indique otra cosa. Los comandos de `pnpm` se ejecutan en `Synapz/frontend/web`. Cada tarea termina con `pnpm exec tsc -b` y `pnpm lint` sin errores en sus archivos. No se añaden dependencias, no se ejecuta `pnpm dev` y los scripts de verificación van en `/tmp` (Node 22 con `--experimental-strip-types`), nunca dentro del repo. Los analizadores son funciones puras en `lib/games/` que devuelven `MoveSignalInput[]` (tipo de `types/moveSignals.ts`), con un comentario breve por función exportada. Ver `design.md` para las firmas y reglas, y los specs `senales-ajedrez-quince` y `senales-buscaminas-tangram` como referencia del patrón ya aplicado. No se cambian los componentes de interfaz de los juegos, `lib/games/tetris.ts`, `lib/games/memory.ts` ni `lib/moveSignals.ts`, `types/moveSignals.ts` y `hooks/useMoveSignals.ts`.

## Tasks

- [x] 1. Analizadores puros
  - [x] 1.1 Analizadores del Tetris
    - Añadir `TetrisVia` a `types/tetris.ts` y crear `lib/games/tetrisSignals.ts` con `RISK_HEIGHT`, `columnHeights`, `stackHeight`, `countHoles`, `didLock`, `detectHardDrop`, `describeLock`, `detectLinesCleared`, `detectHolesCreated`, `detectHeightChange` y `analyzeTetrisAction` según el diseño, con un comentario breve por función exportada.
    - Verificar con un script en `/tmp` las propiedades 1 a 6 y 10: mediciones contra cálculo independiente en tableros aleatorios y casos fijos; partidas aleatorias de Tetris (al menos 3000 piezas fijadas con jugadores aleatorios y con un jugador que busca limpiar líneas) comparando cada señal con un cálculo independiente; que mover, rotar, pausar y bajar sin fijar no emiten; limpieza de 1, 2, 3 y 4 líneas con `count`, `multiple`, `lines_total` y `level` correctos; caída rápida con `rows` correcto; `game_over`; orden de las señales; pureza y payloads aceptados por `normalizeInput` sin cambios; coste en el peor caso.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 3.1, 3.2, 3.3, 3.4, 4.5, 5.2, 5.3_
  - [x] 1.2 Analizadores del Memorama
    - Añadir `MemoryRecall` y `MemoryTurn` a `types/memory.ts` y crear `lib/games/memorySignals.ts` con `createRecall`, `wasSeen`, `twinOf`, `describeTurn`, `detectPairFound`, `detectPairRecalled`, `detectMiss` y `analyzeMemoryFlip` según el diseño, con un comentario breve por función exportada.
    - Verificar con un script en `/tmp` las propiedades 7 a 10: partidas completas en los tres niveles con jugadores sin memoria, con memoria perfecta y con memoria parcial; cada señal contra un cálculo independiente (qué cartas se habían visto, gemela conocida); una `pair_found` por pareja con `pairs` de 1 al total; el primer volteo, los volteos ignorados y ocultar el par fallido no emiten; orden de las señales; pureza y payloads aceptados por `normalizeInput` sin cambios.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.1, 3.2, 3.3, 3.4, 4.5, 5.2, 5.3_

- [x] 2. Conexión con los hooks
  - [x] 2.1 Conectar `useTetris`
    - Modificar `hooks/useTetris.ts` según el diseño: `useMoveSignals("tetris")`, referencia al último estado, un helper `play` que calcula el siguiente estado fuera de `setState`, analiza al fijar una pieza y emite, acciones `soft` y `hard` con su `via`, el tic de gravedad con `via: "gravity"`, `reset` que inicia sesión nueva, y `signals` en el valor devuelto. Conservar todos los campos que ya devolvía y la gravedad con el mismo efecto.
    - Verificar con un script en `/tmp` que `TetrisState` es idéntico al de la versión anterior (`git show HEAD:Synapz/frontend/web/src/hooks/useTetris.ts`) para al menos 400 partidas aleatorias con movimientos, rotaciones, caídas suaves y rápidas, pausa, tics de gravedad y reinicio, y que el flujo de señales de una partida corta coincide con lo esperado.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.8, 3.5, 3.6, 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_
  - [x] 2.2 Conectar `useMemoryGame`
    - Modificar `hooks/useMemoryGame.ts` según el diseño: `useMoveSignals("memorama")`, referencias al último estado y a la memoria de cartas vistas, `flipCard` que analiza y emite, la espera del par fallido con la misma temporización pero actualizando la referencia, `start` que inicia sesión nueva y olvida las cartas vistas, y `signals` en el valor devuelto. Conservar todos los campos que ya devolvía.
    - Verificar con un script en `/tmp` que `MemoryState`, `started` y `locked` son idénticos a los de la versión anterior (`git show HEAD:...`) para al menos 400 partidas aleatorias con volteos, esperas del par fallido, cambios de nivel y reinicios (un volteo por paso con la espera resuelta entre pasos), y que el flujo de señales de una partida corta coincide con lo esperado.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.7, 3.5, 3.6, 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

- [x] 3. Documentación y verificación final
  - [x] 3.1 Documentar en ARCHITECTURE.md
    - En la subsección "Señales de jugada (solo frontend)" de `Synapz/ARCHITECTURE.md` añadir las tablas de señales del Tetris y del Memorama (acción, cuándo se emite, payload), el orden de emisión, las definiciones de jugada, hueco, altura y riesgo (Tetris) y de carta vista, acierto recordando y fallo al repetir una carta (Memorama), dónde viven los analizadores (`lib/games/tetrisSignals.ts`, `lib/games/memorySignals.ts`) y actualizar la lista de juegos conectados (los seis juegos con señales: los demás ya no quedan sin conectar entre los de ajedrez, 15, buscaminas, tangram, tetris y memorama). No modificar otras secciones.
    - _Requirements: 3.4, 5.4_
  - [x] 3.2 Verificación final
    - Ejecutar `pnpm build` y `pnpm lint` sin errores. Búsqueda de restos en los archivos nuevos o modificados (sin `any`, `console.`, `localStorage`, `fetch(`, y sin efectos, temporizadores ni listeners nuevos) y `package.json` sin cambios. Prueba en Firefox headless con el bundle de producción real (abrir Tetris y Memorama desde Retos, teclado y clics reales, gravedad real, espera real de 900 ms) y con los hooks reales bajo `StrictMode`. Medir el costo de los analizadores. Revisar por código las propiedades 1 a 12.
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
